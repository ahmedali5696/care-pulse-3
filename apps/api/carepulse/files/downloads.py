"""Fresh, fenced one-use attachment disclosure phases."""

import hashlib
import json
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, insert, select, update

from carepulse.files.candidates import CANDIDATE_OVERHEAD, unpack_candidate
from carepulse.files.context import FileRequest, attachment_row
from carepulse.files.crypto import (
    ALGORITHM,
    ENVELOPE_OVERHEAD,
    ObjectIdentity,
    decrypt_object,
    open_stage,
    seal_stage,
)
from carepulse.files.permissions import can_read_original
from carepulse.files.tables import download_grants, private_objects, staging_attempts
from carepulse.identity.contracts import ContractError
from carepulse.notifications.evidence import append_sensitive_audit

_BEARER = re.compile(r"[A-Za-z0-9_-]{43}")
_PREFLIGHT_MAX = 4096
_PHASE = "ATTACHMENT_DOWNLOAD_PREFLIGHT"
_OPERATION = "attachments.download"


@dataclass(frozen=True, slots=True, repr=False)
class VerifiedDownload:
    content: bytes
    filename: str
    content_type: str


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _bearer_digest(bearer: str) -> str:
    if not _BEARER.fullmatch(bearer):
        raise ContractError(422)
    return _digest(bearer.encode("ascii"))


def _readable_attachment(ctx: FileRequest, connection, actor, attachment_id: UUID):
    row = attachment_row(connection, actor, attachment_id)
    if not can_read_original(actor, row["attachment_class"], row["state"]):
        raise ContractError(404)
    if (
        row["attachment_class"] not in ctx.policy.allowed_classes
        or row["extension"] not in ctx.policy.allowed_extensions
        or row["detected_mime"] not in ctx.policy.allowed_mime_types
        or not 0 < row["byte_length"] <= ctx.policy.max_file_bytes
    ):
        raise ContractError(404)
    return row


def _object_row(connection, attachment):
    objects = private_objects.c
    row = (
        connection.execute(
            select(private_objects).where(
                objects.organization_id == attachment["organization_id"],
                objects.patient_id == attachment["patient_id"],
                objects.id == attachment["private_object_id"],
                objects.attachment_id == attachment["id"],
                objects.generation == attachment["generation"],
                objects.artifact_kind == "ORIGINAL",
                objects.state == "COMMITTED",
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ContractError(404)
    return row


def _object_snapshot(row) -> dict:
    return {
        **{
            name: str(row[name])
            for name in ("organization_id", "patient_id", "id", "owner_id")
        },
        **{
            name: row[name]
            for name in (
                "owner_kind",
                "artifact_kind",
                "generation",
                "relative_locator",
                "algorithm",
                "format_version",
                "key_version",
                "source_digest",
                "ciphertext_digest",
                "ciphertext_length",
            )
        },
        "nonce": bytes(row["nonce"]).hex(),
        "authentication_tag": bytes(row["authentication_tag"]).hex(),
    }


def _authenticate_object(ctx: FileRequest, snapshot: dict) -> bytes:
    scan = snapshot["scan"]
    snapshot = snapshot["object"]
    maximum = ctx.policy.max_file_bytes
    if (
        snapshot["algorithm"] != ALGORITHM
        or not 0 < snapshot["ciphertext_length"] <= maximum
    ):
        raise ContractError(503)
    envelope = ctx.storage.read(
        snapshot["relative_locator"], maximum + CANDIDATE_OVERHEAD
    )
    evidence, encrypted, sealed_identity = unpack_candidate(
        ctx.keyring, UUID(snapshot["id"]), envelope, maximum
    )
    if (
        any(
            getattr(encrypted, name) != snapshot[name]
            for name in (
                "key_version",
                "source_digest",
                "ciphertext_digest",
                "ciphertext_length",
            )
        )
        or encrypted.nonce.hex() != snapshot["nonce"]
        or encrypted.authentication_tag.hex() != snapshot["authentication_tag"]
    ):
        raise ContractError(503)
    identity = ObjectIdentity(
        UUID(snapshot["organization_id"]),
        UUID(snapshot["patient_id"]),
        UUID(snapshot["id"]),
        snapshot["owner_kind"],
        UUID(snapshot["owner_id"]),
        snapshot["artifact_kind"],
        snapshot["generation"],
        snapshot["format_version"],
    )
    if (
        sealed_identity != identity
        or evidence.source_digest != snapshot["source_digest"]
        or evidence.detected_mime != scan["detected_mime"]
        or evidence.engine != scan["engine"]
        or evidence.engine_version != scan["engine_version"]
    ):
        raise ContractError(503)
    return decrypt_object(ctx.keyring, identity, encrypted)


def _live_grant(ctx: FileRequest, connection, attachment, digest: str):
    grants = download_grants.c
    grant = (
        connection.execute(
            select(download_grants).where(
                grants.organization_id == attachment["organization_id"],
                grants.patient_id == attachment["patient_id"],
                grants.attachment_id == attachment["id"],
                grants.resource_kind == "ATTACHMENT",
                grants.private_object_id == attachment["private_object_id"],
                grants.actor_id == UUID(ctx.identity.staff_id),
                grants.session_id == ctx.identity.session_id,
                grants.security_revision == int(ctx.identity.security_revision),
                grants.bearer_digest == digest,
                grants.state == "ISSUED",
                grants.expires_at > func.clock_timestamp(),
            )
        )
        .mappings()
        .one_or_none()
    )
    if grant is None:
        raise ContractError(404)
    return grant


def issue_grant(ctx: FileRequest, attachment_id: UUID) -> dict:
    bearer = secrets.token_urlsafe(32)
    with ctx.transaction() as (connection, actor):
        attachment = _readable_attachment(ctx, connection, actor, attachment_id)
        private_object = _object_row(connection, attachment)
        now = connection.scalar(select(func.clock_timestamp()))
        expiry = now + timedelta(
            seconds=ctx.config.policy.download_grant_expiry_seconds
        )
        grant_id = uuid4()
        connection.execute(
            insert(download_grants).values(
                id=grant_id,
                organization_id=actor.organization_id,
                patient_id=attachment["patient_id"],
                bearer_digest=_bearer_digest(bearer),
                actor_id=actor.staff_id,
                session_id=ctx.identity.session_id,
                security_revision=actor.security_revision,
                resource_kind="ATTACHMENT",
                attachment_id=attachment_id,
                private_object_id=private_object["id"],
                issued_at=now,
                expires_at=expiry,
            )
        )
    return {
        "bearer": bearer,
        "expires_at": expiry.isoformat(),
        "download_route": f"/api/attachments/{attachment_id}/download",
        "revision": attachment["revision"],
    }


def _preflight_snapshot(ctx: FileRequest, attachment, private_object, grant) -> dict:
    return {
        "object": _object_snapshot(private_object),
        "scan": {
            "detected_mime": attachment["detected_mime"],
            "engine": attachment["scan_engine"],
            "engine_version": attachment["scan_engine_version"],
        },
        "grant_id": str(grant["id"]),
        "bearer_digest": grant["bearer_digest"],
        "actor_id": ctx.identity.staff_id,
        "session_id": ctx.identity.session_id,
        "security_revision": int(ctx.identity.security_revision),
        "revision": attachment["revision"],
        "class": attachment["attachment_class"],
    }


def preflight_download(ctx: FileRequest, attachment_id: UUID, bearer: str) -> dict:
    digest, attempt_id = _bearer_digest(bearer), uuid4()
    with ctx.transaction() as (connection, actor):
        attachment = _readable_attachment(ctx, connection, actor, attachment_id)
        private_object = _object_row(connection, attachment)
        grant = _live_grant(ctx, connection, attachment, digest)
        now = connection.scalar(select(func.clock_timestamp()))
        lease = min(
            grant["expires_at"], now + timedelta(seconds=ctx.settings.lease_seconds)
        )
        connection.execute(
            insert(staging_attempts).values(
                attempt_id=attempt_id,
                organization_id=actor.organization_id,
                patient_id=attachment["patient_id"],
                owner_kind="ATTACHMENT",
                attachment_id=attachment_id,
                operation=_OPERATION,
                idempotency_key=str(attempt_id),
                request_digest=ctx.identity.body_sha256,
                phase=_PHASE,
                actor_id=actor.staff_id,
                session_id=ctx.identity.session_id,
                security_revision=actor.security_revision,
                expected_revision=attachment["revision"],
                generation=attachment["generation"],
                claimant_id=attempt_id,
                lease_expires_at=lease,
                relative_locator=str(attempt_id),
                input_digest=private_object["source_digest"],
                grant_id=grant["id"],
                grant_object_id=private_object["id"],
            )
        )
        snapshot = _preflight_snapshot(ctx, attachment, private_object, grant)
    _authenticate_object(ctx, snapshot)
    if datetime.now(UTC) >= lease:
        raise ContractError(409)
    metadata = json.dumps(snapshot, separators=(",", ":"), sort_keys=True).encode()
    if len(metadata) > _PREFLIGHT_MAX:
        raise ContractError(503)
    ctx.storage.write(
        str(attempt_id),
        seal_stage(ctx.keyring, attempt_id, metadata),
        _PREFLIGHT_MAX + ENVELOPE_OVERHEAD,
    )
    return {"attempt_id": str(attempt_id), "revision": attachment["revision"]}


def _load_snapshot(
    ctx: FileRequest, attachment_id: UUID, attempt_id: UUID, digest: str
) -> dict:
    sealed = ctx.storage.read(str(attempt_id), _PREFLIGHT_MAX + ENVELOPE_OVERHEAD)
    metadata = open_stage(ctx.keyring, attempt_id, sealed, _PREFLIGHT_MAX)
    snapshot = json.loads(metadata)
    if (
        snapshot["object"]["organization_id"] != ctx.identity.organization_id
        or snapshot["object"]["owner_id"] != str(attachment_id)
        or snapshot["actor_id"] != ctx.identity.staff_id
        or snapshot["session_id"] != ctx.identity.session_id
        or snapshot["security_revision"] != int(ctx.identity.security_revision)
        or not secrets.compare_digest(snapshot["bearer_digest"], digest)
    ):
        raise ContractError(404)
    return snapshot


def _attempt_row(ctx: FileRequest, connection, attachment, attempt_id: UUID):
    attempts = staging_attempts.c
    attempt = (
        connection.execute(
            select(staging_attempts).where(
                attempts.organization_id == attachment["organization_id"],
                attempts.patient_id == attachment["patient_id"],
                attempts.attachment_id == attachment["id"],
                attempts.generation == attachment["generation"],
                attempts.attempt_id == attempt_id,
                attempts.phase == _PHASE,
                attempts.actor_id == UUID(ctx.identity.staff_id),
                attempts.session_id == ctx.identity.session_id,
                attempts.security_revision == int(ctx.identity.security_revision),
            )
        )
        .mappings()
        .one_or_none()
    )
    if attempt is None:
        raise ContractError(404)
    return attempt


def _redemption_evidence(connection, actor, attempt, grant) -> UUID:
    return append_sensitive_audit(
        connection,
        {
            "organization_id": actor.organization_id,
            "actor_staff_id": actor.staff_id,
            "actor_role": actor.role,
            "action": "DOWNLOAD_GRANT_REDEEMED",
            "reason": "AUTHORIZED_ORIGINAL_DISCLOSURE",
            "correlation_id": str(uuid4()),
            "after_state": {
                "grant_id": str(grant["id"]),
                "patient_id": str(grant["patient_id"]),
                "attempt_id": str(attempt["attempt_id"]),
                "resource_id": str(grant["resource_id"]),
                "private_object_id": str(grant["private_object_id"]),
            },
        },
    )


def _consume(connection, actor, attempt, grant, *, audit=_redemption_evidence) -> None:
    attempts, grants = staging_attempts.c, download_grants.c
    now = connection.scalar(select(func.clock_timestamp()))
    if (
        attempt["state"] != "RESERVED"
        or attempt["lease_expires_at"] <= now
        or attempt["claimant_id"] != attempt["attempt_id"]
        or grant["expires_at"] <= now
    ):
        raise ContractError(404)
    staged = connection.execute(
        update(staging_attempts)
        .where(
            attempts.organization_id == actor.organization_id,
            attempts.attempt_id == attempt["attempt_id"],
            attempts.state == "RESERVED",
            attempts.lease_expires_at > func.clock_timestamp(),
        )
        .values(state="STAGED", candidate_digest=attempt["input_digest"])
    )
    if staged.rowcount != 1:
        raise ContractError(404)
    audit_id = audit(connection, actor, attempt, grant)
    consumed = connection.execute(
        update(download_grants)
        .where(
            grants.organization_id == actor.organization_id,
            grants.id == grant["id"],
            grants.state == "ISSUED",
            grants.expires_at > func.clock_timestamp(),
        )
        .values(
            state="CONSUMED",
            consumed_at=func.clock_timestamp(),
            redemption_audit_id=audit_id,
        )
    )
    if consumed.rowcount != 1:
        raise ContractError(404)
    committed = connection.execute(
        update(staging_attempts)
        .where(
            attempts.organization_id == actor.organization_id,
            attempts.attempt_id == attempt["attempt_id"],
            attempts.state == "STAGED",
            attempts.lease_expires_at > func.clock_timestamp(),
        )
        .values(state="COMMITTED", claimant_id=None, lease_expires_at=None)
    )
    if committed.rowcount != 1:
        raise ContractError(404)


def redeem_download(
    ctx: FileRequest, attachment_id: UUID, bearer: str, attempt_id: UUID
) -> VerifiedDownload:
    digest = _bearer_digest(bearer)
    snapshot, plaintext, plaintext_digest, preparation_error = None, None, None, None
    try:
        snapshot = _load_snapshot(ctx, attachment_id, attempt_id, digest)
        plaintext = _authenticate_object(ctx, snapshot)
        plaintext_digest = _digest(plaintext)
    except ContractError as error:
        preparation_error = error
    with ctx.transaction() as (connection, actor):
        attachment = _readable_attachment(ctx, connection, actor, attachment_id)
        private_object = _object_row(connection, attachment)
        attempt = _attempt_row(ctx, connection, attachment, attempt_id)
        grant = _live_grant(ctx, connection, attachment, digest)
        if (
            attempt["expected_revision"] != attachment["revision"]
            or attempt["relative_locator"] != str(attempt_id)
            or attempt["grant_id"] != grant["id"]
            or attempt["grant_object_id"] != private_object["id"]
            or attempt["input_digest"] != private_object["source_digest"]
        ):
            raise ContractError(404)
        if preparation_error is not None:
            raise preparation_error
        if (
            snapshot != _preflight_snapshot(ctx, attachment, private_object, grant)
            or plaintext is None
            or plaintext_digest != attempt["input_digest"]
            or len(plaintext) != attachment["byte_length"]
        ):
            raise ContractError(404)
        _consume(connection, actor, attempt, grant)
    # Only a known committed redemption can discard this exact attempt metadata.
    ctx.storage.delete(str(attempt_id))
    return VerifiedDownload(
        plaintext, attachment["original_filename"], attachment["detected_mime"]
    )


def download_status(ctx: FileRequest, attachment_id: UUID, attempt_id: UUID) -> dict:
    with ctx.transaction() as (connection, actor):
        attachment = _readable_attachment(ctx, connection, actor, attachment_id)
        attempt = _attempt_row(ctx, connection, attachment, attempt_id)
        if attempt["state"] == "COMMITTED":
            outcome = "COMMITTED"
        elif attempt["state"] in {"FAILED", "CLEANUP_CLAIMED", "DISPOSED"} or (
            attempt["lease_expires_at"] is not None
            and attempt["lease_expires_at"]
            <= connection.scalar(select(func.clock_timestamp()))
        ):
            outcome = "ABORTED"
        else:
            outcome = "PENDING"
        return {
            "attempt_id": str(attempt_id),
            "outcome": outcome,
            "revision": attachment["revision"],
        }
