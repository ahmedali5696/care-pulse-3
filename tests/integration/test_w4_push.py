"""T061 signed Doctor device consent on actual Better Auth sessions."""

import base64
import io
import json
import socket
import ssl
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
import test_w4_files_bff
from carepulse.config import _load_policy
from carepulse.notifications import webpush
from carepulse.notifications.devices import PostgresPushAttemptStore
from carepulse.notifications.outbox import NotificationPolicy
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_patients import browser_request
from test_patients import invited_patients as invited_patients  # noqa: PLC0414
from test_sessions import _database, _login, _mutation_headers, _request, _seed_owner
from test_w4_events_bff import _assert_unlocked
from test_w4_events_bff import published_events as published_events  # noqa: PLC0414
from test_w4_files_bff import _invite_manager, _private

SUBSCRIBE = "/api/push/subscribe"
UNSUBSCRIBE = "/api/push/unsubscribe"


def _b64(raw):
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _material(**fields):
    private_key = ec.generate_private_key(ec.SECP256R1())
    key = private_key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return {
        "endpoint": f"https://push.b24.example.invalid/{uuid4()}",
        "keys": {"p256dh": _b64(key), "auth": _b64(uuid4().bytes)},
        **fields,
    }, private_key


def _command(cookie, path, body, key=None):
    return browser_request(
        cookie, path, method="POST", body=body, key=key or str(uuid4())
    )


def _ok(result, *, revoked=False):
    status, reply = result
    assert status in (200, 201)
    assert set(reply) == {"data", "revision"}
    assert set(reply["data"]) == {"subscription_id", "revoked"}
    assert reply["data"]["revoked"] is revoked
    return {
        "subscription_id": reply["data"]["subscription_id"],
        "expected_revision": reply["revision"],
    }


def _denial(result, status):
    actual, reply = result
    assert actual == status
    assert set(reply) == {"error"}
    assert set(reply["error"]) == {"code", "message", "request_id"}


def _state(tenant):
    with _database() as connection:
        devices = connection.execute(
            """SELECT id, doctor_id, session_id, security_revision, revision,
                      name_consent, name_consent_revision, name_withdrawn_at,
                      revoked_at, revoked_reason
                 FROM public.doctor_device_subscriptions WHERE organization_id=%s ORDER BY id""",
            (tenant,),
        ).fetchall()
        counts = {
            table: connection.execute(
                f"SELECT count(*) FROM public.{table} WHERE organization_id=%s",
                (tenant,),
            ).fetchone()[0]
            for table in (
                "push_attempts",
                "recipient_notifications",
                "outbox_events",
                "idempotency_receipts",
                "sensitive_audit",
            )
        }
    return devices, counts


def test_two_actual_doctor_sessions_independent_consent_and_receipts(invited_patients):
    with _database() as connection:
        connection.execute(
            "DELETE FROM public.auth_login_attempts WHERE dimension='source'"
        )
        owner = _seed_owner(connection)
    first_cookie, second_cookie = _login(owner), _login(owner)
    cookies_distinct = first_cookie != second_cookie
    assert cookies_distinct, "distinct session cookies"
    first_body, _ = _material()
    second_body, _ = _material(name_consent=True)
    first_key = str(uuid4())
    first_result = _command(first_cookie, SUBSCRIBE, first_body, first_key)
    first = _ok(first_result)
    second = _ok(_command(second_cookie, SUBSCRIBE, second_body))
    assert first["subscription_id"] != second["subscription_id"]
    devices, counts = _state(owner.clinic)
    assert len(devices) == 2
    assert len({row[2] for row in devices}) == 2
    assert {row[1] for row in devices} == {owner.staff}
    by_id = {str(row[0]): row for row in devices}
    assert by_id[first["subscription_id"]][5] is False
    assert by_id[second["subscription_id"]][5] is True
    before = devices, counts
    foreign_tenant = UUID(
        browser_request(invited_patients.other, "/api/session")[1]["data"][
            "organization_id"
        ]
    )
    foreign_before = _state(foreign_tenant)
    assert _command(first_cookie, SUBSCRIBE, first_body, first_key) == first_result
    _denial(
        _command(
            first_cookie, SUBSCRIBE, {**first_body, "name_consent": True}, first_key
        ),
        409,
    )
    for cookie in (second_cookie, invited_patients.other):
        _denial(_command(cookie, SUBSCRIBE, {**first, "name_consent": True}), 404)
        _denial(_command(cookie, UNSUBSCRIBE, first), 404)
    _denial(_command(second_cookie, SUBSCRIBE, first_body), 409)
    _denial(_command(invited_patients.other, SUBSCRIBE, first_body), 404)
    _denial(
        _command(first_cookie, UNSUBSCRIBE, {**first, "subscription_id": str(uuid4())}),
        404,
    )
    assert _state(owner.clinic) == before
    assert _state(foreign_tenant) == foreign_before

    withdraw_key = str(uuid4())
    withdraw_result = _command(
        second_cookie, SUBSCRIBE, {**second, "name_consent": False}, withdraw_key
    )
    withdrawn = _ok(withdraw_result)
    assert withdrawn["expected_revision"] > second["expected_revision"]
    after_name = _state(owner.clinic)
    by_id = {str(row[0]): row for row in after_name[0]}
    assert by_id[first["subscription_id"]][5] is False
    assert by_id[second["subscription_id"]][5] is False
    assert by_id[second["subscription_id"]][7] is not None
    assert by_id[second["subscription_id"]][8] is None
    assert (
        _command(
            second_cookie, SUBSCRIBE, {**second, "name_consent": False}, withdraw_key
        )
        == withdraw_result
    )
    _denial(_command(second_cookie, SUBSCRIBE, {**second, "name_consent": True}), 409)
    assert _state(owner.clinic) == after_name

    revoke_key = str(uuid4())
    revoke_result = _command(first_cookie, UNSUBSCRIBE, first, revoke_key)
    revoked = _ok(revoke_result, revoked=True)
    assert revoked["expected_revision"] > first["expected_revision"]
    after_revoke = _state(owner.clinic)
    _denial(_command(first_cookie, SUBSCRIBE, first_body, first_key), 404)
    assert _command(first_cookie, UNSUBSCRIBE, first, revoke_key) == revoke_result
    _denial(_command(first_cookie, SUBSCRIBE, {**revoked, "name_consent": True}), 404)
    assert _state(owner.clinic) == after_revoke
    replacement = _ok(_command(first_cookie, SUBSCRIBE, first_body))
    assert replacement["subscription_id"] != first["subscription_id"]
    final, final_counts = _state(owner.clinic)
    assert len(final) == 3 and sum(row[8] is None for row in final) == 2
    for table in ("push_attempts", "recipient_notifications", "outbox_events"):
        assert final_counts[table] == counts[table] == 0
    assert (
        browser_request(first_cookie, "/api/auth/logout", method="POST", body={})[0]
        == 200
    )
    _denial(_command(first_cookie, SUBSCRIBE, first_body, first_key), 401)
    new_cookie = _login(owner)
    _denial(_command(new_cookie, UNSUBSCRIBE, replacement), 404)
    _denial(_command(new_cookie, SUBSCRIBE, first_body, first_key), 409)
    fresh = _ok(_command(new_cookie, SUBSCRIBE, first_body))
    assert fresh["subscription_id"] not in {
        first["subscription_id"],
        replacement["subscription_id"],
    }
    final, _ = _state(owner.clinic)
    by_id = {str(row[0]): row for row in final}
    assert by_id[replacement["subscription_id"]][9] == "AUTHORITY_LOST"
    assert by_id[second["subscription_id"]][8] is None


def test_push_role_origin_dto_and_exact_signed_purpose_denials(
    invited_patients, role_engine, monkeypatch
):
    sessions = invited_patients
    manager = _invite_manager(sessions)
    body, _ = _material()
    before = _state(sessions.clinic)
    for cookie in (sessions.receptionist, manager):
        _denial(_command(cookie, SUBSCRIBE, body), 403)
        _denial(
            _command(
                cookie,
                UNSUBSCRIBE,
                {"subscription_id": str(uuid4()), "expected_revision": 1},
            ),
            403,
        )
    _denial(_command(None, SUBSCRIBE, body), 401)
    for headers in (
        {"Origin": "https://foreign.example.invalid"},
        {"X-Requested-With": "invalid"},
    ):
        actual, _, raw = _request(
            SUBSCRIBE,
            method="POST",
            payload=body,
            cookie=sessions.owner,
            headers={**_mutation_headers(), "Idempotency-Key": str(uuid4()), **headers},
        )
        _denial((actual, json.loads(raw)), 403)
    for malformed in (
        {**body, "doctor_id": str(uuid4())},
        {**body, "name_consent": "true"},
        {**body, "endpoint": "https://127.0.0.1/private"},
        {**body, "keys": {**body["keys"], "auth": "invalid"}},
    ):
        _denial(_command(sessions.owner, SUBSCRIBE, malformed), 422)
    status, _, raw = _private(
        sessions,
        "/v1/push/subscribe",
        "PUSH_UNSUBSCRIBE",
        body=json.dumps(body).encode(),
        key=str(uuid4()),
        policy_selector=False,
    )
    _denial((status, json.loads(raw)), 403)
    receptionist = browser_request(sessions.receptionist, "/api/session")[1]["data"][
        "id"
    ]
    with _database() as connection:
        live = connection.execute(
            """SELECT s.id,u.id,s.role,s.security_revision
               FROM public.staff_accounts s JOIN public."session" u ON u."userId"=s.auth_user_id
               WHERE s.organization_id=%s AND s.id=%s AND u."expiresAt">clock_timestamp()
               ORDER BY u."createdAt" DESC LIMIT 1""",
            (sessions.clinic, receptionist),
        ).fetchone()
    assert live[2] == "RECEPTIONIST"
    # Reuse the private signing helper with the actual non-Doctor login identity.
    with monkeypatch.context() as direct:
        direct.setattr(test_w4_files_bff, "_live_owner", lambda _: live)
        status, _, raw = _private(
            sessions,
            "/v1/push/subscribe",
            "PUSH_SUBSCRIBE",
            body=json.dumps(body).encode(),
            key=str(uuid4()),
            policy_selector=False,
        )
        _denial((status, json.loads(raw)), 403)
    operator = role_engine("carepulse_operator")
    try:
        with operator.connect() as connection:
            assert connection.execute(
                text("SELECT current_user, session_user")
            ).one() == ("carepulse_operator", "carepulse_operator")
        with operator.connect() as connection, pytest.raises(DBAPIError) as denied:
            connection.execute(text("SELECT public.f01_b24_unsubscribe()"))
        assert denied.value.orig.sqlstate == "42501"
    finally:
        operator.dispose()
    assert _state(sessions.clinic) == before


PUBLIC_PEER = "8.8.8.8"
PUSH_HOST = "push.b24.example.invalid"


class _Wire:
    """Controlled DNS and socket boundary only; encryption and DB are real."""

    def __init__(self, addresses, *, status=201, peer=PUBLIC_PEER, invalid_cert=False):
        self.answers = iter(addresses)
        self.peer = peer
        self.status = status
        self.invalid_cert = invalid_cert
        self.queries = []
        self.connections = []
        self.writes = []
        self.tls_names = []
        self.created = 0

    def resolve(self, host, port, **kwargs):
        self.queries.append((host, port))
        assert host == PUSH_HOST and port == 443
        assert kwargs == {"type": socket.SOCK_STREAM, "proto": socket.IPPROTO_TCP}
        address = next(self.answers)
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                (address, port),
            )
        ]

    def allocate(self, *args):
        assert args == (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP)
        self.created += 1
        return self

    def settimeout(self, timeout):
        assert timeout > 0

    def connect(self, address):
        self.connections.append(address)
        assert address == (PUBLIC_PEER, 443)

    def getpeername(self):
        return self.peer, 443

    def sendall(self, data):
        self.writes.append(data)

    def makefile(self, mode):
        assert mode == "rb"
        response = (
            b""
            if self.status is None
            else (
                f"HTTP/1.1 {self.status} Synthetic\r\n"
                "Location: https://127.0.0.1/forbidden\r\n"
                "Content-Length: 0\r\n\r\n"
            ).encode("ascii")
        )
        return io.BytesIO(response)

    def close(self):
        pass

    def socket_module(self):
        return SimpleNamespace(
            AF_INET=socket.AF_INET,
            AF_INET6=socket.AF_INET6,
            SOCK_STREAM=socket.SOCK_STREAM,
            IPPROTO_TCP=socket.IPPROTO_TCP,
            getaddrinfo=self.resolve,
            socket=self.allocate,
        )


def _attempt(target):
    with _database() as connection:
        return connection.execute(
            """SELECT generation,outcome,payload_ceiling,lease_expires_at
                 FROM public.push_attempts WHERE organization_id=%s AND event_id=%s
                 AND device_subscription_id=%s""",
            (target.organization_id, target.event_id, target.device_subscription_id),
        ).fetchone()


def _registered_target(sessions, event, **fields):
    body, private = _material(**fields)
    key = str(uuid4())
    command = _ok(_command(sessions.owner, SUBSCRIBE, body, key))
    target = webpush.PushTarget(
        sessions.clinic, UUID(event), UUID(command["subscription_id"])
    )
    return target, body, private, key


def _assert_plaintext(wire, private_key, body, expected):
    import http_ece
    from py_vapid import Vapid

    headers, encrypted = b"".join(wire.writes).split(b"\r\n\r\n", 1)
    request_line, *header_lines = headers.split(b"\r\n")
    wire_headers = dict(line.split(b": ", 1) for line in header_lines)
    assert (
        request_line
        == b"POST /" + body["endpoint"].rsplit("/", 1)[1].encode() + b" HTTP/1.1"
    )
    assert wire_headers[b"Host"] == PUSH_HOST.encode()
    assert wire_headers[b"Content-Encoding"] == b"aes128gcm"
    assert Vapid.verify(wire_headers[b"Authorization"].decode("ascii"))
    auth = base64.urlsafe_b64decode(body["keys"]["auth"] + "==")
    decoded = http_ece.decrypt(
        encrypted, private_key=private_key, auth_secret=auth, version="aes128gcm"
    )
    assert json.loads(decoded) == expected and decoded not in encrypted


def _retry_due(target):
    with _database() as connection:
        connection.execute(
            """SELECT pg_sleep(GREATEST(0, extract(epoch FROM next_eligible_at-clock_timestamp())))
               FROM public.push_attempts WHERE organization_id=%s AND event_id=%s
                   AND device_subscription_id=%s AND outcome='RETRY'""",
            (target.organization_id, target.event_id, target.device_subscription_id),
        ).fetchone()


def test_actual_persisted_handler_pins_peer_consent_retry_expiry_and_unknown(
    published_events, role_engine, monkeypatch, caplog
):
    sessions, _, events = published_events
    engine = role_engine("carepulse_worker")
    store = PostgresPushAttemptStore(engine)
    policy = webpush.PushDeliveryPolicy(
        NotificationPolicy(30, 2, 1), _load_policy().session_idle_minutes
    )
    pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    provider = webpush.PinnedWebPushProvider(
        pem, "mailto:synthetic@example.invalid", webpush.PushTransportPolicy(1, 0, 60)
    )

    def send(target, wire):
        def wrap_tls(context, raw, *, server_hostname):
            assert (
                raw is wire
                and context.verify_mode == ssl.CERT_REQUIRED
                and context.check_hostname
            )
            _assert_unlocked(target.organization_id)
            wire.tls_names.append(server_hostname)
            if wire.invalid_cert:
                raise ssl.SSLCertVerificationError("synthetic certificate mismatch")
            return raw

        with monkeypatch.context() as transport:
            transport.setattr(webpush, "socket", wire.socket_module())
            transport.setattr(ssl.SSLContext, "wrap_socket", wrap_tls)
            for variable in ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY"):
                transport.setenv(variable, "http://127.0.0.1:3128")
            return webpush.send_push(store, target, policy, provider)

    try:
        with engine.connect() as connection:
            assert connection.execute(
                text("SELECT current_user,session_user")
            ).one() == ("carepulse_worker", "carepulse_worker")
        for name_consent in (False, True):
            target, body, private, _ = _registered_target(
                sessions, events[0], name_consent=name_consent
            )
            wire = _Wire([PUBLIC_PEER, PUBLIC_PEER])
            assert send(target, wire) == "SENT"
            assert wire.connections == [(PUBLIC_PEER, 443)] and wire.tls_names == [
                PUSH_HOST
            ]
            assert wire.queries == [(PUSH_HOST, 443)] * 2
            expected = {"type": "DOCTOR_ATTENDANCE"}
            if name_consent:
                expected["patient_name"] = "Synthetic Family Patient"
            _assert_plaintext(wire, private, body, expected)
            assert _attempt(target) == (
                1,
                "SENT",
                "NAME_ONLY" if name_consent else "GENERIC",
                None,
            )
            empty = _Wire([])
            assert send(target, empty) == "NO_WORK"
            non_attendance = webpush.PushTarget(
                target.organization_id, UUID(events[1]), target.device_subscription_id
            )
            assert (
                send(non_attendance, empty) == "NO_WORK"
                and _attempt(non_attendance) is None
            )
            assert not empty.queries and not empty.connections and not empty.writes
            assert body["endpoint"] not in caplog.text and all(
                key not in caplog.text for key in body["keys"].values()
            )

        for wire in (
            _Wire([PUBLIC_PEER, "127.0.0.1"]),
            _Wire([PUBLIC_PEER, PUBLIC_PEER], peer="10.0.0.1"),
            _Wire([PUBLIC_PEER, PUBLIC_PEER], invalid_cert=True),
        ):
            target, _, _, _ = _registered_target(sessions, events[0])
            assert send(target, wire) == "RETRY"
            assert _attempt(target) == (1, "RETRY", None, None)
            assert not wire.writes
            if not wire.connections:
                assert not wire.created and not wire.tls_names
            else:
                assert wire.connections == [(PUBLIC_PEER, 443)]
                assert wire.tls_names == ([PUSH_HOST] if wire.invalid_cert else [])

        target, body, private, _ = _registered_target(sessions, events[0])
        redirect = _Wire([PUBLIC_PEER, PUBLIC_PEER], status=302)
        assert send(target, redirect) == "RETRY"
        assert redirect.queries == [(PUSH_HOST, 443)] * 2 and redirect.connections == [
            (PUBLIC_PEER, 443)
        ]
        assert redirect.tls_names == [PUSH_HOST]
        _assert_plaintext(redirect, private, body, {"type": "DOCTOR_ATTENDANCE"})
        _retry_due(target)
        rebound = _Wire([PUBLIC_PEER, "10.0.0.1"])
        assert send(target, rebound) == "FAILED"
        assert _attempt(target)[:2] == (2, "FAILED")
        assert (
            not rebound.created
            and not rebound.connections
            and not rebound.writes
            and not rebound.tls_names
        )

        for status, outcome in ((410, "EXPIRED"), (None, "UNKNOWN")):
            target, body, private, key = _registered_target(sessions, events[0])
            wire = _Wire([PUBLIC_PEER, PUBLIC_PEER], status=status)
            assert send(target, wire) == outcome
            assert _attempt(target) == (1, outcome, "GENERIC", None)
            _assert_plaintext(wire, private, body, {"type": "DOCTOR_ATTENDANCE"})
            empty = _Wire([])
            assert (
                send(target, empty) == "NO_WORK"
                and not empty.writes
                and not empty.queries
            )
            if outcome == "EXPIRED":
                _denial(_command(sessions.owner, SUBSCRIBE, body, key), 404)
                device = next(
                    row
                    for row in _state(sessions.clinic)[0]
                    if row[0] == target.device_subscription_id
                )
                assert device[9] == "PROVIDER_EXPIRED"
    finally:
        engine.dispose()
    assert "Synthetic Family Patient" not in caplog.text
