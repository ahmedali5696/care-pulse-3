"""Doctor device consent commands on the exact signed F-01 scope."""

import json
import re
from functools import partial
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr
from sqlalchemy.exc import DBAPIError
from starlette.concurrency import run_in_threadpool

from carepulse.identity.authorization import protected_transaction
from carepulse.identity.contracts import ContractError, success_response
from carepulse.notifications import devices
from carepulse.notifications.webpush import (
    InvalidSubscription,
    PushSubscription,
    validate_subscription,
)

router = APIRouter(prefix="/v1/push")
Revision = Annotated[int, Field(strict=True, ge=1, le=2147483647)]


class PushCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class PushKeys(PushCommand):
    p256dh: Annotated[StrictStr, Field(min_length=87, max_length=87)]
    auth: Annotated[StrictStr, Field(min_length=22, max_length=22)]


class Subscribe(PushCommand):
    endpoint: Annotated[StrictStr, Field(min_length=1, max_length=4096)]
    keys: PushKeys
    name_consent: StrictBool = False


class Unsubscribe(PushCommand):
    subscription_id: UUID
    expected_revision: Revision


class UpdateNameConsent(Unsubscribe):
    name_consent: StrictBool


def _unique_pairs(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate field")
    return fields


async def _command(request: Request, subscribe: bool):
    identity = request.scope["carepulse.identity"]
    if identity.role != "DOCTOR_OWNER":
        raise ContractError(403)
    if (
        request.query_params
        or request.headers.getlist("content-type") != ["application/json"]
        or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", identity.idempotency_key)
    ):
        raise ContractError(422)
    try:
        body = json.loads(await request.body(), object_pairs_hook=_unique_pairs)
        model = Unsubscribe
        if subscribe:
            model = UpdateNameConsent if "subscription_id" in body else Subscribe
        return model.model_validate(body)
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise ContractError(422) from None


def _execute(request: Request, operation):
    try:
        with protected_transaction(
            request.app.state.db_engine,
            request.scope["carepulse.identity"],
            request.app.state.service_config.policy.session_idle_minutes,
        ) as (connection, actor):
            if actor.role != "DOCTOR_OWNER":
                raise ContractError(403)
            result = operation(connection)
            return success_response(
                {
                    "subscription_id": result["subscription_id"],
                    "revoked": result["revoked"],
                },
                result["revision"],
            )
    except DBAPIError as error:
        status = {"P0002": 404, "23505": 409, "42501": 403, "22023": 422}.get(
            getattr(error.orig, "sqlstate", None), 503
        )
        raise ContractError(status) from None


def _subscribe(request: Request, command: Subscribe | UpdateNameConsent):
    material = None
    if isinstance(command, Subscribe):
        try:
            validate_subscription(
                command.endpoint, command.keys.p256dh, command.keys.auth
            )
        except InvalidSubscription:
            raise ContractError(422) from None
        material = PushSubscription(
            command.endpoint, command.keys.p256dh, command.keys.auth
        )
    return _execute(request, partial(devices.subscribe, subscription=material))


@router.post("/subscribe")
async def subscribe(request: Request):
    command = await _command(request, True)
    return await run_in_threadpool(_subscribe, request, command)


@router.post("/unsubscribe")
async def unsubscribe(request: Request):
    await _command(request, False)
    return await run_in_threadpool(_execute, request, devices.unsubscribe)
