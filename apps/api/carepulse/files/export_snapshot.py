"""Extract one authorized full-record snapshot for private rendering."""

import hashlib
import json

from sqlalchemy import Connection, text

from carepulse.identity.contracts import ContractError

SCHEMA_VERSION = "1"


def extract_snapshot(connection: Connection) -> tuple[dict, str]:
    snapshot = connection.scalar(text("SELECT public.f01_b22_snapshot()"))
    if snapshot is None:
        raise ContractError(403)
    if (
        snapshot.get("schema_version") != SCHEMA_VERSION
        or snapshot.get("patient") is None
    ):
        raise ContractError(503)
    canonical = json.dumps(
        snapshot,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return snapshot, hashlib.sha256(canonical).hexdigest()
