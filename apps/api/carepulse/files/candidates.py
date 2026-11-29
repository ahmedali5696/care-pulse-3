"""Server-sealed scan evidence and candidate ciphertext stored at an attempt locator."""

import json
from dataclasses import asdict
from hashlib import sha256
from uuid import UUID

from carepulse.files.crypto import (
    ENVELOPE_OVERHEAD,
    EncryptedObject,
    Keyring,
    ObjectIdentity,
    open_stage,
    pack_encrypted,
    seal_stage,
    unpack_encrypted,
)
from carepulse.files.scanner import ScanEvidence
from carepulse.identity.contracts import ContractError

MAX_EVIDENCE = 4096
CANDIDATE_OVERHEAD = 4 + MAX_EVIDENCE + 2 * ENVELOPE_OVERHEAD


def pack_candidate(
    keyring: Keyring,
    identity: ObjectIdentity,
    evidence: ScanEvidence,
    encrypted: EncryptedObject,
) -> bytes:
    if evidence.outcome != "CLEAN" or evidence.source_digest != encrypted.source_digest:
        raise ContractError(503)
    fields = {
        name: str(value) if isinstance(value, UUID) else value
        for name, value in asdict(identity).items()
    }
    header = json.dumps(
        {"scan": asdict(evidence), "identity": fields},
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    if len(header) > MAX_EVIDENCE:
        raise ContractError(503)
    sealed = seal_stage(keyring, identity.object_id, header)
    return len(sealed).to_bytes(4, "big") + sealed + pack_encrypted(encrypted)


def unpack_candidate(
    keyring: Keyring, attempt_id: UUID, blob: bytes, max_bytes: int
) -> tuple[ScanEvidence, EncryptedObject, ObjectIdentity]:
    if not 4 < len(blob) <= max_bytes + CANDIDATE_OVERHEAD:
        raise ContractError(503)
    length = int.from_bytes(blob[:4], "big")
    if not 0 < length <= MAX_EVIDENCE + ENVELOPE_OVERHEAD or length + 4 >= len(blob):
        raise ContractError(503)
    header = open_stage(keyring, attempt_id, blob[4 : 4 + length], MAX_EVIDENCE)
    try:
        metadata = json.loads(header)
        if set(metadata) != {"scan", "identity"}:
            raise ValueError
        evidence = ScanEvidence(**metadata["scan"])
        fields = metadata["identity"]
        for name in ("organization_id", "patient_id", "object_id", "owner_id"):
            fields[name] = UUID(fields[name])
        identity = ObjectIdentity(**fields)
    except (ValueError, TypeError, KeyError, RecursionError):
        raise ContractError(503) from None
    encrypted = unpack_encrypted(blob[4 + length :], max_bytes)
    if (
        evidence.outcome != "CLEAN"
        or evidence.engine != "ClamAV"
        or not evidence.engine_version
        or evidence.source_digest != encrypted.source_digest
        or identity.object_id != attempt_id
    ):
        raise ContractError(503)
    return evidence, encrypted, identity


def checked_digest(content: bytes, length: int, digest: str) -> bytes:
    if len(content) != length or sha256(content).hexdigest() != digest:
        raise ContractError(409)
    return content
