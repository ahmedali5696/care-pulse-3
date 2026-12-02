"""Read the aggregate projection bound to the activated F-01 request."""

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError

from carepulse.identity.contracts import ContractError


def read_report(connection: Connection) -> dict:
    try:
        projection = connection.scalar(text("SELECT public.f01_b26_report()"))
    except DBAPIError as denied:
        if getattr(denied.orig, "sqlstate", None) == "42501":
            raise ContractError(403) from None
        raise
    if not isinstance(projection, dict):
        raise ContractError(403)
    return projection
