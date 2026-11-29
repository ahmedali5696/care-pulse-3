"""Explicit private attachment phases; all writes use the registered PRIMARY."""

import json
from re import compile
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import ValidationError

from carepulse.files.context import FileRequest
from carepulse.files.contracts import (
    ChunkIdentity,
    ChunkPublish,
    ChunkStage,
    DownloadPreflight,
    DownloadRedeem,
    DownloadStatus,
    FinalizePublish,
    FinalizeStatus,
    Generation,
    GrantIssue,
    InitiateAttachment,
    query_command,
)
from carepulse.files.downloads import (
    download_status,
    issue_grant,
    preflight_download,
    redeem_download,
)
from carepulse.files.lifecycle import (
    finalize_status,
    initiate_attachment,
    prepare_finalization,
    publish_finalization,
    read_attachment,
)
from carepulse.files.uploads import publish_chunk, stage_chunk, upload_status
from carepulse.identity.contracts import ContractError, success_response

router = APIRouter(prefix="/v1/attachments")
_ID = r"/v1/attachments/[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
ATTACHMENT_ROUTE_PATTERNS = tuple(
    (method, compile(_ID + suffix), purpose)
    for method, suffix, purpose in (
        ("POST", "/upload", "ATTACHMENT_UPLOAD"),
        ("POST", "/upload/publish", "ATTACHMENT_UPLOAD_PUBLISH"),
        ("GET", "/upload/status", "ATTACHMENT_UPLOAD_STATUS"),
        ("POST", "/finalize/prepare", "ATTACHMENT_FINALIZE_PREPARE"),
        ("POST", "/finalize/publish", "ATTACHMENT_FINALIZE_PUBLISH"),
        ("GET", "/finalize/status", "ATTACHMENT_FINALIZE_STATUS"),
        ("GET", "", "ATTACHMENT_READ"),
        ("POST", "/download-grants", "ATTACHMENT_GRANT_ISSUE"),
        ("POST", "/download/preflight", "ATTACHMENT_DOWNLOAD_PREFLIGHT"),
        ("POST", "/download/redeem", "ATTACHMENT_DOWNLOAD_REDEEM"),
        ("GET", "/download/status", "ATTACHMENT_DOWNLOAD_STATUS"),
    )
)


def _context(request: Request) -> FileRequest:
    config, settings = request.scope["carepulse.file_config"]
    return FileRequest(
        request.app.state.db_engine,
        request.scope["carepulse.identity"],
        config,
        settings,
    )


def _query(request: Request) -> dict[str, str]:
    parameters = request.query_params
    if len(parameters.multi_items()) != len(parameters):
        raise ContractError(422)
    fields = dict(parameters)
    fields.pop("policy_digest", None)
    return fields


def _empty_query(request: Request) -> None:
    if _query(request):
        raise ContractError(422)


def _unique_pairs(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate field")
    return fields


def _command(request: Request, model):
    _empty_query(request)
    if request.headers.getlist("content-type") != ["application/json"]:
        raise ContractError(422)
    try:
        fields = json.loads(
            request.scope["carepulse.file_body"], object_pairs_hook=_unique_pairs
        )
        return model.model_validate(fields)
    except (ValueError, UnicodeError, ValidationError, RecursionError):
        raise ContractError(422) from None


def _response(projection: dict, status: int = 200):
    return success_response(projection, projection["revision"], status_code=status)


@router.post("/initiate")
def initiate(request: Request):
    return _response(
        initiate_attachment(_context(request), _command(request, InitiateAttachment)),
        201,
    )


@router.post("/{attachment_id}/upload")
def upload(attachment_id: UUID, request: Request):
    if request.headers.getlist("content-type") != ["application/octet-stream"]:
        raise ContractError(422)
    command = query_command(_query(request), ChunkStage)
    return _response(
        stage_chunk(
            _context(request),
            attachment_id,
            command,
            request.scope["carepulse.file_body"],
        )
    )


@router.post("/{attachment_id}/upload/publish")
def upload_publish(attachment_id: UUID, request: Request):
    return _response(
        publish_chunk(_context(request), attachment_id, _command(request, ChunkPublish))
    )


@router.get("/{attachment_id}/upload/status")
def read_upload_status(attachment_id: UUID, request: Request):
    query = _query(request)
    if set(query) == {"generation"}:
        generation = query_command(
            query | {"expected_revision": "0"}, Generation
        ).generation
        command = None
    else:
        command = query_command(query, ChunkIdentity)
        generation = command.generation
    return _response(
        upload_status(_context(request), attachment_id, generation, command)
    )


@router.post("/{attachment_id}/finalize/prepare")
def finalize_prepare(attachment_id: UUID, request: Request):
    return _response(
        prepare_finalization(
            _context(request), attachment_id, _command(request, Generation)
        )
    )


@router.post("/{attachment_id}/finalize/publish")
def finalize_publish(attachment_id: UUID, request: Request):
    return _response(
        publish_finalization(
            _context(request), attachment_id, _command(request, FinalizePublish)
        )
    )


@router.get("/{attachment_id}/finalize/status")
def read_finalize_status(attachment_id: UUID, request: Request):
    return _response(
        finalize_status(
            _context(request),
            attachment_id,
            query_command(_query(request), FinalizeStatus),
        )
    )


@router.get("/{attachment_id}")
def metadata(attachment_id: UUID, request: Request):
    _empty_query(request)
    return _response(read_attachment(_context(request)))


@router.post("/{attachment_id}/download-grants")
def download_grant(attachment_id: UUID, request: Request):
    _command(request, GrantIssue)
    return _response(issue_grant(_context(request), attachment_id), 201)


@router.post("/{attachment_id}/download/preflight")
def download_preflight(attachment_id: UUID, request: Request):
    command = _command(request, DownloadPreflight)
    return _response(
        preflight_download(_context(request), attachment_id, command.bearer)
    )


@router.post("/{attachment_id}/download/redeem")
def download_redeem(attachment_id: UUID, request: Request):
    if request.headers.get("range") is not None:
        raise ContractError(422)
    command = _command(request, DownloadRedeem)
    verified = redeem_download(
        _context(request), attachment_id, command.bearer, command.attempt_id
    )
    return Response(
        verified.content,
        media_type=verified.content_type,
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "attachment; filename=download; filename*=UTF-8''"
            + quote(verified.filename, safe=""),
        },
    )


@router.get("/{attachment_id}/download/status")
def read_download_status(attachment_id: UUID, request: Request):
    command = query_command(_query(request), DownloadStatus)
    return _response(
        download_status(_context(request), attachment_id, command.attempt_id)
    )
