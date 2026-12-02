"""B-24 alert projection and controlled Web Push transport boundaries."""

import base64
import io
import json
import socket
import ssl
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from carepulse.notifications import projections, webpush
from carepulse.notifications.outbox import NotificationPolicy
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.exc import OperationalError

ENDPOINT = "https://push.example.test/opaque-device?token=synthetic"
HOST = "push.example.test"
PUBLIC = "8.8.8.8"


def _encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


@pytest.fixture
def subscription():
    key = ec.generate_private_key(ec.SECP256R1())
    point = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return webpush.PushSubscription(ENDPOINT, _encode(point), _encode(b"a" * 16))


@pytest.mark.parametrize(
    ("source", "origin", "doctor_sound", "reception_sound"),
    [
        ("PATIENT_CHECKED_IN", "RECEPTIONIST", True, False),
        ("APPOINTMENT_INTAKE", "RECEPTIONIST", True, False),
        ("APPOINTMENT_ADMITTED", "DOCTOR_OWNER", False, True),
        ("DOCTOR_CANCELLED_APPOINTMENT", "DOCTOR_OWNER", False, True),
        ("VISIT_EXAMINATION_CANCELLED", "DOCTOR_OWNER", False, True),
        ("DOCTOR_RESCHEDULED_APPOINTMENT", "DOCTOR_OWNER", False, True),
        ("DOCTOR_CANCELLED_APPOINTMENT", "RECEPTIONIST", False, False),
        ("VISIT_EXAMINATION_CANCELLED", "RECEPTIONIST", False, False),
        ("DOCTOR_RESCHEDULED_APPOINTMENT", "RECEPTIONIST", False, False),
        ("APPOINTMENT_CANCELLED", "DOCTOR_OWNER", False, False),
        ("APPOINTMENT_RESCHEDULED", "DOCTOR_OWNER", False, False),
        ("APPOINTMENT_CANCELLED", "RECEPTIONIST", False, False),
        ("APPOINTMENT_RESCHEDULED", "RECEPTIONIST", False, False),
        ("VISIT_EXAMINATION_COMPLETED", "DOCTOR_OWNER", False, False),
        ("APPOINTMENT_MARKED_NO_SHOW", "SYSTEM", False, False),
        ("DOCTOR_PAUSE_CHANGED", "DOCTOR_OWNER", False, False),
        ("SNAPSHOT", "SYSTEM", False, False),
        ("REPLAY", "SYSTEM", False, False),
        ("ROLLBACK", "SYSTEM", False, False),
    ],
)
def test_committed_logical_alert_routing(source, origin, doctor_sound, reception_sound):
    doctor = projections.notification_type(source, origin, "DOCTOR_OWNER")
    receptionist = projections.notification_type(source, origin, "RECEPTIONIST")
    assert projections.push_eligible(doctor, "DOCTOR_OWNER") == doctor_sound
    assert not projections.push_eligible(receptionist, "RECEPTIONIST")
    assert projections.sound_eligible(doctor, "DOCTOR_OWNER") == doctor_sound
    assert projections.sound_eligible(receptionist, "RECEPTIONIST") == reception_sound
    assert not projections.sound_eligible(doctor, "RECEPTIONIST")
    assert not projections.sound_eligible(receptionist, "DOCTOR_OWNER")
    assert not projections.sound_eligible(doctor, "OPERATOR")


def test_exact_generic_and_name_only_payload():
    assert json.loads(webpush.attendance_payload(None)) == {"type": "DOCTOR_ATTENDANCE"}
    assert json.loads(webpush.attendance_payload("Synthetic Name")) == {
        "type": "DOCTOR_ATTENDANCE",
        "patient_name": "Synthetic Name",
    }


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://push.example.test/opaque",
        "https://127.0.0.1/opaque",
        "https://[::1]/opaque",
        "https://localhost/opaque",
        "https://push.localhost/opaque",
        "https://push.local/opaque",
        "https://push.internal/opaque",
        "https://user@push.example.test/opaque",
        "https://push.example.test:8443/opaque",
        "https://push.example.test/opaque#fragment",
        "https://push.example.test/opaque\r\nX-Foo:bar",
        "https://push.example.test\\@localhost/opaque",
        "https://push.example.test/%QQ",
        "https://push.example.test//127.0.0.1/opaque",
    ],
)
def test_invalid_endpoint_shape(endpoint):
    with pytest.raises(webpush.InvalidSubscription, match="^Invalid push endpoint$"):
        webpush.parse_endpoint(endpoint)


def test_invalid_key_shapes(subscription):
    for p256dh, auth in (
        (subscription.p256dh + "=", subscription.auth),
        ("x", subscription.auth),
        (_encode(b"\x04" + b"\0" * 64), subscription.auth),
        (subscription.p256dh, _encode(b"short")),
        (subscription.p256dh, subscription.auth + "="),
    ):
        with pytest.raises(webpush.InvalidSubscription, match="^Invalid push key$"):
            webpush.validate_keys(p256dh, auth)
    webpush.validate_keys(subscription.p256dh, subscription.auth)


def _dns_answer(ip):
    family = socket.AF_INET6 if ":" in ip else socket.AF_INET
    address = (ip, 443, 0, 0) if family == socket.AF_INET6 else (ip, 443)
    return family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", address


@pytest.mark.parametrize(
    "forbidden",
    [
        "127.0.0.1",
        "10.0.0.1",
        "172.16.0.1",
        "192.168.0.1",
        "169.254.169.254",
        "100.64.0.1",
        "224.0.0.1",
        "0.0.0.0",
        "::1",
        "fc00::1",
        "fe80::1",
        "::ffff:8.8.8.8",
        "64:ff9b::a00:1",
    ],
)
def test_registration_denies_mixed_dns_destinations(
    monkeypatch, subscription, forbidden
):
    monkeypatch.setattr(
        webpush.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [_dns_answer(PUBLIC), _dns_answer(forbidden)],
    )
    with pytest.raises(webpush.InvalidSubscription, match="^Invalid push destination$"):
        webpush.validate_subscription(
            subscription.endpoint, subscription.p256dh, subscription.auth
        )


class ControlledSocket:
    def __init__(self, peer, response):
        self.peer = peer
        self.response = response
        self.connects = []
        self.writes = []
        self.closed = False

    def settimeout(self, timeout):
        assert timeout > 0

    def connect(self, address):
        self.connects.append(address)

    def getpeername(self):
        return self.peer

    def sendall(self, data):
        self.writes.append(data)

    def makefile(self, mode):
        assert mode == "rb"
        return io.BytesIO(self.response)

    def close(self):
        self.closed = True


def _controlled_tls(monkeypatch, sock, *, deny=False):
    names = []

    def wrap(context, raw, *, server_hostname):
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname is True
        assert raw is sock
        names.append(server_hostname)
        if deny:
            raise ssl.SSLCertVerificationError("synthetic certificate mismatch")
        return raw

    monkeypatch.setattr(webpush.socket, "socket", lambda *args: sock)
    monkeypatch.setattr(ssl.SSLContext, "wrap_socket", wrap)
    return names


def test_dns_change_before_connect_and_reconnect(monkeypatch, subscription):
    answers = iter([PUBLIC, "127.0.0.1", PUBLIC, "10.0.0.1"])
    monkeypatch.setattr(
        webpush.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [_dns_answer(next(answers))],
    )
    sock = ControlledSocket((PUBLIC, 443), b"")
    names = _controlled_tls(monkeypatch, sock)
    webpush.validate_subscription(
        subscription.endpoint, subscription.p256dh, subscription.auth
    )
    endpoint = webpush.parse_endpoint(subscription.endpoint)
    assert webpush.transport_payload(endpoint, b"encrypted", {}, 1) == "FAILED"
    assert sock.connects == [] and sock.writes == [] and names == []
    connection = webpush.PinnedHTTPSConnection(HOST, 1)
    connection.connect()
    connection.close()
    with pytest.raises(webpush.InvalidSubscription):
        connection.connect()
    assert sock.connects == [(PUBLIC, 443)] and names == [HOST] and sock.writes == []


@pytest.mark.parametrize("peer,deny_cert", [("127.0.0.1", False), (PUBLIC, True)])
def test_peer_mismatch_or_invalid_certificate_never_writes(
    monkeypatch, peer, deny_cert
):
    monkeypatch.setattr(
        webpush.socket, "getaddrinfo", lambda *args, **kwargs: [_dns_answer(PUBLIC)]
    )
    sock = ControlledSocket((peer, 443), b"")
    names = _controlled_tls(monkeypatch, sock, deny=deny_cert)
    assert (
        webpush.transport_payload(webpush.parse_endpoint(ENDPOINT), b"encrypted", {}, 1)
        == "FAILED"
    )
    assert sock.connects == [(PUBLIC, 443)]
    assert sock.writes == [] and sock.closed
    assert names == ([HOST] if deny_cert else [])


@pytest.mark.parametrize(
    "status,expected",
    [(201, "SENT"), (302, "FAILED"), (410, "EXPIRED"), (503, "FAILED")],
)
def test_direct_https_no_redirect_or_proxy(monkeypatch, status, expected):
    queries = []

    def resolve(host, *args, **kwargs):
        queries.append(host)
        return [_dns_answer(PUBLIC)]

    monkeypatch.setattr(webpush.socket, "getaddrinfo", resolve)
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:3128")
    sock = ControlledSocket(
        (PUBLIC, 443),
        f"HTTP/1.1 {status} Synthetic\r\nLocation: https://127.0.0.1/forbidden\r\nContent-Length: 0\r\n\r\n".encode(
            "ascii"
        ),
    )
    names = _controlled_tls(monkeypatch, sock)
    assert (
        webpush.transport_payload(webpush.parse_endpoint(ENDPOINT), b"encrypted", {}, 1)
        == expected
    )
    assert queries == names == [HOST]
    assert sock.connects == [(PUBLIC, 443)]
    wire = b"".join(sock.writes)
    assert b"POST /opaque-device?token=synthetic HTTP/1.1\r\n" in wire
    assert b"Host: push.example.test\r\n" in wire
    assert wire.endswith(b"encrypted") and b"127.0.0.1" not in wire


def test_unknown_after_possible_write(monkeypatch):
    monkeypatch.setattr(
        webpush.socket, "getaddrinfo", lambda *args, **kwargs: [_dns_answer(PUBLIC)]
    )
    sock = ControlledSocket((PUBLIC, 443), b"")
    _controlled_tls(monkeypatch, sock)
    assert (
        webpush.transport_payload(webpush.parse_endpoint(ENDPOINT), b"encrypted", {}, 1)
        == "UNKNOWN"
    )
    assert b"".join(sock.writes).endswith(b"encrypted")


def test_explicit_proxy_tunnel_denies_before_resolution(monkeypatch):
    def unexpected_resolution(*args, **kwargs):
        pytest.fail("Proxy destination must never be resolved")

    monkeypatch.setattr(webpush.socket, "getaddrinfo", unexpected_resolution)
    connection = webpush.PinnedHTTPSConnection(HOST, 1)
    connection.set_tunnel("127.0.0.1")
    with pytest.raises(webpush.InvalidSubscription, match="^Invalid push transport$"):
        connection.connect()


def test_real_encryption_and_vapid_use_pinned_transport(monkeypatch):
    import http_ece
    from py_vapid import Vapid

    doctor_device = ec.generate_private_key(ec.SECP256R1())
    vapid_key = ec.generate_private_key(ec.SECP256R1())
    doctor_point = doctor_device.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    pem = vapid_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    subscription = webpush.PushSubscription(
        ENDPOINT, _encode(doctor_point), _encode(b"a" * 16)
    )
    provider = webpush.PinnedWebPushProvider(
        pem, "mailto:test@example.test", webpush.PushTransportPolicy(1, 0, 60)
    )
    monkeypatch.setattr(
        webpush.socket, "getaddrinfo", lambda *args, **kwargs: [_dns_answer(PUBLIC)]
    )
    sock = ControlledSocket(
        (PUBLIC, 443), b"HTTP/1.1 201 Created\r\nContent-Length: 0\r\n\r\n"
    )
    names = _controlled_tls(monkeypatch, sock)
    payload = webpush.attendance_payload("Synthetic Name")
    assert provider.send(subscription, payload) == "SENT"
    headers, encrypted = b"".join(sock.writes).split(b"\r\n\r\n", 1)
    wire_headers = dict(line.split(b": ", 1) for line in headers.split(b"\r\n")[1:])
    assert wire_headers[b"Content-Encoding"] == b"aes128gcm"
    assert wire_headers[b"TTL"] == b"0"
    assert Vapid.verify(wire_headers[b"Authorization"].decode("ascii"))
    jwt = wire_headers[b"Authorization"].split(b"t=", 1)[1].split(b",k=", 1)[0]
    claims = jwt.split(b".")[1]
    decoded_claims = json.loads(
        base64.urlsafe_b64decode(claims + b"=" * (-len(claims) % 4))
    )
    assert decoded_claims["aud"] == f"https://{HOST}"
    assert decoded_claims["sub"] == "mailto:test@example.test"
    assert payload not in encrypted and b"Synthetic Name" not in encrypted
    assert (
        http_ece.decrypt(
            encrypted,
            private_key=doctor_device,
            auth_secret=b"a" * 16,
            version="aes128gcm",
        )
        == payload
    )
    assert sock.connects == [(PUBLIC, 443)] and names == [HOST]


@pytest.mark.parametrize("policy", [(0, 0, 60), (1, -1, 60), (1, 0, 0), (1, 0, 86401)])
def test_invalid_transport_policy_refuses_provider(policy):
    with pytest.raises(ValueError, match="^Invalid push transport policy$"):
        webpush.PushTransportPolicy(*policy)


def test_invalid_provider_key_is_sanitized(caplog):
    with pytest.raises(ValueError, match="^Invalid push provider configuration$"):
        webpush.PinnedWebPushProvider(
            b"synthetic-invalid-key",
            "mailto:test@example.test",
            webpush.PushTransportPolicy(1, 0, 60),
        )
    assert "synthetic-invalid-key" not in caplog.text


class ControlledStore:
    """Committed DB boundary responses; real generation/ownership are proved in T061."""

    def __init__(self, subscription, first, refreshed):
        self.target = webpush.PushTarget(uuid4(), uuid4(), uuid4())
        self.claimed = webpush.PushClaim(
            self.target, uuid4(), 1, 1, datetime.now(UTC) + timedelta(minutes=1)
        )
        self.subscription = subscription
        self.first = first
        self.refreshed = refreshed
        self.outcome = "DENIED"
        self.claim_calls = 0
        self.unknown_authorization = False
        self.unknown_finish = False

    def claim(self, target, policy):
        self.claim_calls += 1
        return self.claimed if target == self.target and self.claim_calls == 1 else None

    def prepare(self, claim, policy):
        return self.subscription

    def authorize(self, claim, policy):
        if self.unknown_authorization:
            self.outcome = "UNKNOWN"
            raise OperationalError(
                None, None, OSError("synthetic DB commit acknowledgment lost")
            )
        return self.first

    def reauthorize(self, claim, policy):
        return self.refreshed

    def finish(self, claim, outcome, policy):
        self.outcome = outcome
        if self.unknown_finish:
            raise OperationalError(
                None, None, OSError("synthetic DB commit acknowledgment lost")
            )
        return self.outcome

    def reconcile(self, claim):
        return self.outcome


class ControlledProvider:
    def __init__(self):
        self.handoffs = []

    def send(self, subscription, payload):
        self.handoffs.append((subscription, json.loads(payload)))
        return "SENT"


@pytest.fixture
def delivery_policy():
    return webpush.PushDeliveryPolicy(NotificationPolicy(10, 2, 1), 30)


@pytest.mark.parametrize("withdrawal", ["none", "name", "device", "authority"])
def test_fresh_handoff_ceiling_after_first_committed_authorization(
    monkeypatch, subscription, delivery_policy, withdrawal
):
    first = webpush.PushAuthorization(
        subscription, "DOCTOR_ATTENDANCE", "DOCTOR_OWNER", True, "Synthetic Name"
    )
    if withdrawal == "name":
        refreshed = webpush.PushAuthorization(
            subscription, "DOCTOR_ATTENDANCE", "DOCTOR_OWNER", False, "Synthetic Name"
        )
    elif withdrawal == "none":
        refreshed = first
    else:
        refreshed = None
    store = ControlledStore(subscription, first, refreshed)
    provider = ControlledProvider()
    monkeypatch.setattr(
        webpush.socket, "getaddrinfo", lambda *args, **kwargs: [_dns_answer(PUBLIC)]
    )
    disposition = webpush.send_push(store, store.target, delivery_policy, provider)
    if withdrawal in ("device", "authority"):
        assert disposition == "DENIED" and not provider.handoffs
    else:
        expected = {"type": "DOCTOR_ATTENDANCE"}
        if withdrawal == "none":
            expected["patient_name"] = "Synthetic Name"
        assert disposition == "SENT" and provider.handoffs == [(subscription, expected)]
    assert (
        webpush.send_push(store, store.target, delivery_policy, provider) == "NO_WORK"
    )
    assert len(provider.handoffs) == (0 if withdrawal in ("device", "authority") else 1)


def test_unknown_authorization_commit_never_hands_off(
    monkeypatch, subscription, delivery_policy
):
    authorization = webpush.PushAuthorization(
        subscription, "DOCTOR_ATTENDANCE", "DOCTOR_OWNER", False, None
    )
    store = ControlledStore(subscription, authorization, authorization)
    store.unknown_authorization = True
    provider = ControlledProvider()
    monkeypatch.setattr(
        webpush.socket, "getaddrinfo", lambda *args, **kwargs: [_dns_answer(PUBLIC)]
    )
    assert (
        webpush.send_push(store, store.target, delivery_policy, provider) == "UNKNOWN"
    )
    assert provider.handoffs == []


def test_unknown_finish_commit_reconciles_without_duplicate_handoff(
    monkeypatch, subscription, delivery_policy
):
    authorization = webpush.PushAuthorization(
        subscription, "DOCTOR_ATTENDANCE", "DOCTOR_OWNER", False, None
    )
    store = ControlledStore(subscription, authorization, authorization)
    store.unknown_finish = True
    provider = ControlledProvider()
    monkeypatch.setattr(
        webpush.socket, "getaddrinfo", lambda *args, **kwargs: [_dns_answer(PUBLIC)]
    )
    assert webpush.send_push(store, store.target, delivery_policy, provider) == "SENT"
    assert provider.handoffs == [(subscription, {"type": "DOCTOR_ATTENDANCE"})]
    assert (
        webpush.send_push(store, store.target, delivery_policy, provider) == "NO_WORK"
    )
    assert len(provider.handoffs) == 1


def test_wrong_role_or_changed_device_material_denies_handoff(
    monkeypatch, subscription, delivery_policy
):
    first = webpush.PushAuthorization(
        subscription, "DOCTOR_ATTENDANCE", "DOCTOR_OWNER", True, "Synthetic Name"
    )
    changed = webpush.PushSubscription(
        "https://other.example.test/device", subscription.p256dh, subscription.auth
    )
    refreshed = [
        webpush.PushAuthorization(
            subscription, "DOCTOR_ATTENDANCE", "RECEPTIONIST", True, "Synthetic Name"
        ),
        webpush.PushAuthorization(
            changed, "DOCTOR_ATTENDANCE", "DOCTOR_OWNER", True, "Synthetic Name"
        ),
    ]
    monkeypatch.setattr(
        webpush.socket, "getaddrinfo", lambda *args, **kwargs: [_dns_answer(PUBLIC)]
    )
    for final in refreshed:
        store = ControlledStore(subscription, first, final)
        provider = ControlledProvider()
        assert (
            webpush.send_push(store, store.target, delivery_policy, provider)
            == "FAILED"
        )
        assert provider.handoffs == []


def test_unclassified_provider_exception_is_held_without_secret_log(
    monkeypatch, subscription, delivery_policy, caplog
):
    authorization = webpush.PushAuthorization(
        subscription, "DOCTOR_ATTENDANCE", "DOCTOR_OWNER", True, "Synthetic Name"
    )
    store = ControlledStore(subscription, authorization, authorization)
    monkeypatch.setattr(
        webpush.socket, "getaddrinfo", lambda *args, **kwargs: [_dns_answer(PUBLIC)]
    )

    class UncertainProvider(ControlledProvider):
        def send(self, subscription, payload):
            super().send(subscription, payload)
            raise RuntimeError(subscription.endpoint + payload.decode())

    provider = UncertainProvider()
    assert (
        webpush.send_push(store, store.target, delivery_policy, provider) == "UNKNOWN"
    )
    assert (
        webpush.send_push(store, store.target, delivery_policy, provider) == "NO_WORK"
    )
    assert len(provider.handoffs) == 1
    assert subscription.endpoint not in caplog.text
    assert "Synthetic Name" not in caplog.text


def test_delivery_policy_requires_validated_attempt_policy():
    with pytest.raises(ValueError, match="^Invalid push authorization policy$"):
        webpush.PushDeliveryPolicy(None, 30)
