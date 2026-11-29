"""Strict signed inputs for the full-record export phases."""

from typing import Literal
from uuid import UUID

from pydantic import StrictStr, field_validator

from carepulse.files.contracts import (
    Digest,
    DownloadPreflight,
    DownloadRedeem,
    DownloadStatus,
    FileCommand,
    Generation,
    Positive,
)

Artifact = Literal["record", "manifest"]


def _nonblank(value: str) -> str:
    if (
        not value
        or value != value.strip()
        or any(
            ord(character) < 32 or 0xD800 <= ord(character) <= 0xDFFF
            for character in value
        )
    ):
        raise ValueError("Invalid export evidence")
    return value


class Verification(FileCommand):
    method: StrictStr
    outcome: Literal["VERIFIED"]

    @field_validator("method")
    @classmethod
    def nonblank(cls, value: str) -> str:
        return _nonblank(value)


class RecipientEvidence(FileCommand):
    recipient: StrictStr
    verification: Verification

    @field_validator("recipient")
    @classmethod
    def nonblank(cls, value: str) -> str:
        return _nonblank(value)


class ReserveExport(RecipientEvidence):
    format: Literal["pdf", "csv"]
    purpose: StrictStr

    @field_validator("purpose")
    @classmethod
    def nonblank_purpose(cls, value: str) -> str:
        return _nonblank(value)


class ExtractExport(Generation):
    patient_id: UUID
    request_digest: Digest


class PublishExport(ExtractExport):
    attempt_id: UUID
    snapshot_digest: Digest
    record_object_id: UUID
    manifest_object_id: UUID
    record_digest: Digest
    manifest_digest: Digest


class ExportStatus(FileCommand):
    request_digest: Digest
    generation: Positive | None = None


class ExportGrant(RecipientEvidence):
    artifact: Artifact


class ExportPreflight(DownloadPreflight):
    artifact: Artifact


class ExportRedeem(DownloadRedeem):
    artifact: Artifact


class ExportDownloadStatus(DownloadStatus):
    artifact: Artifact
