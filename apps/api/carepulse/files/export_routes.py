"""Exact private export phases; never return source data to the BFF."""

from re import compile
from uuid import UUID

from fastapi import APIRouter, Request, Response

from carepulse.files.contracts import query_command
from carepulse.files.export_contracts import (
    ExportDownloadStatus,
    ExportGrant,
    ExportPreflight,
    ExportRedeem,
    ExportStatus,
    ExtractExport,
    PublishExport,
    ReserveExport,
)
from carepulse.files.export_downloads import (
    export_download_status,
    issue_export_grant,
    preflight_export_download,
    redeem_export_download,
)
from carepulse.files.exports import (
    export_status,
    extract_export,
    publish_export,
    reserve_export,
)
from carepulse.files.routes import _command, _context, _query, _response
from carepulse.identity.contracts import ContractError

router = APIRouter(prefix="/v1")
_UUID = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
EXPORT_ROUTE_PATTERNS = tuple(
    (method, compile(path), purpose)
    for method, path, purpose in (
        ("POST", f"/v1/patients/{_UUID}/exports/reserve", "EXPORT_RESERVE"),
        ("GET", f"/v1/patients/{_UUID}/exports/status", "EXPORT_STATUS"),
        ("POST", f"/v1/exports/{_UUID}/extract", "EXPORT_EXTRACT"),
        ("POST", f"/v1/exports/{_UUID}/publish", "EXPORT_PUBLISH"),
        ("POST", f"/v1/exports/{_UUID}/download-grants", "EXPORT_GRANT_ISSUE"),
        (
            "POST",
            f"/v1/exports/{_UUID}/download/preflight",
            "EXPORT_DOWNLOAD_PREFLIGHT",
        ),
        ("POST", f"/v1/exports/{_UUID}/download/redeem", "EXPORT_DOWNLOAD_REDEEM"),
        ("GET", f"/v1/exports/{_UUID}/download/status", "EXPORT_DOWNLOAD_STATUS"),
    )
)


@router.post("/patients/{patient_id}/exports/reserve")
def reserve(patient_id: UUID, request: Request):
    return _response(
        reserve_export(_context(request), patient_id, _command(request, ReserveExport)),
        201,
    )


@router.get("/patients/{patient_id}/exports/status")
def status(patient_id: UUID, request: Request):
    return _response(
        export_status(
            _context(request), patient_id, query_command(_query(request), ExportStatus)
        )
    )


@router.post("/exports/{export_id}/extract")
def extract(export_id: UUID, request: Request):
    return _response(
        extract_export(_context(request), export_id, _command(request, ExtractExport))
    )


@router.post("/exports/{export_id}/publish")
def publish(export_id: UUID, request: Request):
    return _response(
        publish_export(_context(request), export_id, _command(request, PublishExport))
    )


@router.post("/exports/{export_id}/download-grants")
def grant(export_id: UUID, request: Request):
    return _response(
        issue_export_grant(
            _context(request), export_id, _command(request, ExportGrant)
        ),
        201,
    )


@router.post("/exports/{export_id}/download/preflight")
def preflight(export_id: UUID, request: Request):
    command = _command(request, ExportPreflight)
    return _response(
        preflight_export_download(
            _context(request), export_id, command.artifact, command.bearer
        )
    )


@router.post("/exports/{export_id}/download/redeem")
def redeem(export_id: UUID, request: Request):
    if request.headers.get("range") is not None:
        raise ContractError(422)
    command = _command(request, ExportRedeem)
    verified = redeem_export_download(
        _context(request),
        export_id,
        command.artifact,
        command.bearer,
        command.attempt_id,
    )
    return Response(
        verified.content,
        media_type=verified.content_type,
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'attachment; filename="{verified.filename}"',
        },
    )


@router.get("/exports/{export_id}/download/status")
def download_status(export_id: UUID, request: Request):
    command = query_command(_query(request), ExportDownloadStatus)
    return _response(
        export_download_status(
            _context(request), export_id, command.artifact, command.attempt_id
        )
    )
