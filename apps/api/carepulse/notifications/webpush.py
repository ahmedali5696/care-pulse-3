"""Doctor-only Web Push transport; no endpoint, keys or payload in diagnostics."""

import base64
import binascii
import http.client
import ipaddress
import json
import re
import socket
import ssl
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol
from urllib.parse import urlsplit
from uuid import UUID

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.exc import DBAPIError

from carepulse.notifications.outbox import NotificationPolicy
from carepulse.notifications.projections import NotificationType, push_eligible


class InvalidSubscription(ValueError):
    """Sanitized invalid destination or key material."""


_DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
_KEY = re.compile(r"[A-Za-z0-9_-]+\Z")
_LOCAL_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa", ".onion")


@dataclass(frozen=True, slots=True, repr=False)
class PushEndpoint:
    hostname: str
    target: str

    @property
    def audience(self) -> str:
        return f"https://{self.hostname}"


def parse_endpoint(endpoint: str) -> PushEndpoint:
    if not isinstance(endpoint, str) or not 1 <= len(endpoint) <= 4096:
        raise InvalidSubscription("Invalid push endpoint")
    if (
        any(not 33 <= ord(char) <= 126 for char in endpoint)
        or any(char in endpoint for char in "\\#")
        or re.search(r"%(?![0-9a-fA-F]{2})", endpoint)
    ):
        raise InvalidSubscription("Invalid push endpoint")
    try:
        parsed = urlsplit(endpoint)
        hostname = parsed.hostname or ""
        valid = (
            parsed.scheme == "https"
            and parsed.netloc in (hostname, f"{hostname}:443")
            and endpoint.startswith("https://")
        )
    except ValueError:
        raise InvalidSubscription("Invalid push endpoint") from None
    if (
        not valid
        or not parsed.path.startswith("/")
        or parsed.path.startswith("//")
        or not _public_hostname(hostname)
    ):
        raise InvalidSubscription("Invalid push endpoint")
    target = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    return PushEndpoint(hostname, target)


def _public_hostname(hostname: str) -> bool:
    labels = hostname.split(".")
    return (
        len(hostname) <= 253
        and len(labels) >= 2
        and all(_DNS_LABEL.fullmatch(label) for label in labels)
        and any(char.isalpha() for char in labels[-1])
        and not hostname.endswith(_LOCAL_SUFFIXES)
    )


def _decode_key(encoded: str, length: int) -> bytes:
    if (
        not isinstance(encoded, str)
        or len(encoded) != (length * 8 + 5) // 6
        or not _KEY.fullmatch(encoded)
    ):
        raise InvalidSubscription("Invalid push key")
    try:
        decoded = base64.b64decode(
            encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True
        )
    except (ValueError, binascii.Error):
        raise InvalidSubscription("Invalid push key") from None
    canonical = base64.urlsafe_b64encode(decoded).decode("ascii").rstrip("=")
    if len(decoded) != length or canonical != encoded:
        raise InvalidSubscription("Invalid push key")
    return decoded


def validate_keys(p256dh: str, auth: str) -> None:
    public_key = _decode_key(p256dh, 65)
    _decode_key(auth, 16)
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public_key)
    except ValueError:
        raise InvalidSubscription("Invalid push key") from None


def _permitted_ip(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        return not (
            ip.ipv4_mapped
            or ip.sixtofour
            or ip.teredo
            or ip.is_site_local
            or ip.scope_id
            or ip in ipaddress.IPv6Network("64:ff9b::/96")
            or ip in ipaddress.IPv6Network("64:ff9b:1::/48")
        )
    return True


def resolve_peer(hostname: str) -> tuple[int, tuple]:
    """Reject mixed safe/unsafe answers; connect only to the checked numeric peer."""
    if not _public_hostname(hostname):
        raise InvalidSubscription("Invalid push destination")
    try:
        answers = socket.getaddrinfo(
            hostname, 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP
        )
        peers = [(family, address) for family, _, _, _, address in answers]
        if not peers or any(
            family not in (socket.AF_INET, socket.AF_INET6)
            or address[1] != 443
            or (family == socket.AF_INET6 and address[3] != 0)
            or not _permitted_ip(address[0])
            for family, address in peers
        ):
            raise InvalidSubscription("Invalid push destination")
    except (OSError, ValueError, IndexError):
        raise InvalidSubscription("Invalid push destination") from None
    return peers[0]


def validate_subscription(endpoint: str, p256dh: str, auth: str) -> None:
    destination = parse_endpoint(endpoint)
    validate_keys(p256dh, auth)
    resolve_peer(destination.hostname)


def _check_peer(connected: socket.socket, address: tuple) -> None:
    actual = connected.getpeername()
    if (
        ipaddress.ip_address(actual[0]) != ipaddress.ip_address(address[0])
        or actual[1] != address[1]
        or len(actual) != len(address)
        or (len(address) == 4 and actual[3] != address[3])
    ):
        raise InvalidSubscription("Invalid push peer")


class PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Direct TLS connection without proxy, redirect, DNS fallback or unverified peer."""

    def __init__(self, hostname: str, timeout: float):
        super().__init__(
            hostname, port=443, timeout=timeout, context=ssl.create_default_context()
        )

    def connect(self) -> None:
        if self._tunnel_host is not None:
            raise InvalidSubscription("Invalid push transport")
        family, address = resolve_peer(self.host)
        raw = socket.socket(family, socket.SOCK_STREAM, socket.IPPROTO_TCP)
        try:
            raw.settimeout(self.timeout)
            raw.connect(address)
            _check_peer(raw, address)
            tls = self._context.wrap_socket(raw, server_hostname=self.host)
            try:
                _check_peer(tls, address)
            except (OSError, ValueError):
                tls.close()
                raise
            self.sock = tls
        except (OSError, ValueError):
            raw.close()
            raise


TransportOutcome = Literal["SENT", "EXPIRED", "FAILED", "UNKNOWN"]


def transport_payload(
    endpoint: PushEndpoint, encrypted: bytes, headers: dict[str, str], timeout: float
) -> TransportOutcome:
    try:
        connection = PinnedHTTPSConnection(endpoint.hostname, timeout)
    except (OSError, ValueError):
        return "FAILED"
    try:
        try:
            connection.connect()
        except (OSError, ValueError):
            return "FAILED"
        connection.auto_open = 0
        try:
            connection.request("POST", endpoint.target, body=encrypted, headers=headers)
            with connection.getresponse() as response:
                status = response.status
        except (OSError, ValueError, http.client.HTTPException):
            return "UNKNOWN"
        if 200 <= status < 300:
            return "SENT"
        if status in (404, 410):
            return "EXPIRED"
        return "FAILED"
    finally:
        connection.close()


def attendance_payload(patient_name: str | None) -> bytes:
    """Only an independently consented current name may supplement the generic alert."""
    payload = {"type": "DOCTOR_ATTENDANCE"}
    if patient_name is not None:
        payload["patient_name"] = patient_name
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )


@dataclass(frozen=True, slots=True, repr=False)
class PushSubscription:
    endpoint: str
    p256dh: str
    auth: str


class PushProvider(Protocol):
    def send(
        self, subscription: PushSubscription, payload: bytes
    ) -> TransportOutcome: ...


@dataclass(frozen=True, slots=True, repr=False)
class PushTransportPolicy:
    timeout_seconds: int
    ttl_seconds: int
    vapid_expiry_seconds: int

    def __post_init__(self) -> None:
        if (
            type(self.timeout_seconds) is not int
            or not 0 < self.timeout_seconds <= 2_147_483_647
            or type(self.ttl_seconds) is not int
            or not 0 <= self.ttl_seconds <= 2_147_483_647
            or type(self.vapid_expiry_seconds) is not int
            or not 0 < self.vapid_expiry_seconds <= 86_400
        ):
            raise ValueError("Invalid push transport policy")


class PinnedWebPushProvider:
    """Use the Web Push/VAPID libraries only for encryption and signing."""

    def __init__(
        self, private_key_pem: bytes, subject: str, policy: PushTransportPolicy
    ):
        from py_vapid import Vapid, VapidException

        try:
            if not isinstance(policy, PushTransportPolicy):
                raise TypeError("Invalid policy")
            key = serialization.load_pem_private_key(private_key_pem, password=None)
            if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(
                key.curve, ec.SECP256R1
            ):
                raise TypeError("Invalid key")
            if not isinstance(subject, str) or not re.fullmatch(
                r"(?:mailto:[^\s@]+@[^\s@]+|https://[^\s/]+)", subject
            ):
                raise ValueError("Invalid subject")
            vapid = Vapid(private_key=key)
            vapid.sign(
                {
                    "aud": "https://example.invalid",
                    "sub": subject,
                    "exp": int(time.time()) + policy.vapid_expiry_seconds,
                }
            )
        except (ValueError, TypeError, VapidException):
            raise ValueError("Invalid push provider configuration") from None
        self._vapid = vapid
        self._subject = subject
        self._policy = policy

    def send(self, subscription: PushSubscription, payload: bytes) -> TransportOutcome:
        from http_ece import ECEException
        from py_vapid import VapidException
        from pywebpush import WebPusher, WebPushException

        try:
            endpoint = parse_endpoint(subscription.endpoint)
            validate_keys(subscription.p256dh, subscription.auth)
            encrypted = WebPusher(
                {
                    "endpoint": subscription.endpoint,
                    "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
                }
            ).encode(payload, content_encoding="aes128gcm")["body"]
            headers = self._vapid.sign(
                {
                    "aud": endpoint.audience,
                    "sub": self._subject,
                    "exp": int(time.time()) + self._policy.vapid_expiry_seconds,
                }
            )
        except (ValueError, ECEException, WebPushException, VapidException):
            return "FAILED"
        headers.update(
            {"Content-Encoding": "aes128gcm", "TTL": str(self._policy.ttl_seconds)}
        )
        return transport_payload(
            endpoint, encrypted, headers, self._policy.timeout_seconds
        )


@dataclass(frozen=True, slots=True)
class PushTarget:
    organization_id: UUID
    event_id: UUID
    device_subscription_id: UUID


@dataclass(frozen=True, slots=True)
class PushClaim:
    target: PushTarget
    claimant_id: UUID
    generation: int
    attempt_count: int
    lease_expires_at: datetime


@dataclass(frozen=True, slots=True)
class PushDeliveryPolicy:
    attempts: NotificationPolicy
    session_idle_minutes: int

    def __post_init__(self) -> None:
        if (
            not isinstance(self.attempts, NotificationPolicy)
            or type(self.session_idle_minutes) is not int
            or not 0 < self.session_idle_minutes <= 2_147_483_647
        ):
            raise ValueError("Invalid push authorization policy")


@dataclass(frozen=True, slots=True, repr=False)
class PushAuthorization:
    subscription: PushSubscription
    notification_type: NotificationType
    recipient_role: str
    name_consent: bool
    patient_name: str | None

    def payload(self) -> bytes:
        if not push_eligible(self.notification_type, self.recipient_role):
            raise InvalidSubscription("Invalid push authorization")
        return attendance_payload(
            self.patient_name if self.name_consent is True else None
        )


class PushAttemptStore(Protocol):
    """Each method returns only after its scoped database transaction has committed.

    Authorization/reauthorization denial records the safe disposition. The first
    authorization fences the handoff, and reauthorization consumes that fence
    once for the original claimant under fresh live authority. No recovery can
    reuse a committed handoff fence or guess at unknown provider acceptance.
    """

    def claim(
        self, target: PushTarget, policy: PushDeliveryPolicy
    ) -> PushClaim | None: ...
    def prepare(
        self, claim: PushClaim, policy: PushDeliveryPolicy
    ) -> PushSubscription | None: ...
    def authorize(
        self, claim: PushClaim, policy: PushDeliveryPolicy
    ) -> PushAuthorization | None: ...
    def reauthorize(
        self, claim: PushClaim, policy: PushDeliveryPolicy
    ) -> PushAuthorization | None: ...
    def finish(
        self, claim: PushClaim, outcome: TransportOutcome, policy: PushDeliveryPolicy
    ) -> str: ...
    def reconcile(self, claim: PushClaim) -> str: ...


def _finish_push(
    store: PushAttemptStore,
    claim: PushClaim,
    outcome: TransportOutcome,
    policy: PushDeliveryPolicy,
) -> str:
    try:
        return store.finish(claim, outcome, policy)
    except DBAPIError:
        return store.reconcile(claim)


def _authorized_handoff(
    store: PushAttemptStore, claim: PushClaim, policy: PushDeliveryPolicy
) -> PushAuthorization | None:
    if store.authorize(claim, policy) is None:
        return None
    # A withdrawal observed after the first committed ceiling must supersede it.
    return store.reauthorize(claim, policy)


def send_push(
    store: PushAttemptStore,
    target: PushTarget,
    policy: PushDeliveryPolicy,
    provider: PushProvider,
) -> str:
    """Claim and hand off one committed logical Doctor attendance alert/device."""
    claim = store.claim(target, policy)
    if claim is None:
        return "NO_WORK"
    if claim.target != target:
        raise InvalidSubscription("Invalid push claim")
    return send_claimed_push(store, claim, policy, provider)


def send_claimed_push(
    store: PushAttemptStore,
    claim: PushClaim,
    policy: PushDeliveryPolicy,
    provider: PushProvider,
) -> str:
    subscription = store.prepare(claim, policy)
    if subscription is None:
        return store.reconcile(claim)
    try:
        validate_subscription(
            subscription.endpoint, subscription.p256dh, subscription.auth
        )
    except InvalidSubscription:
        return _finish_push(store, claim, "FAILED", policy)
    try:
        authorized = _authorized_handoff(store, claim, policy)
    except DBAPIError:
        return store.reconcile(claim)
    if authorized is None:
        return store.reconcile(claim)
    if authorized.subscription != subscription:
        return _finish_push(store, claim, "FAILED", policy)
    try:
        payload = authorized.payload()
    except InvalidSubscription:
        return _finish_push(store, claim, "FAILED", policy)
    try:
        outcome = provider.send(authorized.subscription, payload)
    except Exception:  # noqa: BLE001 - provider acceptance may be unknown
        # An unclassified transport exception may follow a provider acceptance.
        # Persist an uncertain outcome, without recording the exception or data.
        outcome = "UNKNOWN"
    if outcome not in ("SENT", "EXPIRED", "FAILED", "UNKNOWN"):
        outcome = "UNKNOWN"
    return _finish_push(store, claim, outcome, policy)
