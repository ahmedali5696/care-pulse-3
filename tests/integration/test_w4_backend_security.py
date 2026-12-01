"""T070: Wave 4 signed-route purpose, forgery and suspension negative matrix."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from hmac import new
from uuid import UUID, uuid4

from carepulse.identity.signing import canonical_payload, canonical_query
from runtime_identity_fixture import db_proof_headers
from sqlalchemy import text
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w3_admission import today
from test_w3_boundary_security import _snapshot

_DAY = today().isoformat()
_UUID = "[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"


def _w4_routes():
    """Independent Wave 4 route inventory: static and UUID-patterned entries."""
    target = str(uuid4())
    patient_id = f"/v1/patients/{target}"
    return (
        ("GET", "/v1/metrics/dictionary", "METRIC_DICTIONARY_READ", ""),
        ("GET", "/v1/dashboard", "DASHBOARD_READ", f"service_date={_DAY}"),
        ("GET", "/v1/reports/trends", "REPORT_TRENDS_READ", ""),
        ("GET", "/v1/reports/throughput", "REPORT_THROUGHPUT_READ", ""),
        ("GET", "/v1/events/stream", "EVENT_STREAM_READ", ""),
        ("GET", "/v1/events/snapshot", "EVENT_SNAPSHOT_READ", ""),
        ("GET", "/v1/notifications", "NOTIFICATION_LIST", ""),
        (
            "POST",
            f"/v1/notifications/{target}/read",
            "NOTIFICATION_MARK_READ",
            "",
        ),
        ("POST", "/v1/push/subscribe", "PUSH_SUBSCRIBE", ""),
        ("POST", "/v1/push/unsubscribe", "PUSH_UNSUBSCRIBE", ""),
        ("POST", "/v1/attachments/initiate", "ATTACHMENT_INITIATE", ""),
        ("POST", f"{patient_id}/exports/reserve", "EXPORT_RESERVE", ""),
        ("POST", f"/v1/exports/{target}/extract", "EXPORT_EXTRACT", ""),
        ("POST", f"/v1/exports/{target}/publish", "EXPORT_PUBLISH", ""),
        ("POST", f"/v1/exports/{target}/download-grants", "EXPORT_GRANT_ISSUE", ""),
        (
            "POST",
            f"/v1/exports/{target}/download/redeem",
            "EXPORT_DOWNLOAD_REDEEM",
            "",
        ),
        (
            "POST",
            f"/v1/attachments/{target}/upload",
            "ATTACHMENT_UPLOAD",
            "",
        ),
        ("GET", f"/v1/attachments/{target}", "ATTACHMENT_READ", ""),
    )


def _assert_error(response, status, code, message):
    actual, body = response
    assert actual == status, body
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "request_id"}
    assert body["error"]["code"] == code
    assert body["error"]["message"] == message
    assert UUID(body["error"]["request_id"])


def _request(
    clinic,
    actor,
    *,
    method,
    path,
    purpose,
    query="",
    body=None,
    key="",
    forged_signature=False,
    stale_timestamp=False,
):
    """Actual in-process signed API request with optional envelope tampering."""
    import asyncio

    from carepulse.main import app

    encoded = (
        json.dumps(body, separators=(",", ":")).encode() if body is not None else b""
    )
    signed = replace(
        actor,
        method=method,
        path=path,
        query=canonical_query(query),
        body_sha256=sha256(encoded).hexdigest(),
        purpose=purpose,
        timestamp=(
            str(int((datetime.now(UTC) - timedelta(hours=2)).timestamp() * 1000))
            if stale_timestamp
            else str(int(datetime.now(UTC).timestamp() * 1000))
        ),
        nonce=f"synthetic_{uuid4().hex}",
        idempotency_key=key,
    )
    fields = (
        "protocol_version",
        "key_id",
        "service",
        "organization_id",
        "staff_id",
        "session_id",
        "role",
        "security_revision",
        "timestamp",
        "nonce",
        "purpose",
        "idempotency_key",
    )
    headers = [
        (
            f"x-carepulse-{field.replace('_', '-')}".encode(),
            str(getattr(signed, field)).encode(),
        )
        for field in fields
    ] + [
        (b"content-type", b"application/json"),
        (b"x-carepulse-service-key", clinic.config.service_key.encode()),
        (
            b"x-carepulse-signature",
            (
                ("0" * 64).encode()
                if forged_signature
                else new(
                    clinic.config.service_key.encode(),
                    canonical_payload(signed),
                    sha256,
                )
                .hexdigest()
                .encode()
            ),
        ),
    ]
    headers.extend(db_proof_headers(signed))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "scheme": "http",
        "method": method,
        "path": path,
        "raw_path": path.encode(),
        "query_string": signed.query.encode(),
        "root_path": "",
        "headers": headers,
        "client": ("synthetic", 1),
        "server": ("api", 8000),
    }
    messages = []
    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": encoded, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message):
        messages.append(message)

    asyncio.run(app(scope, receive, send))
    start = next(m for m in messages if m["type"] == "http.response.start")
    raw = b"".join(
        m.get("body", b"") for m in messages if m["type"] == "http.response.body"
    )
    return start["status"], json.loads(raw.decode())


def test_w4_routes_reject_wrong_signed_purpose(booking_clinic):
    clinic = booking_clinic
    before = _snapshot(clinic)
    for method, path, correct, query in _w4_routes():
        wrong = (
            "ATTACHMENT_READ" if correct != "ATTACHMENT_READ" else "NOTIFICATION_LIST"
        )
        _assert_error(
            _request(
                clinic,
                clinic.owner,
                method=method,
                path=path,
                purpose=wrong,
                query=query,
                body=None if method == "GET" else {},
                key="" if method == "GET" else uuid4().hex,
            ),
            403,
            "FORBIDDEN",
            "Operation unavailable",
        )
    assert _snapshot(clinic) == before


def test_forged_signature_and_stale_envelope_denied_on_w4_routes(booking_clinic):
    clinic = booking_clinic
    before = _snapshot(clinic)
    for method, path, purpose, query in _w4_routes():
        _assert_error(
            _request(
                clinic,
                clinic.owner,
                method=method,
                path=path,
                purpose=purpose,
                query=query,
                body=None if method == "GET" else {},
                key="" if method == "GET" else uuid4().hex,
                forged_signature=True,
            ),
            401,
            "UNAUTHENTICATED",
            "Authentication required",
        )
        _assert_error(
            _request(
                clinic,
                clinic.owner,
                method=method,
                path=path,
                purpose=purpose,
                query=query,
                body=None if method == "GET" else {},
                key="" if method == "GET" else uuid4().hex,
                stale_timestamp=True,
            ),
            401,
            "UNAUTHENTICATED",
            "Authentication required",
        )
    assert _snapshot(clinic) == before


def test_suspended_tenant_denied_w4_reads_and_writes_with_zero_effects(
    booking_clinic,
):
    clinic = booking_clinic
    before = _snapshot(clinic)
    with clinic.migration.begin() as connection:
        connection.execute(
            text("UPDATE public.organizations SET state='SUSPENDED' WHERE id=:tenant"),
            {"tenant": clinic.tenant},
        )
    try:
        for method, path, purpose, query in _w4_routes():
            _assert_error(
                _request(
                    clinic,
                    clinic.owner,
                    method=method,
                    path=path,
                    purpose=purpose,
                    query=query,
                    body=None if method == "GET" else {},
                    key="" if method == "GET" else uuid4().hex,
                ),
                403,
                "FORBIDDEN",
                "Operation unavailable",
            )
        assert _snapshot(clinic) == before
    finally:
        with clinic.migration.begin() as connection:
            connection.execute(
                text("UPDATE public.organizations SET state='ACTIVE' WHERE id=:tenant"),
                {"tenant": clinic.tenant},
            )
    # Freshly reactivated tenant regains its live operation.
    assert (
        _request(
            clinic,
            clinic.owner,
            method="GET",
            path="/v1/metrics/dictionary",
            purpose="METRIC_DICTIONARY_READ",
        )[0]
        == 200
    )
