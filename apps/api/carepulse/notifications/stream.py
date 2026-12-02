"""Fresh recipient authority for bounded reads, recovery and mark-read."""

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from carepulse.identity.authorization import protected_transaction
from carepulse.identity.contracts import ContractError

_OPERATIONS = {
    "EVENT_STREAM_READ": "SELECT public.f01_b23_batch()",
    "EVENT_SNAPSHOT_READ": "SELECT public.f01_b23_snapshot()",
    "NOTIFICATION_LIST": "SELECT public.f01_b23_batch()",
    "NOTIFICATION_MARK_READ": "SELECT public.f01_b23_mark_read()",
}


def execute_notification_request(engine, identity, config):
    """The database consumes the exact signed scope, never caller-provided authority."""
    try:
        with protected_transaction(
            engine, identity, config.policy.session_idle_minutes
        ) as (connection, _actor):
            result = connection.scalar(text(_OPERATIONS[identity.purpose]))
            if not isinstance(result, dict):
                raise ContractError(403)
            if not connection.scalar(
                text("SELECT EXISTS (SELECT 1 FROM public.f01_context())")
            ):
                raise ContractError(403)
            return result
    except DBAPIError as denied:
        state = getattr(denied.orig, "sqlstate", None)
        if state == "P0002":
            raise ContractError(404) from None
        if state == "23505":
            raise ContractError(409, "IDEMPOTENCY_CONFLICT") from None
        if state == "42501":
            raise ContractError(403) from None
        raise
