"""T070: Wave 4 signed-route purpose, forgery and suspension negative matrix."""

import json
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from hmac import new
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from carepulse.config import file_policy_digest, load_config, sse_policy_digest
from carepulse.identity.signing import canonical_payload, canonical_query
from carepulse.main import app
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from runtime_identity_fixture import db_proof_headers
from sqlalchemy import text
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w3_admission import today
from test_w4_exports import _effects

_DAY = today().isoformat()
_DEFAULT_DIGEST = object()


@pytest.fixture
def b27_security_clinic(booking_clinic, monkeypatch, tmp_path):
    """Load a valid synthetic policy through the actual API configuration path."""
    clinic = booking_clinic
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    settings = {
        "CP_POLICY_FILE": str(
            Path(__file__).resolve().parents[1] / "fixtures/b21-file-policy.json"
        ),
        "CP_DB_HOST": "db",
        "CP_DB_PORT": "5432",
        "CP_DB_NAME": "carepulse",
        "CP_DB_USER": "carepulse_api",
        "CP_DB_PASSWORD_FILE": "/run/secrets/api_db_password",
        "CP_GATE_DB_PASSWORD_FILE": "/run/secrets/gate_db_password",
        "CP_SIGNING_KEY_ID": "v1",
        "CP_DELIVERY_KEY_ID": "synthetic-b27",
        "CP_MAIL_ENABLED": "false",
        "CP_SCAN_ENABLED": "true",
        "CP_SCAN_HOST": "scan",
        "CP_SCAN_PORT": "3310",
        "CP_FILE_ROOT": str(root),
        "CP_FILE_LEASE_SECONDS": "120",
        "CP_FILE_SCAN_TIMEOUT_SECONDS": "10",
        "CP_FILE_DISPOSAL_ENABLED": "true",
        "CP_REPORT_TRENDS_MAX_DAYS": "31",
        "CP_REPORT_THROUGHPUT_MAX_SECONDS": "86400",
    }
    public_key = (
        Ed25519PrivateKey.generate()
        .public_key()
        .public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    for name, value in {
        "CP_SERVICE_KEY_FILE": uuid4().hex.encode(),
        "CP_FILE_ENCRYPTION_KEY_FILE": (
            "synthetic-v1=" + uuid4().hex + uuid4().hex
        ).encode(),
        "CP_DELIVERY_PUBLIC_KEY_FILE": public_key,
    }.items():
        path = tmp_path / name
        path.write_bytes(value)
        path.chmod(0o600)
        settings[name] = str(path)
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    clinic.config = load_config("api")
    monkeypatch.setattr(app.state, "service_config", clinic.config)
    return clinic


def _snapshot(clinic):
    state = _effects(clinic)
    with clinic.migration.connect() as connection:
        for table in (
            "outbox_deliveries",
            "recipient_notifications",
            "tenant_stream_state",
            "doctor_device_subscriptions",
            "push_attempts",
        ):
            state[table] = list(
                connection.scalars(
                    text(
                        f"SELECT to_jsonb(r) FROM public.{table} r WHERE organization_id=:tenant ORDER BY to_jsonb(r)::text"
                    ),
                    {"tenant": clinic.tenant},
                )
            )
    return state


def _w4_routes():
    """Independent Wave 4 route inventory: static and UUID-patterned entries."""
    target = str(uuid4())
    patient_id = f"/v1/patients/{target}"
    return (
        ("GET", "/v1/metrics/dictionary", "METRIC_DICTIONARY_READ", ""),
        ("GET", "/v1/dashboard", "DASHBOARD_READ", f"service_date={_DAY}"),
        (
            "GET",
            "/v1/reports/trends",
            "REPORT_TRENDS_READ",
            "start_date=2026-10-23&end_date=2026-10-24&metric=PATIENT_FLOW&bucket=day",
        ),
        (
            "GET",
            "/v1/reports/throughput",
            "REPORT_THROUGHPUT_READ",
            "start_at=2026-10-23T12:00:00Z&end_at=2026-10-23T13:00:00Z&bucket=day",
        ),
        ("GET", "/v1/events/stream", "EVENT_STREAM_READ", "limit=1"),
        ("GET", "/v1/events/snapshot", "EVENT_SNAPSHOT_READ", ""),
        ("GET", "/v1/notifications", "NOTIFICATION_LIST", "limit=1"),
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
    content_type="application/json",
    policy_digest=_DEFAULT_DIGEST,
    body_reads=None,
):
    """Actual in-process signed API request with optional envelope tampering."""
    import asyncio

    if policy_digest is _DEFAULT_DIGEST:
        if path.startswith(("/v1/attachments/", "/v1/exports/")) or (
            path.startswith("/v1/patients/") and "/exports/" in path
        ):
            policy_digest = file_policy_digest(clinic.config.policy)
        elif path in {"/v1/events/stream", "/v1/events/snapshot"}:
            policy_digest = sse_policy_digest(clinic.config.policy)
        else:
            policy_digest = None
    if policy_digest is not None:
        query = "&".join(
            part for part in (query, f"policy_digest={policy_digest}") if part
        )
    encoded = (
        body
        if isinstance(body, bytes)
        else (
            json.dumps(body, separators=(",", ":")).encode()
            if body is not None
            else b""
        )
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
        (b"content-type", content_type.encode()),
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
        if body_reads is not None:
            body_reads.append(True)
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


@pytest.mark.parametrize("policy", ["missing", "invalid", "mismatch"])
def test_file_and_sse_policy_fail_closed(
    b27_security_clinic, monkeypatch, tmp_path, policy
):
    clinic = b27_security_clinic
    before = _snapshot(clinic)
    if policy == "missing":
        monkeypatch.delenv("CP_POLICY_FILE")
    elif policy == "invalid":
        invalid = tmp_path / "invalid-policy.json"
        invalid.write_text("{}", encoding="utf-8")
        monkeypatch.setenv("CP_POLICY_FILE", str(invalid))
    override = "0" * 64 if policy == "mismatch" else _DEFAULT_DIGEST
    reads = []
    _assert_error(
        _request(
            clinic,
            clinic.owner,
            method="POST",
            path=f"/v1/attachments/{uuid4()}/upload",
            purpose="ATTACHMENT_UPLOAD",
            body=b"synthetic-unconsumed-upload",
            content_type="application/octet-stream",
            key=uuid4().hex,
            policy_digest=override,
            body_reads=reads,
        ),
        503,
        "UNAVAILABLE",
        "Service unavailable",
    )
    assert reads == []
    _assert_error(
        _request(
            clinic,
            clinic.owner,
            method="GET",
            path="/v1/events/stream",
            purpose="EVENT_STREAM_READ",
            query="limit=1",
            policy_digest=override,
        ),
        503,
        "UNAVAILABLE",
        "Service unavailable",
    )
    assert _snapshot(clinic) == before
    assert not list(Path(os.environ["CP_FILE_ROOT"]).iterdir())


def test_w4_routes_reject_wrong_signed_purpose(b27_security_clinic):
    clinic = b27_security_clinic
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


def test_forged_signature_and_stale_envelope_denied_on_w4_routes(b27_security_clinic):
    clinic = b27_security_clinic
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
    b27_security_clinic,
):
    clinic = b27_security_clinic
    before = _snapshot(clinic)
    with clinic.migration.begin() as connection:
        connection.execute(
            text("UPDATE public.organizations SET state='SUSPENDED' WHERE id=:tenant"),
            {"tenant": clinic.tenant},
        )
    try:
        for method, path, purpose, query in _w4_routes():
            # The DTO parser runs before live authority for file/push phases.
            # Their valid-target revocation orders are covered by the owner races.
            if method != "GET" and purpose != "NOTIFICATION_MARK_READ":
                continue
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
