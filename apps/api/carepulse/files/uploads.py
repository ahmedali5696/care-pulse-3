"""Independently signed, contiguous staged upload and publication phases."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

from sqlalchemy import insert, select, text, update

from carepulse.files.candidates import checked_digest
from carepulse.files.context import (
    FileRequest,
    attachment_row,
    require_quota,
    require_uploader,
)
from carepulse.files.contracts import MAX_CHUNK, ChunkIdentity, ChunkPublish, ChunkStage
from carepulse.files.crypto import ENVELOPE_OVERHEAD, open_stage, seal_stage
from carepulse.files.tables import attachments, staging_attempts, upload_chunks
from carepulse.identity.contracts import ContractError, require_matching_revision


@dataclass(frozen=True, slots=True)
class ChunkReservation:
    attempt_id: UUID
    lease_expires_at: datetime
    revision: int
    prefix: tuple
    existing: bool


def _chunk_fields(chunk: ChunkIdentity) -> dict:
    return {
        "generation": chunk.generation,
        "chunk_offset": chunk.offset,
        "chunk_length": chunk.chunk_length,
        "chunk_digest": chunk.chunk_digest,
        "total_length": chunk.total_length,
        "whole_digest": chunk.whole_digest,
    }


def _exact_chunk(row, chunk: ChunkIdentity) -> bool:
    return all(row[name] == expected for name, expected in _chunk_fields(chunk).items())


def _ack(row) -> dict:
    return {
        "attempt_id": str(row["attempt_id"]),
        "generation": row["generation"],
        "offset": row["chunk_offset"],
        "chunk_length": row["chunk_length"],
        "chunk_digest": row["chunk_digest"],
        "committed_offset": row["committed_offset"],
        "revision": row["committed_revision"],
        "state": "STAGED"
        if row["committed_offset"] == row["total_length"]
        else "UPLOADING",
    }


def _stage_response(chunk: ChunkIdentity, reservation: ChunkReservation) -> dict:
    return {
        **chunk.model_dump(mode="json"),
        "attempt_id": str(reservation.attempt_id),
        "revision": reservation.revision,
        "phase": "STAGED",
    }


def _upload_identity(row, generation: int, chunk: ChunkIdentity | None = None):
    if row["generation"] != generation or row["state"] in (
        "FAILED",
        "REJECTED",
        "QUARANTINED",
        "CLEANUP_CLAIMED",
        "DISPOSED",
    ):
        raise ContractError(409)
    if chunk is not None and (
        chunk.total_length != row["reserved_bytes"]
        or (
            row["total_length"] is not None
            and (
                chunk.total_length != row["total_length"]
                or chunk.whole_digest != row["whole_digest"]
            )
        )
    ):
        raise ContractError(409)


def _position(connection, row, chunk: ChunkIdentity):
    return (
        connection.execute(
            select(upload_chunks).where(
                upload_chunks.c.organization_id == row["organization_id"],
                upload_chunks.c.attachment_id == row["id"],
                upload_chunks.c.generation == chunk.generation,
                upload_chunks.c.chunk_offset == chunk.offset,
            )
        )
        .mappings()
        .one_or_none()
    )


def _pending(connection, row, chunk: ChunkIdentity):
    attempts = (
        connection.execute(
            select(staging_attempts).where(
                staging_attempts.c.organization_id == row["organization_id"],
                staging_attempts.c.attachment_id == row["id"],
                staging_attempts.c.generation == chunk.generation,
                staging_attempts.c.phase == "ATTACHMENT_UPLOAD",
                staging_attempts.c.chunk_offset == chunk.offset,
                staging_attempts.c.state.in_(("RESERVED", "STAGED")),
            )
        )
        .mappings()
        .all()
    )
    if len(attempts) > 1:
        raise ContractError(409)
    if attempts and not _exact_chunk(attempts[0], chunk):
        raise ContractError(409)
    return attempts[0] if attempts else None


def _owned_attempt(ctx: FileRequest, attempt, actor):
    if (
        attempt["actor_id"] != actor.staff_id
        or attempt["session_id"] != ctx.identity.session_id
        or attempt["security_revision"] != actor.security_revision
    ):
        raise ContractError(403)


def _prefix(connection, row):
    return tuple(
        connection.execute(
            select(upload_chunks)
            .where(
                upload_chunks.c.organization_id == row["organization_id"],
                upload_chunks.c.attachment_id == row["id"],
                upload_chunks.c.generation == row["generation"],
            )
            .order_by(upload_chunks.c.chunk_offset)
        )
        .mappings()
        .all()
    )


def _reserve(
    ctx: FileRequest, attachment_id: UUID, command: ChunkStage, chunk: ChunkIdentity
):
    with ctx.transaction() as (connection, actor):
        row = attachment_row(connection, actor, attachment_id)
        require_uploader(ctx, actor, row)
        _upload_identity(row, chunk.generation, chunk)
        require_quota(ctx, connection)
        committed = _position(connection, row, chunk)
        if committed is not None:
            if not _exact_chunk(committed, chunk):
                raise ContractError(409)
            return {**_ack(committed), "phase": "COMMITTED"}
        require_matching_revision(command.expected_revision, row["revision"])
        if (
            row["state"] not in ("INITIATED", "UPLOADING")
            or row["committed_offset"] != chunk.offset
        ):
            raise ContractError(409)
        pending = _pending(connection, row, chunk)
        if pending is not None:
            _owned_attempt(ctx, pending, actor)
            return ChunkReservation(
                pending["attempt_id"],
                pending["lease_expires_at"],
                row["revision"],
                (),
                True,
            )
        revision = row["revision"]
        if row["state"] == "INITIATED":
            revision += 1
            connection.execute(
                update(attachments)
                .where(attachments.c.id == attachment_id)
                .values(
                    state="UPLOADING",
                    revision=revision,
                    total_length=chunk.total_length,
                    whole_digest=chunk.whole_digest,
                )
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
                operation="attachments.upload",
                phase="ATTACHMENT_UPLOAD",
                idempotency_key=ctx.identity.idempotency_key,
                request_digest=ctx.identity.body_sha256,
                input_digest=chunk.chunk_digest,
                actor_id=actor.staff_id,
                session_id=ctx.identity.session_id,
                security_revision=actor.security_revision,
                expected_revision=revision,
                claimant_id=attempt_id,
                lease_expires_at=lease,
                **_chunk_fields(chunk),
            )
        )
        prefix = (
            _prefix(connection, row)
            if chunk.offset + chunk.chunk_length == chunk.total_length
            else ()
        )
        return ChunkReservation(attempt_id, lease, revision, prefix, False)


def _validate_candidate(
    ctx: FileRequest, attempt_id: UUID, chunk: ChunkIdentity
) -> bytes:
    final = chunk.offset + chunk.chunk_length == chunk.total_length
    length = chunk.total_length if final else chunk.chunk_length
    blob = ctx.storage.read(str(attempt_id), length + ENVELOPE_OVERHEAD)
    candidate = open_stage(ctx.keyring, attempt_id, blob, length)
    checked_digest(
        candidate, length, chunk.whole_digest if final else chunk.chunk_digest
    )
    checked_digest(
        candidate[-chunk.chunk_length :], chunk.chunk_length, chunk.chunk_digest
    )
    return candidate


def _assemble(
    ctx: FileRequest, reservation: ChunkReservation, chunk: ChunkIdentity, body: bytes
) -> bytes:
    if chunk.offset + chunk.chunk_length != chunk.total_length:
        return body
    assembled = bytearray()
    for row in reservation.prefix:
        if row["chunk_offset"] != len(assembled):
            raise ContractError(409)
        attempt_id = row["attempt_id"]
        length = row["chunk_length"]
        blob = ctx.storage.read(str(attempt_id), length + ENVELOPE_OVERHEAD)
        part = open_stage(ctx.keyring, attempt_id, blob, length)
        assembled.extend(checked_digest(part, length, row["chunk_digest"]))
    if len(assembled) != chunk.offset:
        raise ContractError(409)
    assembled.extend(body)
    return checked_digest(bytes(assembled), chunk.total_length, chunk.whole_digest)


def stage_chunk(
    ctx: FileRequest, attachment_id: UUID, command: ChunkStage, body: bytes
) -> dict:
    digest = sha256(body).hexdigest()
    if (
        command.total_length > ctx.policy.max_file_bytes
        or command.offset >= command.total_length
        or command.offset % MAX_CHUNK != 0
        or len(body) != min(MAX_CHUNK, command.total_length - command.offset)
        or ctx.identity.body_sha256 != digest
        or ctx.identity.idempotency_key
        != f"upload:{command.generation}:{command.offset}"
    ):
        raise ContractError(422)
    chunk = ChunkIdentity(
        generation=command.generation,
        offset=command.offset,
        chunk_length=len(body),
        chunk_digest=digest,
        total_length=command.total_length,
        whole_digest=command.whole_digest,
    )
    if command.offset == 0 and len(body) == command.total_length:
        checked_digest(body, command.total_length, command.whole_digest)
    reservation = _reserve(ctx, attachment_id, command, chunk)
    if isinstance(reservation, dict):
        return reservation
    if datetime.now(UTC) >= reservation.lease_expires_at:
        raise ContractError(409)
    if not reservation.existing:
        candidate = _assemble(ctx, reservation, chunk, body)
        sealed = seal_stage(ctx.keyring, reservation.attempt_id, candidate)
        ctx.storage.write(
            str(reservation.attempt_id),
            sealed,
            ctx.policy.max_file_bytes + ENVELOPE_OVERHEAD,
        )
    _validate_candidate(ctx, reservation.attempt_id, chunk)
    if datetime.now(UTC) >= reservation.lease_expires_at:
        raise ContractError(409)
    return _stage_response(chunk, reservation)


def publish_chunk(ctx: FileRequest, attachment_id: UUID, command: ChunkPublish) -> dict:
    candidate_error = None
    try:
        _validate_candidate(ctx, command.attempt_id, command)
    except ContractError as error:
        candidate_error = error
    with ctx.transaction() as (connection, actor):
        row = attachment_row(connection, actor, attachment_id)
        require_uploader(ctx, actor, row)
        _upload_identity(row, command.generation, command)
        require_quota(ctx, connection)
        committed = _position(connection, row, command)
        if committed is not None:
            if (
                not _exact_chunk(committed, command)
                or committed["attempt_id"] != command.attempt_id
            ):
                raise ContractError(409)
            return _ack(committed)
        require_matching_revision(command.expected_revision, row["revision"])
        attempt = _pending(connection, row, command)
        if (
            attempt is None
            or attempt["attempt_id"] != command.attempt_id
            or attempt["expected_revision"] != row["revision"]
            or attempt["claimant_id"] != command.attempt_id
            or attempt["lease_expires_at"]
            <= connection.scalar(text("SELECT clock_timestamp()"))
        ):
            raise ContractError(409)
        _owned_attempt(ctx, attempt, actor)
        if candidate_error is not None:
            raise candidate_error
        final = command.offset + command.chunk_length == command.total_length
        evidence = (
            {
                "assembly_length": command.total_length,
                "assembly_digest": command.whole_digest,
                "assembly_outcome": "VERIFIED",
            }
            if final
            else {}
        )
        connection.execute(
            update(staging_attempts)
            .where(staging_attempts.c.attempt_id == command.attempt_id)
            .values(
                state="STAGED",
                candidate_digest=command.chunk_digest,
                **evidence,
            )
        )
        committed = {
            "organization_id": actor.organization_id,
            "patient_id": row["patient_id"],
            "attachment_id": attachment_id,
            "attempt_id": command.attempt_id,
            "committed_offset": command.offset + command.chunk_length,
            "committed_revision": row["revision"] + 1,
            **_chunk_fields(command),
        }
        connection.execute(insert(upload_chunks).values(**committed))
        return _ack(committed)


def upload_status(
    ctx: FileRequest, attachment_id: UUID, generation: int, chunk: ChunkIdentity | None
) -> dict:
    pending = None
    with ctx.transaction() as (connection, actor):
        row = attachment_row(connection, actor, attachment_id)
        require_uploader(ctx, actor, row)
        _upload_identity(row, generation, chunk)
        require_quota(ctx, connection)
        status = {
            name: row[name]
            for name in ("generation", "revision", "state", "committed_offset")
        }
        if chunk is None:
            return status
        committed = _position(connection, row, chunk)
        if committed is not None:
            if not _exact_chunk(committed, chunk):
                raise ContractError(409)
            return {
                **status,
                "phase": "COMMITTED",
                "attempt_id": str(committed["attempt_id"]),
                "ack": _ack(committed),
            }
        pending = _pending(connection, row, chunk)
        if pending is None:
            if chunk.offset != row["committed_offset"]:
                raise ContractError(409)
            return {**status, "phase": "ABSENT"}
        _owned_attempt(ctx, pending, actor)
    status |= {"phase": "PENDING", "attempt_id": str(pending["attempt_id"])}
    if pending["lease_expires_at"] > datetime.now(UTC):
        try:
            _validate_candidate(ctx, pending["attempt_id"], chunk)
        except ContractError:
            return status
        status["phase"] = "STAGED"
    return status
