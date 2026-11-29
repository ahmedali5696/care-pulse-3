"""Private export candidates, authenticated against their captured snapshot."""

import json
from dataclasses import dataclass

from carepulse.files.context import FileRequest
from carepulse.files.crypto import (
    ENVELOPE_OVERHEAD,
    EncryptedObject,
    ObjectIdentity,
    decrypt_object,
    encrypt_object,
    open_stage,
    pack_encrypted,
    seal_stage,
    unpack_encrypted,
)
from carepulse.identity.contracts import ContractError

_METADATA_MAX = 256
_OVERHEAD = 4 + _METADATA_MAX + 2 * ENVELOPE_OVERHEAD


@dataclass(frozen=True, slots=True, repr=False)
class ExportCandidate:
    encrypted: EncryptedObject
    content: bytes


def write_candidate(
    ctx: FileRequest, identity: ObjectIdentity, snapshot_digest: str, content: bytes
) -> None:
    maximum = ctx.policy.max_file_bytes
    if not 0 < len(content) <= maximum:
        raise ContractError(409)
    encrypted = encrypt_object(ctx.keyring, identity, content)
    metadata = json.dumps(
        [snapshot_digest, encrypted.ciphertext_digest], separators=(",", ":")
    ).encode("ascii")
    sealed = seal_stage(ctx.keyring, identity.object_id, metadata)
    blob = len(sealed).to_bytes(4, "big") + sealed + pack_encrypted(encrypted)
    ctx.storage.write(str(identity.object_id), blob, maximum + _OVERHEAD)


def read_candidate(
    ctx: FileRequest, identity: ObjectIdentity, snapshot_digest: str
) -> ExportCandidate:
    maximum = ctx.policy.max_file_bytes
    blob = ctx.storage.read(str(identity.object_id), maximum + _OVERHEAD)
    length = int.from_bytes(blob[:4], "big")
    if not 0 < length <= _METADATA_MAX + ENVELOPE_OVERHEAD or length + 4 >= len(blob):
        raise ContractError(503)
    sealed = open_stage(
        ctx.keyring, identity.object_id, blob[4 : 4 + length], _METADATA_MAX
    )
    encrypted = unpack_encrypted(blob[4 + length :], maximum)
    expected = json.dumps(
        [snapshot_digest, encrypted.ciphertext_digest], separators=(",", ":")
    ).encode("ascii")
    if sealed != expected:
        raise ContractError(503)
    return ExportCandidate(encrypted, decrypt_object(ctx.keyring, identity, encrypted))
