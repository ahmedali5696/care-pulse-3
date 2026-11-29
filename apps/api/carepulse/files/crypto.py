"""Authenticated encryption of immutable private object bytes."""

import hashlib
import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from carepulse.identity.contracts import ContractError

_KEY_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_KEY_HEX = re.compile(r"[0-9a-f]{64}")
ALGORITHM = "AES-256-GCM"
FORMAT_VERSION = 1
_HEADER_MAX = 1024
ENVELOPE_OVERHEAD = 4 + _HEADER_MAX


@dataclass(frozen=True, slots=True, repr=False)
class Keyring:
    active_version: str
    keys: Mapping[str, bytes]


@dataclass(frozen=True, slots=True, repr=False)
class ObjectIdentity:
    organization_id: UUID
    patient_id: UUID
    object_id: UUID
    owner_kind: str
    owner_id: UUID
    artifact_kind: str
    generation: int
    format_version: int = FORMAT_VERSION


@dataclass(frozen=True, slots=True, repr=False)
class EncryptedObject:
    ciphertext: bytes
    nonce: bytes
    authentication_tag: bytes
    key_version: str
    source_digest: str
    ciphertext_digest: str
    ciphertext_length: int


def parse_keyring(text: str | None) -> Keyring:
    if not text:
        raise ContractError(503)
    entries = text.split(",")
    keys: dict[str, bytes] = {}
    for entry in entries:
        version, separator, encoded = entry.partition("=")
        if (
            not separator
            or not _KEY_VERSION.fullmatch(version)
            or not _KEY_HEX.fullmatch(encoded)
        ):
            raise ContractError(503)
        key = bytes.fromhex(encoded)
        if version in keys or key in keys.values():
            raise ContractError(503)
        keys[version] = key
    return Keyring(next(iter(keys)), MappingProxyType(keys))


def _associated_data(
    identity: ObjectIdentity, key_version: str, source_digest: str
) -> bytes:
    if (
        identity.format_version != FORMAT_VERSION
        or identity.generation <= 0
        or (identity.owner_kind, identity.artifact_kind)
        not in {
            ("ATTACHMENT", "ORIGINAL"),
            ("EXPORT", "RECORD"),
            ("EXPORT", "MANIFEST"),
        }
        or not _KEY_HEX.fullmatch(source_digest)
    ):
        raise ContractError(503)
    return json.dumps(
        [
            ALGORITHM,
            identity.format_version,
            key_version,
            str(identity.organization_id),
            str(identity.patient_id),
            str(identity.object_id),
            identity.owner_kind,
            str(identity.owner_id),
            identity.artifact_kind,
            identity.generation,
            source_digest,
        ],
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("ascii")


def _key(keyring: Keyring, key_version: str) -> bytes:
    key = keyring.keys.get(key_version)
    if key is None or len(key) != 32:
        raise ContractError(503)
    return key


def encrypt_object(
    keyring: Keyring, identity: ObjectIdentity, plaintext: bytes
) -> EncryptedObject:
    source_digest = hashlib.sha256(plaintext).hexdigest()
    version = keyring.active_version
    return _seal(
        AESGCM(_key(keyring, version)),
        version,
        plaintext,
        _associated_data(identity, version, source_digest),
    )


def _seal(
    cipher: AESGCM, version: str, plaintext: bytes, aad: bytes
) -> EncryptedObject:
    if not plaintext:
        raise ContractError(503)
    nonce = os.urandom(12)
    try:
        sealed = cipher.encrypt(nonce, plaintext, aad)
    except (ValueError, OverflowError):
        raise ContractError(503) from None
    ciphertext, tag = sealed[:-16], sealed[-16:]
    return EncryptedObject(
        ciphertext,
        nonce,
        tag,
        version,
        hashlib.sha256(plaintext).hexdigest(),
        hashlib.sha256(ciphertext).hexdigest(),
        len(ciphertext),
    )


def _validate_encrypted(encrypted: EncryptedObject) -> None:
    if (
        not encrypted.ciphertext
        or len(encrypted.nonce) != 12
        or len(encrypted.authentication_tag) != 16
        or not _KEY_VERSION.fullmatch(encrypted.key_version)
        or not _KEY_HEX.fullmatch(encrypted.source_digest)
        or not _KEY_HEX.fullmatch(encrypted.ciphertext_digest)
        or encrypted.ciphertext_length != len(encrypted.ciphertext)
        or hashlib.sha256(encrypted.ciphertext).hexdigest()
        != encrypted.ciphertext_digest
    ):
        raise ContractError(503)


def decrypt_object(
    keyring: Keyring, identity: ObjectIdentity, encrypted: EncryptedObject
) -> bytes:
    aad = _associated_data(identity, encrypted.key_version, encrypted.source_digest)
    return _open(AESGCM(_key(keyring, encrypted.key_version)), encrypted, aad)


def _open(cipher: AESGCM, encrypted: EncryptedObject, aad: bytes) -> bytes:
    _validate_encrypted(encrypted)
    try:
        plaintext = cipher.decrypt(
            encrypted.nonce, encrypted.ciphertext + encrypted.authentication_tag, aad
        )
    except (InvalidTag, ValueError, OverflowError):
        raise ContractError(503) from None
    if hashlib.sha256(plaintext).hexdigest() != encrypted.source_digest:
        raise ContractError(503)
    return plaintext


def _header(encrypted: EncryptedObject) -> bytes:
    return json.dumps(
        [
            FORMAT_VERSION,
            encrypted.key_version,
            encrypted.nonce.hex(),
            encrypted.authentication_tag.hex(),
            encrypted.source_digest,
            encrypted.ciphertext_digest,
            encrypted.ciphertext_length,
        ],
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("ascii")


def pack_encrypted(encrypted: EncryptedObject) -> bytes:
    _validate_encrypted(encrypted)
    header = _header(encrypted)
    if len(header) > _HEADER_MAX:
        raise ContractError(503)
    return len(header).to_bytes(4, "big") + header + encrypted.ciphertext


def unpack_encrypted(blob: bytes, max_bytes: int) -> EncryptedObject:
    if not 4 < len(blob) <= max_bytes + ENVELOPE_OVERHEAD:
        raise ContractError(503)
    header_length = int.from_bytes(blob[:4], "big")
    if not 0 < header_length <= _HEADER_MAX or header_length + 4 >= len(blob):
        raise ContractError(503)
    header, ciphertext = blob[4 : 4 + header_length], blob[4 + header_length :]
    if len(ciphertext) > max_bytes:
        raise ContractError(503)
    try:
        version, key, nonce, tag, source, digest, length = json.loads(header)
        if (
            type(version) is not int
            or version != FORMAT_VERSION
            or type(length) is not int
        ):
            raise ValueError
        if not all(
            isinstance(field, str) for field in (key, nonce, tag, source, digest)
        ):
            raise ValueError
        encrypted = EncryptedObject(
            ciphertext,
            bytes.fromhex(nonce),
            bytes.fromhex(tag),
            key,
            source,
            digest,
            length,
        )
    except (ValueError, TypeError, RecursionError):
        raise ContractError(503) from None
    if header != _header(encrypted):
        raise ContractError(503)
    _validate_encrypted(encrypted)
    return encrypted


def _stage_cipher(keyring: Keyring, attempt_id: UUID, version: str) -> AESGCM:
    derived_key = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=attempt_id.bytes,
        info=b"carepulse-stage-v1",
    ).derive(_key(keyring, version))
    return AESGCM(derived_key)


def _stage_aad(attempt_id: UUID, version: str, digest: str) -> bytes:
    return json.dumps(
        ["carepulse-stage-v1", str(attempt_id), version, digest],
        separators=(",", ":"),
    ).encode("ascii")


def seal_stage(keyring: Keyring, attempt_id: UUID, plaintext: bytes) -> bytes:
    version = keyring.active_version
    return pack_encrypted(
        _seal(
            _stage_cipher(keyring, attempt_id, version),
            version,
            plaintext,
            _stage_aad(attempt_id, version, hashlib.sha256(plaintext).hexdigest()),
        )
    )


def open_stage(
    keyring: Keyring, attempt_id: UUID, blob: bytes, max_bytes: int
) -> bytes:
    encrypted = unpack_encrypted(blob, max_bytes)
    return _open(
        _stage_cipher(keyring, attempt_id, encrypted.key_version),
        encrypted,
        _stage_aad(attempt_id, encrypted.key_version, encrypted.source_digest),
    )
