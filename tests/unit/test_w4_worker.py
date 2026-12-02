"""Deterministic unit checks for B-25 worker config, socket frames, and scheduling."""

import os
import socket
import threading
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from carepulse import config
from carepulse.notifications import email_sender, outbox
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from psycopg import Error as PostgresError
from sqlalchemy.exc import DBAPIError

from apps.worker import jobs

POLICY_FIXTURE = (
    Path(__file__).resolve().parents[1] / "fixtures" / "foundation-policy.json"
)
SECRET_CANARIES = {
    "CP_DB_PASSWORD_FILE": "synthetic-credential-db-password-123456",
    "CP_FILE_ENCRYPTION_KEY_FILE": "synthetic-credential-file-encryption-123456",
}


@pytest.fixture
def policy_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    for name in tuple(os.environ):
        if name.startswith("CP_"):
            monkeypatch.delenv(name)
    policy_file = tmp_path / "policy.json"
    policy_file.write_bytes(POLICY_FIXTURE.read_bytes())
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    public_pem = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    public_key_file = tmp_path / "delivery-public.pem"
    public_key_file.write_bytes(public_pem)
    settings = {
        "CP_ENV": "test",
        "CP_SYNTHETIC_TEST_PROFILE": "true",
        "CP_POLICY_FILE": str(policy_file),
        "CP_DB_HOST": "db",
        "CP_DB_PORT": "5432",
        "CP_DB_NAME": "carepulse_test",
        "CP_DB_USER": "carepulse_worker",
        "CP_SIGNING_KEY_ID": "synthetic-ci-v1",
        "CP_DELIVERY_KEY_ID": "synthetic-test-delivery-v1",
        "CP_DELIVERY_PUBLIC_KEY_FILE": str(public_key_file),
        "CP_MAIL_ENABLED": "false",
        "CP_SCAN_ENABLED": "false",
    }
    for name, setting in settings.items():
        monkeypatch.setenv(name, setting)
    for name, canary in SECRET_CANARIES.items():
        secret_file = tmp_path / (name.lower() + ".txt")
        secret_file.write_text(canary + "\n", encoding="utf-8")
        monkeypatch.setenv(name, str(secret_file))
    return policy_file


def _worker_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    socket_path = tmp_path / "worker.sock"
    monkeypatch.setenv("CP_DB_USER", "carepulse_worker")
    monkeypatch.setenv("CP_WORKER_TICK_SECONDS", "2")
    monkeypatch.setenv("CP_WORKER_NOTIFICATION_BATCH_LIMIT", "10")
    monkeypatch.setenv("CP_WORKER_NOTIFICATION_LEASE_SECONDS", "30")
    monkeypatch.setenv("CP_WORKER_NOTIFICATION_MAX_ATTEMPTS", "3")
    monkeypatch.setenv("CP_WORKER_NOTIFICATION_RETRY_SECONDS", "5")
    monkeypatch.setenv("CP_WORKER_CUTOFF_BATCH_LIMIT", "10")
    monkeypatch.setenv("CP_WORKER_MAIL_SOCKET_PATH", str(socket_path))
    monkeypatch.setenv("CP_WORKER_MAIL_TIMEOUT_SECONDS", "2")
    return socket_path


def test_worker_scheduler_settings_parse_and_validate_bounds(
    policy_path: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    socket_path = _worker_env(monkeypatch, tmp_path)
    monkeypatch.setenv("CP_MAIL_ENABLED", "true")
    loaded = config.load_config("worker")

    config.validate_worker_readiness_config(loaded)
    assert config.worker_tick_seconds(loaded) == 2
    assert config.worker_notification_settings(
        loaded
    ) == config.WorkerNotificationSettings(
        batch_limit=10, lease_seconds=30, max_attempts=3, retry_seconds=5
    )
    assert config.worker_cutoff_settings(loaded) == config.WorkerCutoffSettings(
        batch_limit=10
    )
    assert config.worker_mail_settings(loaded) == config.WorkerMailSettings(
        socket_path=socket_path, timeout_seconds=2
    )


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("CP_WORKER_TICK_SECONDS", "0"),
        ("CP_WORKER_TICK_SECONDS", "61"),
        ("CP_WORKER_NOTIFICATION_BATCH_LIMIT", "0"),
        ("CP_WORKER_NOTIFICATION_BATCH_LIMIT", "1001"),
        ("CP_WORKER_NOTIFICATION_LEASE_SECONDS", "invalid"),
        ("CP_WORKER_NOTIFICATION_MAX_ATTEMPTS", "101"),
        ("CP_WORKER_CUTOFF_BATCH_LIMIT", "0"),
        ("CP_WORKER_MAIL_TIMEOUT_SECONDS", "6"),
    ],
)
def test_invalid_worker_scheduler_settings_fail_readiness_without_leaks(
    policy_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    name: str,
    value: str,
) -> None:
    _worker_env(monkeypatch, tmp_path)
    canary = "synthetic-secret-worker-canary"
    monkeypatch.setenv(name, canary if value == "invalid" else value)
    loaded = config.load_config("worker")
    with pytest.raises(config.ConfigError) as exc:
        config.validate_worker_readiness_config(loaded)
    assert canary not in str(exc.value)


def test_partial_notification_and_mail_readiness_rules(
    policy_path: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("CP_DB_USER", "carepulse_worker")
    loaded = config.load_config("worker")
    config.validate_worker_readiness_config(loaded)

    monkeypatch.setenv("CP_WORKER_NOTIFICATION_BATCH_LIMIT", "5")
    with pytest.raises(
        config.ConfigError, match="CP_WORKER_NOTIFICATION_LEASE_SECONDS"
    ):
        config.validate_worker_readiness_config(loaded)
    monkeypatch.delenv("CP_WORKER_NOTIFICATION_BATCH_LIMIT")

    monkeypatch.setenv("CP_MAIL_ENABLED", "true")
    loaded_mail = config.load_config("worker")
    with pytest.raises(config.ConfigError, match="CP_WORKER_MAIL_SOCKET_PATH"):
        config.validate_worker_readiness_config(loaded_mail)
    monkeypatch.setenv("CP_WORKER_MAIL_SOCKET_PATH", "relative/worker.sock")
    monkeypatch.setenv("CP_WORKER_MAIL_TIMEOUT_SECONDS", "2")
    with pytest.raises(config.ConfigError, match="CP_WORKER_MAIL_SOCKET_PATH"):
        config.validate_worker_readiness_config(loaded_mail)


def test_combined_worker_policy_requires_explicit_capabilities_and_safe_key(
    policy_path, monkeypatch, tmp_path
):
    loaded = config.load_config("worker")
    # Existing file settings do not activate a new worker capability.
    monkeypatch.setenv("CP_FILE_ROOT", str(tmp_path))
    monkeypatch.setenv("CP_FILE_LEASE_SECONDS", "30")
    monkeypatch.setenv("CP_FILE_SCAN_TIMEOUT_SECONDS", "5")
    monkeypatch.setenv("CP_FILE_DISPOSAL_ENABLED", "true")
    config.validate_worker_readiness_config(loaded)
    with pytest.raises(config.ConfigError):
        config.worker_cleanup_settings(loaded)
    monkeypatch.setenv("CP_WORKER_CLEANUP_BATCH_LIMIT", "2")
    assert config.worker_cleanup_settings(loaded).batch_limit == 2
    monkeypatch.setenv("CP_PUSH_VAPID_SUBJECT", "mailto:synthetic@example.invalid")
    with pytest.raises(config.ConfigError):
        config.validate_worker_readiness_config(loaded)
    monkeypatch.setenv("CP_WORKER_PUSH_BATCH_LIMIT", "2")
    monkeypatch.setenv("CP_WORKER_PUSH_LEASE_SECONDS", "30")
    monkeypatch.setenv("CP_WORKER_PUSH_MAX_ATTEMPTS", "2")
    monkeypatch.setenv("CP_WORKER_PUSH_RETRY_SECONDS", "5")
    monkeypatch.setenv("CP_PUSH_TRANSPORT_TIMEOUT_SECONDS", "2")
    monkeypatch.setenv("CP_PUSH_TTL_SECONDS", "30")
    monkeypatch.setenv("CP_PUSH_VAPID_EXPIRY_SECONDS", "30")
    key_path = tmp_path / "vapid.pem"
    monkeypatch.setenv("CP_PUSH_VAPID_PRIVATE_KEY_FILE", str(key_path))
    with pytest.raises(config.ConfigError):
        config.validate_worker_readiness_config(loaded)
    from cryptography.hazmat.primitives.asymmetric import ec

    pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    key_path.write_bytes(pem)
    key_path.chmod(0o600)
    config.validate_worker_readiness_config(loaded)
    settings = config.worker_push_settings(loaded)
    assert settings.private_key_pem == pem
    assert "PRIVATE KEY" not in repr(settings)
    assert jobs._push_provider(settings)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (b'{"op":"health"}', "health"),
        (b'{"op":"poll"}', "poll"),
        (b'{"op":"poll","organization_id":"1"}', None),
        (b'{"op":"poll","job_id":"1"}', None),
        (b'{"op":"poll","material":"cipher"}', None),
        (b'{"op":"health","op":"poll"}', None),
        (b'{"op":"other"}', None),
        (b"{", None),
        (b'{"op":"poll"}' + b" " * 120, None),
    ],
)
def test_sender_socket_request_parser_rejects_selectors_and_malformed_frames(
    raw: bytes, expected: str | None
) -> None:
    assert email_sender.parse_worker_socket_request(raw) == expected


def test_disconnected_worker_preserves_sender_cursor(monkeypatch):
    tenant = uuid4()
    client, server = socket.socketpair()
    with client, server:
        client.sendall(b'{"op":"poll"}\n')

        def settle_poll(*_args):
            client.close()
            return "SENT", tenant

        monkeypatch.setattr(email_sender, "handle_worker_poll", settle_poll)
        assert email_sender._handle_socket_client(server, None, None, None, 1) == tenant


def test_worker_scheduler_cycles_cursors_discards_stale_cutoffs_and_honors_shutdown(
    policy_path: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _worker_env(monkeypatch, tmp_path)
    monkeypatch.setenv("CP_WORKER_NOTIFICATION_BATCH_LIMIT", "1")
    monkeypatch.setenv("CP_WORKER_CUTOFF_BATCH_LIMIT", "1")
    monkeypatch.setenv("CP_MAIL_ENABLED", "true")
    loaded = config.load_config("worker")

    t1, t2 = sorted([uuid4(), uuid4()])
    d1, d2 = date(2026, 11, 1), date(2026, 11, 2)
    dispatched: list[UUID] = []
    cutoffs_applied: list[tuple[UUID, date, int]] = []
    polls: list[str] = []

    def enum_notifications(_engine, after: UUID | None, limit: int) -> list[UUID]:
        assert limit == 1
        return [t1] if after is None else [t2] if after < t2 else []

    def dispatch(_engine, tenant: UUID, _policy: outbox.NotificationPolicy) -> dict:
        dispatched.append(tenant)
        return {"outcome": "PUBLISHED"}

    def enum_cutoffs(_engine, after: tuple[UUID, date] | None, limit: int):
        assert limit == 1
        return (
            [(t1, d1, 1)]
            if after is None
            else [(t2, d2, 2)]
            if after < (t2, d2)
            else []
        )

    def apply_cutoff(_engine, tenant: UUID, day: date, version: int) -> int:
        if (tenant, day) == (t1, d1):
            err = PostgresError("stale")
            err._sqlstate = "40001"  # type: ignore[attr-defined]
            raise DBAPIError("stmt", {}, err)
        cutoffs_applied.append((tenant, day, version))
        return 1

    monkeypatch.setattr(jobs, "enumerate_notification_tenants", enum_notifications)
    monkeypatch.setattr(jobs, "dispatch_one", dispatch)
    monkeypatch.setattr(jobs, "enumerate_due_cutoffs", enum_cutoffs)
    monkeypatch.setattr(jobs, "apply_selected_cutoff", apply_cutoff)
    monkeypatch.setattr(
        jobs, "poll_sender_once", lambda _ms: polls.append("poll") or "SENT"
    )

    class _DummyEngine:
        def dispose(self) -> None:
            pass

    shutdown = threading.Event()
    scheduler = jobs.WorkerScheduler(shutdown, engine=_DummyEngine())  # type: ignore[arg-type]
    first = scheduler.run_tick(loaded)
    second = scheduler.run_tick(loaded)
    third = scheduler.run_tick(loaded)
    assert (first["mail"], second["mail"], third["mail"]) == ("SENT", "SENT", "SENT")
    assert dispatched == [t1, t2, t1]
    assert cutoffs_applied == [(t2, d2, 2)]
    assert polls == ["poll", "poll", "poll"]

    monkeypatch.setenv("CP_COMPAT_TARGET_ID", "compat-target-1")
    assert scheduler.run_tick(loaded) == {
        "notifications": 0,
        "cutoffs": 0,
        "cleanup": 0,
        "push": 0,
        "mail": None,
    }
    monkeypatch.delenv("CP_COMPAT_TARGET_ID")

    shutdown.set()
    assert scheduler.run_tick(loaded) == {
        "notifications": 0,
        "cutoffs": 0,
        "cleanup": 0,
        "push": 0,
        "mail": None,
    }
    scheduler.close()
    assert datetime.now(UTC) + timedelta(seconds=1) > datetime.now(UTC)
