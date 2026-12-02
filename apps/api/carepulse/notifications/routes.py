"""Exact signed notification and stream batch routes."""

import json
import re
from uuid import UUID

from fastapi import APIRouter, Request
from starlette.responses import JSONResponse

from carepulse.identity.contracts import ContractError, success_response
from carepulse.notifications.stream import execute_notification_request

router = APIRouter(prefix="/v1")
NOTIFICATION_ROUTE_PATTERNS = (
    (
        "POST",
        re.compile(
            r"/v1/notifications/[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}/read"
        ),
        "NOTIFICATION_MARK_READ",
    ),
)
_CURSOR = re.compile(r"[A-Za-z0-9_-]+\.[0-9a-f]{64}\Z")


def _query(request: Request, required: set[str], optional: set[str]):
    fields = request.query_params
    if (
        len(fields.multi_items()) != len(fields)
        or not required <= set(fields)
        or set(fields) - required - optional
        or request.headers.getlist("last-event-id")
    ):
        raise ContractError(422)
    if "cursor" in fields and (
        len(fields["cursor"]) > 2048 or not _CURSOR.fullmatch(fields["cursor"])
    ):
        raise ContractError(422)
    if "limit" in fields:
        limit = fields["limit"]
        maximum = request.scope["carepulse.notification_config"].policy.sse_batch_limit
        if not re.fullmatch(r"[1-9][0-9]{0,9}", limit) or int(limit) > maximum:
            raise ContractError(422)


def _execute(request: Request):
    return execute_notification_request(
        request.app.state.db_engine,
        request.scope["carepulse.identity"],
        request.scope["carepulse.notification_config"],
    )


@router.get("/events/stream")
def stream(request: Request):
    _query(request, {"limit", "policy_digest"}, {"cursor"})
    return JSONResponse(_execute(request), headers={"Cache-Control": "no-store"})


@router.get("/events/snapshot")
def snapshot(request: Request):
    _query(request, {"policy_digest"}, set())
    return success_response(_execute(request), 0)


@router.get("/notifications")
def notifications(request: Request):
    _query(request, {"limit"}, {"cursor"})
    return success_response(_execute(request), 0)


@router.post("/notifications/{notification_id}/read")
async def mark_read(notification_id: UUID, request: Request):
    _query(request, set(), set())
    if request.headers.getlist("content-type") != ["application/json"]:
        raise ContractError(422)
    try:
        body = json.loads(await request.body())
    except (ValueError, UnicodeError, RecursionError):
        raise ContractError(422) from None
    if body != {}:
        raise ContractError(422)
    return success_response(_execute(request), 1)
