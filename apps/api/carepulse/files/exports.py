"""Reserve, extract, privately render and atomically publish a single record."""

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import Connection, func, insert, select, text, update

from carepulse.files.context import FileRequest
from carepulse.files.crypto import ObjectIdentity
from carepulse.files.export_candidates import (
    ExportCandidate,
    read_candidate,
    write_candidate,
)
from carepulse.files.export_contracts import (
    ExportStatus,
    ExtractExport,
    PublishExport,
    ReserveExport,
)
from carepulse.files.export_snapshot import SCHEMA_VERSION, extract_snapshot
from carepulse.files.tables import (
    export_artifacts,
    patient_exports,
    private_objects,
    staging_attempts,
)
from carepulse.identity.contracts import ContractError, normalized_command_digest
from carepulse.identity.receipts import (
    Receipt,
    TenantReceiptQuery,
    insert_tenant_receipt,
    resolve_tenant_receipt,
)
from carepulse.notifications.evidence import append_sensitive_audit

OPERATION = "exports.create"
PHASE = "EXPORT_EXTRACT"
CONTENT_TYPES = {"pdf": "application/pdf", "csv": "text/csv; charset=utf-8"}
MANIFEST_TYPE = "application/json; charset=utf-8"


def _key(ctx: FileRequest) -> str:
    key = ctx.identity.idempotency_key
    if not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", key):
        raise ContractError(422)
    return key


def _now(connection: Connection) -> datetime:
    return connection.scalar(select(func.clock_timestamp()))


def export_row(connection: Connection, actor, export_id: UUID):
    row = (
        connection.execute(
            select(patient_exports).where(
                patient_exports.c.organization_id == actor.organization_id,
                patient_exports.c.id == export_id,
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ContractError(404)
    return row


def _key_row(connection: Connection, actor, patient_id: UUID, key: str):
    return (
        connection.execute(
            select(patient_exports).where(
                patient_exports.c.organization_id == actor.organization_id,
                patient_exports.c.patient_id == patient_id,
                patient_exports.c.creator_id == actor.staff_id,
                patient_exports.c.operation == OPERATION,
                patient_exports.c.idempotency_key == key,
            )
        )
        .mappings()
        .one_or_none()
    )


def _check_key(row, digest: str) -> None:
    if row["request_digest"] != digest:
        raise ContractError(409, "IDEMPOTENCY_CONFLICT")


def _attempt(connection: Connection, ctx: FileRequest, row):
    columns = staging_attempts.c
    result = (
        connection.execute(
            select(staging_attempts).where(
                columns.organization_id == row["organization_id"],
                columns.patient_id == row["patient_id"],
                columns.export_id == row["id"],
                columns.generation == row["generation"],
                columns.phase == PHASE,
                columns.actor_id == row["creator_id"],
                columns.idempotency_key == row["idempotency_key"],
                columns.request_digest == row["request_digest"],
            )
        )
        .mappings()
        .one_or_none()
    )
    if result is None:
        raise ContractError(409)
    if result["session_id"] != ctx.identity.session_id or result[
        "security_revision"
    ] != int(ctx.identity.security_revision):
        raise ContractError(403)
    return result


def _saved(connection: Connection, actor, row) -> dict:
    query = TenantReceiptQuery(
        actor, OPERATION, row["idempotency_key"], row["request_digest"]
    )
    saved = resolve_tenant_receipt(connection, query)
    if saved is None:
        raise ContractError(503)
    data, revision = saved
    if (
        data.get("export_id") != str(row["id"])
        or data.get("patient_id") != str(row["patient_id"])
        or data.get("generation") != row["generation"]
        or data.get("state") != "READY"
        or revision != row["revision"]
    ):
        raise ContractError(503)
    return {**data, "phase": "COMMITTED"}


def _quota(ctx: FileRequest, connection: Connection) -> tuple[int, int]:
    return tuple(
        connection.execute(
            text("SELECT * FROM public.f01_b22_reservation_totals()")
        ).one()
    )


def _reservation_size(ctx: FileRequest, connection: Connection) -> int:
    count, used = _quota(ctx, connection)
    remaining = ctx.policy.max_total_storage_bytes_per_record - used
    if count + 2 > ctx.policy.max_files_per_record or remaining < 2:
        raise ContractError(409)
    return min(remaining, 2 * ctx.policy.max_file_bytes)


def _new_attempt(
    ctx: FileRequest,
    connection: Connection,
    actor,
    row,
    attempt_id: UUID,
    lease: datetime,
    reserved: int,
):
    connection.execute(
        insert(staging_attempts).values(
            attempt_id=attempt_id,
            organization_id=actor.organization_id,
            patient_id=row["patient_id"],
            owner_kind="EXPORT",
            export_id=row["id"],
            operation=OPERATION,
            idempotency_key=row["idempotency_key"],
            request_digest=row["request_digest"],
            phase=PHASE,
            actor_id=actor.staff_id,
            session_id=ctx.identity.session_id,
            security_revision=actor.security_revision,
            expected_revision=row["revision"],
            generation=row["generation"],
            claimant_id=attempt_id,
            lease_expires_at=lease,
            relative_locator=str(attempt_id),
            input_digest=row["request_digest"],
            b22_manifest_locator=uuid4(),
            b22_reserved_bytes=reserved,
        )
    )
    return _attempt(connection, ctx, row)


@dataclass(frozen=True, slots=True, repr=False)
class Preparation:
    row: dict
    attempt: dict

    def projection(self, phase: str) -> dict:
        return {
            "export_id": str(self.row["id"]),
            "patient_id": str(self.row["patient_id"]),
            "generation": self.row["generation"],
            "revision": self.row["revision"],
            "request_digest": self.row["request_digest"],
            "phase": phase,
        }

    def identity(self, kind: str) -> ObjectIdentity:
        object_id = (
            self.attempt["attempt_id"]
            if kind == "RECORD"
            else self.attempt["b22_manifest_locator"]
        )
        return ObjectIdentity(
            self.row["organization_id"],
            self.row["patient_id"],
            object_id,
            "EXPORT",
            self.row["id"],
            kind,
            self.row["generation"],
        )

    def active(self, now: datetime) -> bool:
        return (
            self.row["state"] == "PREPARING"
            and self.attempt["state"] == "RESERVED"
            and self.attempt["claimant_id"]
            == self.row["claimant_id"]
            == self.attempt["attempt_id"]
            and self.attempt["lease_expires_at"] == self.row["lease_expires_at"]
            and self.row["lease_expires_at"] is not None
            and self.row["lease_expires_at"] > now
        )


def _preparation(connection: Connection, ctx: FileRequest, row) -> Preparation:
    return Preparation(dict(row), dict(_attempt(connection, ctx, row)))


def _candidate_pair(
    ctx: FileRequest, prepared: Preparation
) -> tuple[ExportCandidate, ExportCandidate]:
    digest = prepared.row["snapshot_digest"]
    if digest is None:
        raise ContractError(409)
    return (
        read_candidate(ctx, prepared.identity("RECORD"), digest),
        read_candidate(ctx, prepared.identity("MANIFEST"), digest),
    )


def _prepared_projection(ctx: FileRequest, prepared: Preparation) -> dict:
    if not prepared.active(datetime.now(UTC)):
        return prepared.projection("ABORTED")
    if prepared.row["as_of"] is None:
        return prepared.projection("RESERVED")
    try:
        record, manifest = _candidate_pair(ctx, prepared)
    except ContractError:
        return prepared.projection("PENDING")
    return {
        **prepared.projection("STAGED"),
        "attempt_id": str(prepared.attempt["attempt_id"]),
        "snapshot_digest": prepared.row["snapshot_digest"],
        "record_object_id": str(prepared.identity("RECORD").object_id),
        "manifest_object_id": str(prepared.identity("MANIFEST").object_id),
        "record_digest": record.encrypted.ciphertext_digest,
        "manifest_digest": manifest.encrypted.ciphertext_digest,
    }


def reserve_export(ctx: FileRequest, patient_id: UUID, command: ReserveExport) -> dict:
    key = _key(ctx)
    digest = normalized_command_digest(
        OPERATION, command, target={"patient_id": patient_id}
    )
    with ctx.transaction() as (connection, actor):
        row = _key_row(connection, actor, patient_id, key)
        if row is not None:
            _check_key(row, digest)
            if row["state"] == "READY":
                return _saved(connection, actor, row)
            if row["state"] != "FAILED":
                prepared = _preparation(connection, ctx, row)
            else:
                if not connection.scalar(
                    text("SELECT public.f01_b22_reprepare_allowed()")
                ):
                    raise ContractError(409)
                reserved = _reservation_size(ctx, connection)
                attempt_id = uuid4()
                lease = _now(connection) + timedelta(seconds=ctx.settings.lease_seconds)
                changes = {
                    "state": "PREPARING",
                    "revision": row["revision"] + 1,
                    "generation": row["generation"] + 1,
                    "as_of": None,
                    "snapshot_digest": None,
                    "claimant_id": attempt_id,
                    "lease_expires_at": lease,
                }
                connection.execute(
                    update(patient_exports)
                    .where(patient_exports.c.id == row["id"])
                    .values(**changes)
                )
                current = dict(row) | changes
                prepared = Preparation(
                    current,
                    dict(
                        _new_attempt(
                            ctx, connection, actor, current, attempt_id, lease, reserved
                        )
                    ),
                )
        else:
            reserved = _reservation_size(ctx, connection)
            attempt_id = uuid4()
            now = _now(connection)
            lease = now + timedelta(seconds=ctx.settings.lease_seconds)
            current = {
                "id": uuid4(),
                "organization_id": actor.organization_id,
                "patient_id": patient_id,
                "creator_id": actor.staff_id,
                "creator_role": actor.role,
                "format": command.format,
                "schema_version": SCHEMA_VERSION,
                "purpose": command.purpose,
                "recipient_reference": command.recipient,
                "verification_method": command.verification.method,
                "verification_outcome": command.verification.outcome,
                "verifier_id": actor.staff_id,
                "verified_at": now,
                "created_at": now,
                "operation": OPERATION,
                "idempotency_key": key,
                "request_digest": digest,
                "state": "PREPARING",
                "generation": 1,
                "revision": 0,
                "as_of": None,
                "snapshot_digest": None,
                "claimant_id": attempt_id,
                "lease_expires_at": lease,
            }
            connection.execute(insert(patient_exports).values(**current))
            prepared = Preparation(
                current,
                dict(
                    _new_attempt(
                        ctx, connection, actor, current, attempt_id, lease, reserved
                    )
                ),
            )
    return _prepared_projection(ctx, prepared)


def export_status(ctx: FileRequest, patient_id: UUID, command: ExportStatus) -> dict:
    key = _key(ctx)
    with ctx.transaction() as (connection, actor):
        row = _key_row(connection, actor, patient_id, key)
        if row is None:
            return {"phase": "ABSENT", "revision": 0}
        _check_key(row, command.request_digest)
        if command.generation is not None and command.generation != row["generation"]:
            raise ContractError(409)
        if row["state"] == "READY":
            return _saved(connection, actor, row)
        if row["state"] == "FAILED":
            return {
                "phase": "ABORTED",
                "revision": row["revision"],
                "generation": row["generation"],
            }
        prepared = _preparation(connection, ctx, row)
    return _prepared_projection(ctx, prepared)


def _check_command(row, command: ExtractExport, ctx: FileRequest) -> None:
    if (
        row["creator_id"] != UUID(ctx.identity.staff_id)
        or row["patient_id"] != command.patient_id
        or row["idempotency_key"] != _key(ctx)
    ):
        raise ContractError(404)
    _check_key(row, command.request_digest)
    if row["generation"] != command.generation:
        raise ContractError(409)


def _render(ctx: FileRequest, prepared: Preparation, snapshot: dict) -> None:
    # Renderer dependencies are deliberately loaded only for export generation.
    from carepulse.files.export_csv import render_csv
    from carepulse.files.export_pdf import render_pdf

    try:
        record = (render_pdf if prepared.row["format"] == "pdf" else render_csv)(
            snapshot
        )
        manifest = json.dumps(
            snapshot["manifest"],
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except Exception:  # noqa: BLE001 - third-party renderer errors can contain private text
        # Renderer errors must not copy untrusted medical data into logs.
        raise ContractError(503) from None
    if (
        not prepared.active(datetime.now(UTC))
        or len(record) + len(manifest) > prepared.attempt["b22_reserved_bytes"]
    ):
        raise ContractError(409)
    for kind, content in (("RECORD", record), ("MANIFEST", manifest)):
        if not prepared.active(datetime.now(UTC)):
            raise ContractError(409)
        write_candidate(
            ctx, prepared.identity(kind), prepared.row["snapshot_digest"], content
        )


def extract_export(ctx: FileRequest, export_id: UUID, command: ExtractExport) -> dict:
    with ctx.transaction() as (connection, actor):
        row = export_row(connection, actor, export_id)
        _check_command(row, command, ctx)
        if row["state"] == "READY":
            if command.expected_revision != row["revision"] - 2:
                raise ContractError(409)
            return _saved(connection, actor, row)
        prepared = _preparation(connection, ctx, row)
        if (
            not prepared.active(_now(connection))
            or row["revision"] != command.expected_revision
            or row["as_of"] is not None
        ):
            raise ContractError(409)
        snapshot, digest = extract_snapshot(connection)
        as_of = datetime.fromisoformat(snapshot["as_of"])
        changes = {
            "as_of": as_of,
            "snapshot_digest": digest,
            "revision": row["revision"] + 1,
        }
        connection.execute(
            update(patient_exports)
            .where(patient_exports.c.id == export_id)
            .values(**changes)
        )
        prepared = Preparation(dict(row) | changes, prepared.attempt)
    # Neither rendering nor file I/O runs within the protected DB transaction.
    _render(ctx, prepared, snapshot)
    return _prepared_projection(ctx, prepared)


def _read_publish_candidates(ctx: FileRequest, export_id: UUID, command: PublishExport):
    candidates = []
    for kind, object_id, digest in (
        ("RECORD", command.record_object_id, command.record_digest),
        ("MANIFEST", command.manifest_object_id, command.manifest_digest),
    ):
        identity = ObjectIdentity(
            UUID(ctx.identity.organization_id),
            command.patient_id,
            object_id,
            "EXPORT",
            export_id,
            kind,
            command.generation,
        )
        candidate = read_candidate(ctx, identity, command.snapshot_digest)
        if candidate.encrypted.ciphertext_digest != digest:
            raise ContractError(409)
        candidates.append(candidate.encrypted)
    return tuple(candidates)


def _insert_candidates(
    connection: Connection, prepared: Preparation, encrypted: tuple
) -> None:
    for kind, candidate in zip(("RECORD", "MANIFEST"), encrypted, strict=True):
        identity = prepared.identity(kind)
        connection.execute(
            insert(private_objects).values(
                id=identity.object_id,
                organization_id=identity.organization_id,
                patient_id=identity.patient_id,
                owner_kind="EXPORT",
                export_id=identity.owner_id,
                artifact_kind=kind,
                generation=identity.generation,
                relative_locator=str(identity.object_id),
                ciphertext_digest=candidate.ciphertext_digest,
                ciphertext_length=candidate.ciphertext_length,
                format_version=identity.format_version,
                key_version=candidate.key_version,
                nonce=candidate.nonce,
                authentication_tag=candidate.authentication_tag,
                source_digest=candidate.source_digest,
                claimant_id=prepared.attempt["claimant_id"],
                lease_expires_at=prepared.attempt["lease_expires_at"],
            )
        )


def _commit_artifacts(
    connection: Connection, prepared: Preparation, encrypted: tuple
) -> dict:
    attempt_id = prepared.attempt["attempt_id"]
    record_id, manifest_id = (
        prepared.identity(kind).object_id for kind in ("RECORD", "MANIFEST")
    )
    connection.execute(
        update(staging_attempts)
        .where(staging_attempts.c.attempt_id == attempt_id)
        .values(
            state="STAGED",
            snapshot_digest=prepared.row["snapshot_digest"],
            candidate_digest=encrypted[0].ciphertext_digest,
            candidate_object_id=record_id,
            manifest_object_id=manifest_id,
        )
    )
    result = {}
    for kind, object_id, candidate in zip(
        ("RECORD", "MANIFEST"), (record_id, manifest_id), encrypted, strict=True
    ):
        connection.execute(
            update(private_objects)
            .where(private_objects.c.id == object_id)
            .values(
                state="COMMITTED",
                claimant_id=None,
                lease_expires_at=None,
            )
        )
        artifact_id = uuid4()
        connection.execute(
            insert(export_artifacts).values(
                id=artifact_id,
                organization_id=prepared.row["organization_id"],
                patient_id=prepared.row["patient_id"],
                export_id=prepared.row["id"],
                generation=prepared.row["generation"],
                kind=kind,
                private_object_id=object_id,
                content_type=CONTENT_TYPES[prepared.row["format"]]
                if kind == "RECORD"
                else MANIFEST_TYPE,
                content_digest=candidate.source_digest,
                byte_length=candidate.ciphertext_length,
            )
        )
        result[f"{kind.lower()}_artifact_id"] = str(artifact_id)
    return result


def _commit_ready(
    connection: Connection, actor, prepared: Preparation, artifacts: dict
) -> dict:
    row = prepared.row
    projection = dict(
        export_id=str(row["id"]),
        patient_id=str(row["patient_id"]),
        generation=row["generation"],
        revision=row["revision"] + 1,
        as_of=row["as_of"].isoformat(),
        state="READY",
        **artifacts,
    )
    audit_id = append_sensitive_audit(
        connection,
        {
            "organization_id": actor.organization_id,
            "actor_staff_id": actor.staff_id,
            "actor_role": actor.role,
            "action": "PATIENT_EXPORT_READY",
            "correlation_id": str(uuid4()),
            "after_state": {
                "patient_id": str(row["patient_id"]),
                "export_id": str(row["id"]),
                "purpose": row["purpose"],
                "recipient_reference": row["recipient_reference"],
                "verification_method": row["verification_method"],
                "verification_outcome": row["verification_outcome"],
                "verifier_id": str(row["verifier_id"]),
                "verified_at": row["verified_at"].isoformat(),
            },
        },
    )
    receipt_id = insert_tenant_receipt(
        connection,
        Receipt(
            actor_id=actor.staff_id,
            organization_id=actor.organization_id,
            staff_id=actor.staff_id,
            operation=OPERATION,
            idempotency_key=row["idempotency_key"],
            request_digest=row["request_digest"],
            result_projection=projection,
            result_revision=projection["revision"],
        ),
    )
    connection.execute(
        update(patient_exports)
        .where(patient_exports.c.id == row["id"])
        .values(
            state="READY",
            revision=projection["revision"],
            success_audit_id=audit_id,
            receipt_id=receipt_id,
            claimant_id=None,
            lease_expires_at=None,
        )
    )
    connection.execute(
        update(staging_attempts)
        .where(staging_attempts.c.attempt_id == prepared.attempt["attempt_id"])
        .values(
            state="COMMITTED",
            claimant_id=None,
            lease_expires_at=None,
        )
    )
    return {**projection, "phase": "COMMITTED"}


def publish_export(ctx: FileRequest, export_id: UUID, command: PublishExport) -> dict:
    encrypted, preparation_error = None, None
    try:
        encrypted = _read_publish_candidates(ctx, export_id, command)
    except ContractError as error:
        preparation_error = error
    with ctx.transaction() as (connection, actor):
        row = export_row(connection, actor, export_id)
        _check_command(row, command, ctx)
        prepared = _preparation(connection, ctx, row)
        if (
            prepared.attempt["attempt_id"] != command.attempt_id
            or prepared.identity("RECORD").object_id != command.record_object_id
            or prepared.identity("MANIFEST").object_id != command.manifest_object_id
            or row["snapshot_digest"] != command.snapshot_digest
        ):
            raise ContractError(409)
        if row["state"] == "READY":
            # A completed replay must match the immutable published pair.
            objects = connection.execute(
                select(private_objects.c.id, private_objects.c.ciphertext_digest).where(
                    private_objects.c.organization_id == row["organization_id"],
                    private_objects.c.export_id == export_id,
                    private_objects.c.generation == row["generation"],
                    private_objects.c.state == "COMMITTED",
                )
            ).all()
            if (
                dict(objects)
                != {
                    command.record_object_id: command.record_digest,
                    command.manifest_object_id: command.manifest_digest,
                }
                or command.expected_revision != row["revision"] - 1
            ):
                raise ContractError(409)
            return _saved(connection, actor, row)
        if (
            not prepared.active(_now(connection))
            or row["revision"] != command.expected_revision
        ):
            raise ContractError(409)
        if preparation_error is not None:
            raise preparation_error
        count, reserved = _quota(ctx, connection)
        if (
            sum(item.ciphertext_length for item in encrypted)
            > prepared.attempt["b22_reserved_bytes"]
            or count > ctx.policy.max_files_per_record
            or reserved > ctx.policy.max_total_storage_bytes_per_record
        ):
            raise ContractError(409)
        _insert_candidates(connection, prepared, encrypted)
        artifacts = _commit_artifacts(connection, prepared, encrypted)
        return _commit_ready(connection, actor, prepared, artifacts)
