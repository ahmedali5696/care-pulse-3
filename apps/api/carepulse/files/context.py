"""One fresh signed transaction per file phase; external work stays outside it."""

from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError

from carepulse.config import FileRuntimeSettings, ServiceConfig
from carepulse.files.crypto import parse_keyring
from carepulse.files.permissions import can_attach
from carepulse.files.storage import PrivateStorage
from carepulse.files.tables import attachments
from carepulse.identity.authorization import protected_transaction
from carepulse.identity.contracts import ContractError
from carepulse.identity.signing import CanonicalEnvelope


@dataclass(frozen=True, slots=True, repr=False)
class FileRequest:
    engine: Engine
    identity: CanonicalEnvelope
    config: ServiceConfig
    settings: FileRuntimeSettings

    @property
    def storage(self):
        return PrivateStorage(self.settings.root)

    @property
    def keyring(self):
        return parse_keyring(self.config.file_encryption_key)

    @property
    def policy(self):
        return self.config.policy.file_policy

    @contextmanager
    def transaction(self):
        try:
            with protected_transaction(
                self.engine, self.identity, self.config.policy.session_idle_minutes
            ) as (connection, actor):
                if self.identity.purpose.startswith("EXPORT_"):
                    connection.execute(text("SELECT public.f01_b22_lock_patient()"))
                else:
                    connection.execute(text("SELECT public.f01_b21_lock_patient()"))
                yield connection, actor
                connection.execute(text("SELECT public.f01_b21_assert_live()"))
        except DBAPIError as denied:
            if denied.orig.sqlstate == "23505" and denied.orig.diag.constraint_name in {
                "b21_attachment_initiation_unique",
                "b22_export_key_conflict",
            }:
                raise ContractError(409, "IDEMPOTENCY_CONFLICT") from None
            if denied.orig.sqlstate in ("P0002", "42501"):
                raise ContractError(
                    404 if denied.orig.sqlstate == "P0002" else 403
                ) from None
            raise


def attachment_row(connection, actor, attachment_id: UUID):
    row = (
        connection.execute(
            select(attachments).where(
                attachments.c.organization_id == actor.organization_id,
                attachments.c.id == attachment_id,
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ContractError(404)
    return row


def require_uploader(ctx: FileRequest, actor, row) -> None:
    if row["uploader_id"] != actor.staff_id or not can_attach(
        actor, ctx.policy, row["attachment_class"], row["visit_id"]
    ):
        raise ContractError(403)
    if (
        row["reserved_bytes"] is None
        or row["reserved_bytes"] > ctx.policy.max_file_bytes
        or row["reserved_bytes"] > ctx.policy.max_total_storage_bytes_per_record
        or row["extension"] not in ctx.policy.allowed_extensions
        or row["declared_mime"] not in ctx.policy.allowed_mime_types
    ):
        raise ContractError(422)


def metadata_projection(row) -> dict:
    return {
        "attachment_id": str(row["id"]),
        "class": row["attachment_class"],
        "state": row["state"],
        "generation": row["generation"],
        "revision": row["revision"],
    }


def require_quota(ctx: FileRequest, connection, additional_bytes: int = 0):
    count, reserved = connection.execute(
        text("SELECT * FROM public.f01_b21_reservation_totals()")
    ).one()
    if (
        count + (1 if additional_bytes else 0) > ctx.policy.max_files_per_record
        or reserved + additional_bytes > ctx.policy.max_total_storage_bytes_per_record
    ):
        raise ContractError(409)
