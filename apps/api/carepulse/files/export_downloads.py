"""Independent one-use record and manifest disclosure through fresh phases."""

import json
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import Connection, func, insert, select

from carepulse.files.context import FileRequest
from carepulse.files.crypto import (
    ALGORITHM,
    ENVELOPE_OVERHEAD,
    ObjectIdentity,
    open_stage,
    seal_stage,
)
from carepulse.files.downloads import (
    VerifiedDownload,
    _bearer_digest,
    _consume,
    _digest,
    _object_snapshot,
)
from carepulse.files.export_candidates import read_candidate
from carepulse.files.export_contracts import Artifact, ExportGrant
from carepulse.files.exports import CONTENT_TYPES, MANIFEST_TYPE, export_row
from carepulse.files.tables import (
    download_grants,
    export_artifacts,
    private_objects,
    staging_attempts,
)
from carepulse.identity.contracts import ContractError
from carepulse.notifications.evidence import append_sensitive_audit

_PHASE = "EXPORT_DOWNLOAD_PREFLIGHT"
_OPERATION = "exports.download"
_PREFLIGHT_MAX = 4096


def _artifact(
    ctx: FileRequest, connection: Connection, actor, export_id: UUID, kind: Artifact
):
    row = export_row(connection, actor, export_id)
    if (
        row["state"] != "READY"
        or row["verification_outcome"] != "VERIFIED"
        or not row["purpose"].strip()
    ):
        raise ContractError(404)
    a = export_artifacts.c
    artifact = (
        connection.execute(
            select(export_artifacts).where(
                a.organization_id == actor.organization_id,
                a.patient_id == row["patient_id"],
                a.export_id == export_id,
                a.generation == row["generation"],
                a.kind == kind.upper(),
            )
        )
        .mappings()
        .one_or_none()
    )
    expected_type = CONTENT_TYPES[row["format"]] if kind == "record" else MANIFEST_TYPE
    if (
        artifact is None
        or artifact["content_type"] != expected_type
        or not 0 < artifact["byte_length"] <= ctx.policy.max_file_bytes
    ):
        raise ContractError(404)
    return row, artifact


def _object(connection: Connection, export, artifact):
    o = private_objects.c
    row = (
        connection.execute(
            select(private_objects).where(
                o.organization_id == export["organization_id"],
                o.patient_id == export["patient_id"],
                o.export_id == export["id"],
                o.generation == export["generation"],
                o.artifact_kind == artifact["kind"],
                o.id == artifact["private_object_id"],
                o.state == "COMMITTED",
            )
        )
        .mappings()
        .one_or_none()
    )
    if (
        row is None
        or row["source_digest"] != artifact["content_digest"]
        or row["ciphertext_length"] != artifact["byte_length"]
    ):
        raise ContractError(404)
    return row


def _handoff_matches(export, grant) -> bool:
    return (
        grant["handoff_recipient_reference"] == export["recipient_reference"]
        and grant["handoff_outcome"] == "VERIFIED"
        and grant["handoff_verifier_id"] == grant["actor_id"]
        and grant["handoff_verified_at"] is not None
        and export["as_of"] <= grant["handoff_verified_at"] <= grant["issued_at"]
        and bool(grant["handoff_method"].strip())
    )


def _live_grant(
    ctx: FileRequest, connection: Connection, export, artifact, digest: str
):
    g = download_grants.c
    grant = (
        connection.execute(
            select(download_grants).where(
                g.organization_id == export["organization_id"],
                g.patient_id == export["patient_id"],
                g.export_id == export["id"],
                g.resource_kind == "EXPORT",
                g.artifact_id == artifact["id"],
                g.artifact_kind == artifact["kind"],
                g.private_object_id == artifact["private_object_id"],
                g.actor_id == UUID(ctx.identity.staff_id),
                g.session_id == ctx.identity.session_id,
                g.security_revision == int(ctx.identity.security_revision),
                g.bearer_digest == digest,
                g.state == "ISSUED",
                g.expires_at > func.clock_timestamp(),
            )
        )
        .mappings()
        .one_or_none()
    )
    if grant is None or not _handoff_matches(export, grant):
        raise ContractError(404)
    return grant


def _audit(connection: Connection, actor, export, grant, attempt=None) -> UUID:
    handoff = {
        "patient_id": str(export["patient_id"]),
        "export_id": str(export["id"]),
        "resource_id": str(export["id"]),
        "grant_id": str(grant["id"]),
        "artifact_id": str(grant["artifact_id"]),
        "artifact_kind": grant["artifact_kind"],
        "private_object_id": str(grant["private_object_id"]),
        "purpose": export["purpose"],
        "recipient_reference": grant["handoff_recipient_reference"],
        "verification_method": grant["handoff_method"],
        "verification_outcome": grant["handoff_outcome"],
        "verifier_id": str(grant["handoff_verifier_id"]),
        "verified_at": grant["handoff_verified_at"].isoformat(),
    }
    if attempt is not None:
        handoff["attempt_id"] = str(attempt["attempt_id"])
    return append_sensitive_audit(
        connection,
        {
            "organization_id": actor.organization_id,
            "actor_staff_id": actor.staff_id,
            "actor_role": actor.role,
            "action": "PATIENT_EXPORT_GRANT_ISSUED"
            if attempt is None
            else "DOWNLOAD_GRANT_REDEEMED",
            "reason": "AUTHORIZED_EXPORT_HANDOFF"
            if attempt is None
            else "AUTHORIZED_EXPORT_DISCLOSURE",
            "correlation_id": str(uuid4()),
            "after_state": handoff,
        },
    )


def issue_export_grant(ctx: FileRequest, export_id: UUID, command: ExportGrant) -> dict:
    bearer = secrets.token_urlsafe(32)
    with ctx.transaction() as (connection, actor):
        export, artifact = _artifact(
            ctx, connection, actor, export_id, command.artifact
        )
        _object(connection, export, artifact)
        if command.recipient != export["recipient_reference"]:
            raise ContractError(403)
        now = connection.scalar(select(func.clock_timestamp()))
        expiry = now + timedelta(
            seconds=ctx.config.policy.download_grant_expiry_seconds
        )
        grant = {
            "id": uuid4(),
            "organization_id": actor.organization_id,
            "patient_id": export["patient_id"],
            "export_id": export_id,
            "resource_kind": "EXPORT",
            "artifact_id": artifact["id"],
            "artifact_kind": artifact["kind"],
            "private_object_id": artifact["private_object_id"],
            "actor_id": actor.staff_id,
            "session_id": ctx.identity.session_id,
            "security_revision": actor.security_revision,
            "bearer_digest": _bearer_digest(bearer),
            "issued_at": now,
            "expires_at": expiry,
            "handoff_recipient_reference": command.recipient,
            "handoff_method": command.verification.method,
            "handoff_outcome": command.verification.outcome,
            "handoff_verifier_id": actor.staff_id,
            "handoff_verified_at": now,
        }
        connection.execute(insert(download_grants).values(**grant))
        _audit(connection, actor, export, grant)
    return {
        "bearer": bearer,
        "expires_at": expiry.isoformat(),
        "artifact": command.artifact,
        "artifact_id": str(artifact["id"]),
        "revision": export["revision"],
        "download_route": f"/api/exports/{export_id}/download?artifact={command.artifact}",
    }


def _snapshot(ctx: FileRequest, export, artifact, object_row, grant) -> dict:
    return {
        "object": _object_snapshot(object_row),
        "snapshot_digest": export["snapshot_digest"],
        "revision": export["revision"],
        "artifact_id": str(artifact["id"]),
        "artifact_kind": artifact["kind"],
        "content_type": artifact["content_type"],
        "byte_length": artifact["byte_length"],
        "grant_id": str(grant["id"]),
        "bearer_digest": grant["bearer_digest"],
        "actor_id": ctx.identity.staff_id,
        "session_id": ctx.identity.session_id,
        "security_revision": int(ctx.identity.security_revision),
        "handoff_digest": _digest(
            json.dumps(
                {
                    "recipient": grant["handoff_recipient_reference"],
                    "method": grant["handoff_method"],
                    "outcome": grant["handoff_outcome"],
                    "verifier_id": str(grant["handoff_verifier_id"]),
                    "verified_at": grant["handoff_verified_at"].isoformat(),
                },
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ),
    }


def _authenticate(ctx: FileRequest, snapshot: dict) -> bytes:
    row = snapshot["object"]
    if (
        row["algorithm"] != ALGORITHM
        or row["relative_locator"] != row["id"]
        or not 0 < row["ciphertext_length"] <= ctx.policy.max_file_bytes
    ):
        raise ContractError(503)
    identity = ObjectIdentity(
        UUID(row["organization_id"]),
        UUID(row["patient_id"]),
        UUID(row["id"]),
        row["owner_kind"],
        UUID(row["owner_id"]),
        row["artifact_kind"],
        row["generation"],
        row["format_version"],
    )
    candidate = read_candidate(ctx, identity, snapshot["snapshot_digest"])
    encrypted = candidate.encrypted
    if (
        any(
            getattr(encrypted, name) != row[name]
            for name in (
                "key_version",
                "source_digest",
                "ciphertext_digest",
                "ciphertext_length",
            )
        )
        or encrypted.nonce.hex() != row["nonce"]
        or encrypted.authentication_tag.hex() != row["authentication_tag"]
        or len(candidate.content) != snapshot["byte_length"]
    ):
        raise ContractError(503)
    return candidate.content


def preflight_export_download(
    ctx: FileRequest, export_id: UUID, kind: Artifact, bearer: str
) -> dict:
    digest, attempt_id = _bearer_digest(bearer), uuid4()
    with ctx.transaction() as (connection, actor):
        export, artifact = _artifact(ctx, connection, actor, export_id, kind)
        object_row = _object(connection, export, artifact)
        grant = _live_grant(ctx, connection, export, artifact, digest)
        now = connection.scalar(select(func.clock_timestamp()))
        lease = min(
            grant["expires_at"], now + timedelta(seconds=ctx.settings.lease_seconds)
        )
        connection.execute(
            insert(staging_attempts).values(
                attempt_id=attempt_id,
                organization_id=actor.organization_id,
                patient_id=export["patient_id"],
                owner_kind="EXPORT",
                export_id=export_id,
                operation=_OPERATION,
                phase=_PHASE,
                idempotency_key=str(attempt_id),
                request_digest=ctx.identity.body_sha256,
                actor_id=actor.staff_id,
                session_id=ctx.identity.session_id,
                security_revision=actor.security_revision,
                expected_revision=export["revision"],
                generation=export["generation"],
                claimant_id=attempt_id,
                lease_expires_at=lease,
                relative_locator=str(attempt_id),
                input_digest=object_row["source_digest"],
                grant_id=grant["id"],
                grant_object_id=object_row["id"],
            )
        )
        snapshot = _snapshot(ctx, export, artifact, object_row, grant)
    _authenticate(ctx, snapshot)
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
    return {"attempt_id": str(attempt_id), "revision": export["revision"]}


def _load_snapshot(
    ctx: FileRequest, export_id: UUID, kind: Artifact, attempt_id: UUID, digest: str
) -> dict:
    blob = ctx.storage.read(str(attempt_id), _PREFLIGHT_MAX + ENVELOPE_OVERHEAD)
    try:
        snapshot = json.loads(open_stage(ctx.keyring, attempt_id, blob, _PREFLIGHT_MAX))
        if (
            snapshot["object"]["organization_id"] != ctx.identity.organization_id
            or snapshot["object"]["owner_id"] != str(export_id)
            or snapshot["object"]["owner_kind"] != "EXPORT"
            or snapshot["artifact_kind"] != kind.upper()
            or snapshot["actor_id"] != ctx.identity.staff_id
            or snapshot["session_id"] != ctx.identity.session_id
            or snapshot["security_revision"] != int(ctx.identity.security_revision)
            or not secrets.compare_digest(snapshot["bearer_digest"], digest)
        ):
            raise ContractError(404)
    except (ValueError, TypeError, KeyError, RecursionError):
        raise ContractError(503) from None
    return snapshot


def _attempt(
    ctx: FileRequest, connection: Connection, export, artifact, attempt_id: UUID
):
    s = staging_attempts.c
    attempt = (
        connection.execute(
            select(staging_attempts).where(
                s.organization_id == export["organization_id"],
                s.patient_id == export["patient_id"],
                s.export_id == export["id"],
                s.generation == export["generation"],
                s.phase == _PHASE,
                s.attempt_id == attempt_id,
                s.actor_id == UUID(ctx.identity.staff_id),
                s.session_id == ctx.identity.session_id,
                s.security_revision == int(ctx.identity.security_revision),
                s.grant_object_id == artifact["private_object_id"],
            )
        )
        .mappings()
        .one_or_none()
    )
    if attempt is None:
        raise ContractError(404)
    return attempt


def redeem_export_download(
    ctx: FileRequest, export_id: UUID, kind: Artifact, bearer: str, attempt_id: UUID
) -> VerifiedDownload:
    digest = _bearer_digest(bearer)
    snapshot, plaintext, plaintext_digest, preparation_error = None, None, None, None
    try:
        snapshot = _load_snapshot(ctx, export_id, kind, attempt_id, digest)
        plaintext = _authenticate(ctx, snapshot)
        plaintext_digest = _digest(plaintext)
    except ContractError as error:
        preparation_error = error
    with ctx.transaction() as (connection, actor):
        export, artifact = _artifact(ctx, connection, actor, export_id, kind)
        object_row = _object(connection, export, artifact)
        attempt = _attempt(ctx, connection, export, artifact, attempt_id)
        grant = _live_grant(ctx, connection, export, artifact, digest)
        if (
            attempt["expected_revision"] != export["revision"]
            or attempt["relative_locator"] != str(attempt_id)
            or attempt["grant_id"] != grant["id"]
            or attempt["input_digest"] != object_row["source_digest"]
        ):
            raise ContractError(404)
        if preparation_error is not None:
            raise preparation_error
        if (
            snapshot != _snapshot(ctx, export, artifact, object_row, grant)
            or plaintext is None
            or plaintext_digest != attempt["input_digest"]
            or len(plaintext) != artifact["byte_length"]
        ):
            raise ContractError(404)
        _consume(
            connection,
            actor,
            attempt,
            grant,
            audit=lambda c, a, s, g: _audit(c, a, export, g, s),
        )
    # Consumption is durable even if deletion or the subsequent response fails.
    ctx.storage.delete(str(attempt_id))
    filename = (
        f"patient-record.{export['format']}"
        if kind == "record"
        else "attachment-manifest.json"
    )
    return VerifiedDownload(plaintext, filename, artifact["content_type"])


def export_download_status(
    ctx: FileRequest, export_id: UUID, kind: Artifact, attempt_id: UUID
) -> dict:
    with ctx.transaction() as (connection, actor):
        export, artifact = _artifact(ctx, connection, actor, export_id, kind)
        attempt = _attempt(ctx, connection, export, artifact, attempt_id)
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
            "revision": export["revision"],
        }
