"""Exact typed attachment phase inputs; query parsing never coerces invalid scalars."""

import re
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictStr, ValidationError

from carepulse.identity.contracts import ContractError

MAX_CHUNK = 1_048_576
MAX_COUNTER = 2_147_483_647
Positive = Annotated[int, Field(strict=True, ge=1, le=MAX_COUNTER)]
Counter = Annotated[int, Field(strict=True, ge=0, le=MAX_COUNTER)]
Digest = Annotated[StrictStr, Field(pattern=r"^[0-9a-f]{64}$")]


class FileCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")


class InitiateAttachment(FileCommand):
    patient_id: UUID
    visit_id: UUID | None = None
    attachment_class: Annotated[
        StrictStr, Field(alias="class", min_length=1, max_length=128)
    ]
    filename: Annotated[StrictStr, Field(min_length=1, max_length=255)]
    declared_mime: Annotated[StrictStr, Field(min_length=1, max_length=128)]
    size_bytes: Positive


class Generation(FileCommand):
    generation: Positive
    expected_revision: Counter


class ChunkIdentity(FileCommand):
    generation: Positive
    offset: Counter
    chunk_length: Annotated[int, Field(strict=True, ge=1, le=MAX_CHUNK)]
    chunk_digest: Digest
    total_length: Positive
    whole_digest: Digest


class ChunkStage(Generation):
    offset: Counter
    total_length: Positive
    whole_digest: Digest


class ChunkPublish(ChunkIdentity):
    attempt_id: UUID
    expected_revision: Counter


class FinalizePublish(Generation):
    attempt_id: UUID
    source_digest: Digest
    candidate_digest: Digest


class FinalizeStatus(FileCommand):
    generation: Positive
    request_digest: Digest


class GrantIssue(FileCommand):
    pass


class DownloadPreflight(FileCommand):
    bearer: Annotated[StrictStr, Field(pattern=r"^[A-Za-z0-9_-]{43}$")]


class DownloadRedeem(DownloadPreflight):
    attempt_id: UUID


class DownloadStatus(FileCommand):
    attempt_id: UUID


def query_command(query: dict[str, str], model: type[FileCommand]):
    parsed = dict(query)
    for name in (
        "generation",
        "expected_revision",
        "offset",
        "chunk_length",
        "total_length",
    ):
        if name in parsed:
            raw = parsed[name]
            if not re.fullmatch(r"0|[1-9][0-9]{0,9}", raw):
                raise ContractError(422)
            parsed[name] = int(raw)
    try:
        return model.model_validate(parsed)
    except ValidationError:
        raise ContractError(422) from None
