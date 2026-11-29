"""Reservation, protected scan/encryption preparation and atomic finalization."""

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

from sqlalchemy import insert, select, text, update

from carepulse.files.candidates import (
    CANDIDATE_OVERHEAD,
    checked_digest,
    pack_candidate,
    unpack_candidate,
)
from carepulse.files.context import (
    FileRequest,
    attachment_row,
    metadata_projection,
    require_quota,
    require_uploader,
)
from carepulse.files.contracts import (
    FinalizePublish,
    FinalizeStatus,
    Generation,
    InitiateAttachment,
)
from carepulse.files.crypto import (
    ENVELOPE_OVERHEAD,
    ObjectIdentity,
    decrypt_object,
    encrypt_object,
    open_stage,
    seal_stage,
)
from carepulse.files.permissions import can_attach
from carepulse.files.scanner import (
    AttachmentInput,
    scan_attachment,
    validate_attachment,
)
from carepulse.files.tables import (
    attachments,
    private_objects,
    staging_attempts,
    upload_chunks,
)
from carepulse.identity.contracts import (
    ContractError,
    normalized_command_digest,
    require_matching_revision,
)
from carepulse.identity.receipts import (
    Receipt,
    TenantReceiptQuery,
    insert_tenant_receipt,
    resolve_tenant_receipt,
)
from carepulse.notifications.evidence import append_sensitive_audit

INITIATE = "attachments.initiate"
FINALIZE = "attachments.finalize"
FINALIZE_PHASE = "ATTACHMENT_FINALIZE_PREPARE"


def _key(ctx: FileRequest) -> str:
    if not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", ctx.identity.idempotency_key):
        raise ContractError(422)
    return ctx.identity.idempotency_key


def _audit_receipt(
    connection, query: TenantReceiptQuery, patient_id: UUID, projection: dict
) -> None:
    actor = query.actor
    append_sensitive_audit(
        connection,
        {
            "organization_id": actor.organization_id,
            "actor_staff_id": actor.staff_id,
            "actor_role": actor.role,
            "action": "ATTACHMENT_INITIATED"
            if query.operation == INITIATE
            else "ATTACHMENT_FINALIZED",
            "correlation_id": str(uuid4()),
            "after_state": {
                "patient_id": str(patient_id),
                "attachment_id": projection["attachment_id"],
                "state": projection["state"],
                "generation": projection["generation"],
                "revision": projection["revision"],
            },
        },
    )
    insert_tenant_receipt(
        connection,
        Receipt(
            actor_id=actor.staff_id,
            organization_id=actor.organization_id,
            staff_id=actor.staff_id,
            operation=query.operation,
            idempotency_key=query.idempotency_key,
            request_digest=query.request_digest,
            result_projection=projection,
            result_revision=projection["revision"],
        ),
    )


def initiate_attachment(ctx: FileRequest, command: InitiateAttachment) -> dict:
    extension = validate_attachment(
        ctx.policy, command.filename, command.declared_mime, command.attachment_class
    )
    if command.size_bytes > min(
        ctx.policy.max_file_bytes, ctx.policy.max_total_storage_bytes_per_record
    ):
        raise ContractError(422)
    key = _key(ctx)
    digest = normalized_command_digest(
        INITIATE, command, target={"patient_id": command.patient_id}
    )
    with ctx.transaction() as (connection, actor):
        if not can_attach(
            actor, ctx.policy, command.attachment_class, command.visit_id
        ):
            raise ContractError(403)
        query = TenantReceiptQuery(actor, INITIATE, key, digest)
        saved = resolve_tenant_receipt(connection, query)
        if saved is not None:
            row = attachment_row(connection, actor, UUID(saved[0]["attachment_id"]))
            if row["patient_id"] != command.patient_id:
                raise ContractError(409)
            require_uploader(ctx, actor, row)
            return saved[0]
        require_quota(ctx, connection, command.size_bytes)
        attachment_id = uuid4()
        connection.execute(
            insert(attachments).values(
                id=attachment_id,
                organization_id=actor.organization_id,
                patient_id=command.patient_id,
                visit_id=command.visit_id,
                attachment_class=command.attachment_class,
                uploader_id=actor.staff_id,
                uploader_role=actor.role,
                original_filename=command.filename,
                declared_mime=command.declared_mime,
                extension=extension,
                reserved_bytes=command.size_bytes,
            )
        )
        projection = {
            "attachment_id": str(attachment_id),
            "state": "INITIATED",
            "generation": 1,
            "revision": 0,
            "upload_route": f"/api/attachments/{attachment_id}/upload",
        }
        _audit_receipt(connection, query, command.patient_id, projection)
        return projection


def read_attachment(ctx: FileRequest) -> dict:
    with ctx.transaction() as (connection, _actor):
        row = (
            connection.execute(
                text("SELECT * FROM public.f01_d10_attachment_metadata()")
            )
            .mappings()
            .one_or_none()
        )
        if row is None or row["attachment_class"] not in ctx.policy.allowed_classes:
            raise ContractError(404)
        return metadata_projection(row)


def _finalize_digest(attachment_id: UUID, command: Generation) -> str:
    return normalized_command_digest(
        FINALIZE, command, target={"attachment_id": attachment_id}
    )


def _saved_finalization(connection, actor, ctx, row, digest):
    query = TenantReceiptQuery(actor, FINALIZE, _key(ctx), digest)
    saved = resolve_tenant_receipt(connection, query)
    if saved is None:
        return None
    if saved[0].get("attachment_id") != str(row["id"]) or row["state"] != "CLEAN":
        raise ContractError(409)
    return saved[0]


def _attempt(connection, row, ctx: FileRequest, digest: str):
    attempts = (
        connection.execute(
            select(staging_attempts).where(
                staging_attempts.c.organization_id == row["organization_id"],
                staging_attempts.c.attachment_id == row["id"],
                staging_attempts.c.phase == FINALIZE_PHASE,
                staging_attempts.c.generation == row["generation"],
            )
        )
        .mappings()
        .all()
    )
    if not attempts:
        return None
    if len(attempts) != 1:
        raise ContractError(409)
    attempt = attempts[0]
    if (
        attempt["idempotency_key"] != _key(ctx)
        or attempt["request_digest"] != digest
        or str(attempt["actor_id"]) != ctx.identity.staff_id
        or attempt["session_id"] != ctx.identity.session_id
        or attempt["security_revision"] != int(ctx.identity.security_revision)
    ):
        raise ContractError(409)
    return attempt


@dataclass(frozen=True, slots=True)
class FinalizeReservation:
    row: dict
    attempt_id: UUID
    lease: datetime
    revision: int
    assembly_attempt: UUID | None


def _reserve_finalization(ctx: FileRequest, attachment_id: UUID, command: Generation):
    digest = _finalize_digest(attachment_id, command)
    with ctx.transaction() as (connection, actor):
        row = attachment_row(connection, actor, attachment_id)
        require_uploader(ctx, actor, row)
        if command.generation != row["generation"]:
            raise ContractError(409)
        saved = _saved_finalization(connection, actor, ctx, row, digest)
        if saved is not None:
            return {**saved, "phase": "COMMITTED"}
        require_quota(ctx, connection)
        existing = _attempt(connection, row, ctx, digest)
        if existing is not None:
            if (
                existing["state"] != "RESERVED"
                or existing["expected_revision"] != row["revision"]
            ):
                raise ContractError(409)
            return FinalizeReservation(
                dict(row),
                existing["attempt_id"],
                existing["lease_expires_at"],
                row["revision"],
                None,
            )
        require_matching_revision(command.expected_revision, row["revision"])
        if row["state"] != "STAGED" or row["source_digest"] != row["assembly_digest"]:
            raise ContractError(409)
        assembly_attempt = connection.scalar(
            select(upload_chunks.c.attempt_id).where(
                upload_chunks.c.organization_id == actor.organization_id,
                upload_chunks.c.attachment_id == attachment_id,
                upload_chunks.c.generation == command.generation,
                upload_chunks.c.committed_offset == row["byte_length"],
            )
        )
        if assembly_attempt is None:
            raise ContractError(409)
        revision = row["revision"] + 1
        connection.execute(
            update(attachments)
            .where(attachments.c.id == attachment_id)
            .values(state="SCANNING", revision=revision)
        )
        attempt_id = uuid4()
        lease = connection.scalar(text("SELECT clock_timestamp()")) + timedelta(
            seconds=ctx.settings.lease_seconds
        )
        connection.execute(
            insert(staging_attempts).values(
                attempt_id=attempt_id,
                relative_locator=str(attempt_id),
                organization_id=actor.organization_id,
                patient_id=row["patient_id"],
                owner_kind="ATTACHMENT",
                attachment_id=attachment_id,
                operation=FINALIZE,
                phase=FINALIZE_PHASE,
                idempotency_key=_key(ctx),
                request_digest=digest,
                actor_id=actor.staff_id,
                session_id=ctx.identity.session_id,
                security_revision=actor.security_revision,
                expected_revision=revision,
                generation=command.generation,
                claimant_id=attempt_id,
                lease_expires_at=lease,
                input_digest=row["source_digest"],
            )
        )
        return FinalizeReservation(
            dict(row), attempt_id, lease, revision, assembly_attempt
        )


def _object_identity(row, attempt_id: UUID) -> ObjectIdentity:
    return ObjectIdentity(
        row["organization_id"],
        row["patient_id"],
        attempt_id,
        "ATTACHMENT",
        row["id"],
        "ORIGINAL",
        row["generation"],
    )


def _failure_blob(
    ctx: FileRequest, attempt_id: UUID, source_digest: str, category: str
) -> bytes:
    marker = json.dumps(
        {"source_digest": source_digest, "failure": category},
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return b"FAIL" + seal_stage(ctx.keyring, attempt_id, marker)


def _candidate(ctx: FileRequest, attempt_id: UUID):
    blob = ctx.storage.read(
        str(attempt_id), ctx.policy.max_file_bytes + CANDIDATE_OVERHEAD
    )
    if blob.startswith(b"FAIL"):
        marker = json.loads(open_stage(ctx.keyring, attempt_id, blob[4:], 4096))
        if set(marker) != {"source_digest", "failure"} or marker["failure"] not in {
            "INVALID_CONTENT",
            "MALWARE",
        }:
            raise ContractError(503)
        return marker, None, None, sha256(blob).hexdigest()
    evidence, encrypted, identity = unpack_candidate(
        ctx.keyring, attempt_id, blob, ctx.policy.max_file_bytes
    )
    decrypt_object(ctx.keyring, identity, encrypted)
    return evidence, encrypted, identity, encrypted.ciphertext_digest


def _prepare_bytes(ctx: FileRequest, reservation: FinalizeReservation) -> None:
    row, attempt_id = reservation.row, reservation.attempt_id
    assembly_attempt = reservation.assembly_attempt
    if assembly_attempt is None:
        return
    source = ctx.storage.read(
        str(assembly_attempt), row["byte_length"] + ENVELOPE_OVERHEAD
    )
    plaintext = checked_digest(
        open_stage(ctx.keyring, assembly_attempt, source, row["byte_length"]),
        row["byte_length"],
        row["source_digest"],
    )
    try:
        evidence = scan_attachment(
            ctx.config,
            AttachmentInput(
                row["original_filename"], row["declared_mime"], row["attachment_class"]
            ),
            plaintext,
            ctx.settings.scan_timeout_seconds,
        )
    except ContractError as error:
        if error.status_code != 422:
            raise
        blob = _failure_blob(ctx, attempt_id, row["source_digest"], "INVALID_CONTENT")
    else:
        if evidence.outcome != "CLEAN":
            blob = _failure_blob(ctx, attempt_id, row["source_digest"], "MALWARE")
        else:
            encrypted = encrypt_object(
                ctx.keyring, _object_identity(row, attempt_id), plaintext
            )
            blob = pack_candidate(
                ctx.keyring, _object_identity(row, attempt_id), evidence, encrypted
            )
    if datetime.now(UTC) >= reservation.lease:
        raise ContractError(409)
    ctx.storage.write(
        str(attempt_id), blob, ctx.policy.max_file_bytes + CANDIDATE_OVERHEAD
    )


def _prepared_projection(ctx: FileRequest, reservation: FinalizeReservation) -> dict:
    if datetime.now(UTC) >= reservation.lease:
        raise ContractError(409)
    evidence, encrypted, identity, candidate_digest = _candidate(
        ctx, reservation.attempt_id
    )
    source_digest = (
        evidence["source_digest"] if encrypted is None else evidence.source_digest
    )
    if source_digest != reservation.row["source_digest"] or (
        identity is not None
        and identity != _object_identity(reservation.row, reservation.attempt_id)
    ):
        raise ContractError(409)
    return {
        "phase": "STAGED",
        "attempt_id": str(reservation.attempt_id),
        "generation": reservation.row["generation"],
        "revision": reservation.revision,
        "source_digest": source_digest,
        "candidate_digest": candidate_digest,
    }


def prepare_finalization(
    ctx: FileRequest, attachment_id: UUID, command: Generation
) -> dict:
    reservation = _reserve_finalization(ctx, attachment_id, command)
    if isinstance(reservation, dict):
        return reservation
    _prepare_bytes(ctx, reservation)
    return _prepared_projection(ctx, reservation)


def _publish_object(connection, row, attempt, evidence, encrypted) -> dict:
    object_id = attempt["attempt_id"]
    connection.execute(
        insert(private_objects).values(
            id=object_id,
            organization_id=row["organization_id"],
            patient_id=row["patient_id"],
            owner_kind="ATTACHMENT",
            attachment_id=row["id"],
            artifact_kind="ORIGINAL",
            generation=row["generation"],
            relative_locator=str(object_id),
            ciphertext_digest=encrypted.ciphertext_digest,
            ciphertext_length=encrypted.ciphertext_length,
            format_version=1,
            key_version=encrypted.key_version,
            nonce=encrypted.nonce,
            authentication_tag=encrypted.authentication_tag,
            source_digest=encrypted.source_digest,
            claimant_id=attempt["claimant_id"],
            lease_expires_at=attempt["lease_expires_at"],
        )
    )
    connection.execute(
        update(staging_attempts)
        .where(staging_attempts.c.attempt_id == object_id)
        .values(
            state="STAGED",
            candidate_digest=encrypted.ciphertext_digest,
            candidate_object_id=object_id,
        )
    )
    connection.execute(
        update(private_objects)
        .where(private_objects.c.id == object_id)
        .values(state="COMMITTED", claimant_id=None, lease_expires_at=None)
    )
    revision = row["revision"] + 1
    connection.execute(
        update(attachments)
        .where(attachments.c.id == row["id"])
        .values(
            state="CLEAN",
            revision=revision,
            private_object_id=object_id,
            finalized_at=text("clock_timestamp()"),
            detected_mime=evidence.detected_mime,
            scan_outcome="CLEAN",
            scan_engine=evidence.engine,
            scan_engine_version=evidence.engine_version,
            scan_source_digest=evidence.source_digest,
        )
    )
    connection.execute(
        update(staging_attempts)
        .where(staging_attempts.c.attempt_id == object_id)
        .values(
            state="COMMITTED",
            claimant_id=None,
            lease_expires_at=None,
        )
    )
    return metadata_projection(dict(row) | {"state": "CLEAN", "revision": revision})


def _publish_failure(
    ctx: FileRequest, connection, row, attempt, marker, digest: str
) -> None:
    state = "QUARANTINED" if ctx.policy.quarantine_on_failure else "REJECTED"
    connection.execute(
        update(staging_attempts)
        .where(staging_attempts.c.attempt_id == attempt["attempt_id"])
        .values(
            state="FAILED",
            candidate_digest=digest,
            claimant_id=None,
            lease_expires_at=None,
        )
    )
    connection.execute(
        update(attachments)
        .where(attachments.c.id == row["id"])
        .values(
            state=state,
            revision=row["revision"] + 1,
            failure_category=marker["failure"],
            scan_outcome="REJECTED",
            scan_source_digest=marker["source_digest"],
        )
    )


def publish_finalization(
    ctx: FileRequest, attachment_id: UUID, command: FinalizePublish
) -> dict:
    if command.expected_revision == 0:
        raise ContractError(409)
    digest = _finalize_digest(
        attachment_id,
        Generation(
            generation=command.generation,
            expected_revision=command.expected_revision - 1,
        ),
    )
    candidate_error = None
    try:
        evidence, encrypted, identity, candidate_digest = _candidate(
            ctx, command.attempt_id
        )
    except ContractError as error:
        candidate_error = error
    with ctx.transaction() as (connection, actor):
        row = attachment_row(connection, actor, attachment_id)
        require_uploader(ctx, actor, row)
        if (
            row["generation"] != command.generation
            or row["source_digest"] != command.source_digest
        ):
            raise ContractError(409)
        saved = _saved_finalization(connection, actor, ctx, row, digest)
        if saved is not None:
            return saved
        require_quota(ctx, connection)
        require_matching_revision(command.expected_revision, row["revision"])
        attempt = _attempt(connection, row, ctx, digest)
        now = connection.scalar(text("SELECT clock_timestamp()"))
        if (
            row["state"] != "SCANNING"
            or attempt is None
            or attempt["attempt_id"] != command.attempt_id
            or attempt["state"] != "RESERVED"
            or attempt["lease_expires_at"] <= now
            or attempt["expected_revision"] != row["revision"]
            or attempt["input_digest"] != command.source_digest
        ):
            raise ContractError(409)
        if candidate_error is not None:
            raise candidate_error
        if candidate_digest != command.candidate_digest:
            raise ContractError(409)
        if encrypted is None:
            if evidence["source_digest"] != command.source_digest:
                raise ContractError(409)
            _publish_failure(ctx, connection, row, attempt, evidence, candidate_digest)
        else:
            if (
                identity != _object_identity(row, command.attempt_id)
                or encrypted.source_digest != command.source_digest
                or encrypted.ciphertext_length != row["byte_length"]
                or evidence.detected_mime != row["declared_mime"]
            ):
                raise ContractError(409)
            projection = _publish_object(connection, row, attempt, evidence, encrypted)
            _audit_receipt(
                connection,
                TenantReceiptQuery(actor, FINALIZE, _key(ctx), digest),
                row["patient_id"],
                projection,
            )
    if encrypted is None:
        raise ContractError(422)
    return projection


def finalize_status(
    ctx: FileRequest, attachment_id: UUID, command: FinalizeStatus
) -> dict:
    with ctx.transaction() as (connection, actor):
        row = attachment_row(connection, actor, attachment_id)
        require_uploader(ctx, actor, row)
        if row["generation"] != command.generation:
            raise ContractError(409)
        saved = _saved_finalization(connection, actor, ctx, row, command.request_digest)
        if saved is not None:
            return {**saved, "phase": "COMMITTED"}
        attempt = _attempt(connection, row, ctx, command.request_digest)
        if attempt is None:
            return {
                "phase": "ABSENT",
                "revision": row["revision"],
                "generation": row["generation"],
            }
        if attempt["state"] != "RESERVED":
            return {
                "phase": "ABORTED",
                "revision": row["revision"],
                "generation": row["generation"],
            }
        reservation = FinalizeReservation(
            dict(row),
            attempt["attempt_id"],
            attempt["lease_expires_at"],
            row["revision"],
            None,
        )
    try:
        return _prepared_projection(ctx, reservation)
    except ContractError:
        return {
            "phase": "PENDING",
            "revision": reservation.revision,
            "generation": command.generation,
        }
