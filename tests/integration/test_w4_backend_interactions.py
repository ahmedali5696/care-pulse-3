"""T072: combined B-25 process invocation of B-21 cleanup and B-24 push."""

from dataclasses import replace
from uuid import UUID

import pytest
from carepulse.notifications import webpush
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w3_cutoff_races import worker as worker  # noqa: PLC0414
from test_w4_export_races import (
    _after_disposal,
    _create,
    _export_rows,
    _new,
    _physical,
    _prepare,
    _quota_observed,
    _ready_evidence,
    _state,
    _wait_abandoned,
)
from test_w4_exports import exports as exports  # noqa: PLC0414
from test_w4_push_persistence import _enroll

from apps.worker import jobs

_FORBIDDEN_ROLES = (
    "carepulse_api",
    "carepulse_web",
    "carepulse_gate",
    "carepulse_sender",
    "carepulse_operator",
)
_BASE_ENV = {
    "CP_DB_USER": "carepulse_worker",
    "CP_DB_PASSWORD_FILE": "/run/secrets/worker_db_password",
    "CP_FILE_ENCRYPTION_KEY_FILE": "/run/secrets/file_encryption_key",
    "CP_MAIL_ENABLED": "false",
    "CP_WORKER_MAIL_SOCKET_PATH": "/run/carepulse-mail/unused.sock",
    "CP_WORKER_TICK_SECONDS": "",
    "CP_WORKER_NOTIFICATION_BATCH_LIMIT": "",
    "CP_WORKER_NOTIFICATION_LEASE_SECONDS": "",
    "CP_WORKER_NOTIFICATION_MAX_ATTEMPTS": "",
    "CP_WORKER_NOTIFICATION_RETRY_SECONDS": "",
    "CP_WORKER_CUTOFF_BATCH_LIMIT": "",
}


def _configure_tick(monkeypatch, clinic, **overrides):
    """Bind one bounded worker tick to the exports fixture file runtime."""
    settings = clinic.file_settings
    env = dict(_BASE_ENV)
    env.update(
        {
            "CP_FILE_ROOT": str(settings.root),
            "CP_FILE_LEASE_SECONDS": str(settings.lease_seconds),
            "CP_FILE_SCAN_TIMEOUT_SECONDS": str(settings.scan_timeout_seconds),
            "CP_FILE_DISPOSAL_ENABLED": "true",
            "CP_WORKER_CLEANUP_BATCH_LIMIT": "10",
        }
    )
    env.update(overrides)
    for key, value in env.items():
        if value == "":
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)


def _claim_row(clinic, export_id):
    with clinic.migration.connect() as conn:
        return conn.execute(
            text("""SELECT claimant_id::text, completed
                FROM public.b21_cleanup_claims
                WHERE organization_id=:tenant AND owner_kind='EXPORT'
                    AND owner_id=:id AND generation=1"""),
            {"tenant": clinic.tenant, "id": export_id},
        ).first()


def _abandoned(clinic, *, lease_seconds=2):
    """Prepare one export candidate whose B-21 lease has actually expired."""
    clinic.file_settings = replace(
        clinic.file_settings,
        lease_seconds=lease_seconds,
        scan_timeout_seconds=max(1, lease_seconds - 1),
    )
    patient = _new(clinic)
    _, prepared, _ = _prepare(clinic, clinic.owner, patient)
    export_id = UUID(prepared["export_id"])
    locators = (prepared["record_object_id"], prepared["manifest_object_id"])
    _wait_abandoned(clinic, export_id)
    return patient, export_id, locators


def test_worker_tick_disposes_abandoned_export_and_protects_ready(
    exports, worker, monkeypatch
):
    clinic = exports
    ready_patient = _new(clinic)
    ready, _, _, _ = _create(clinic, clinic.owner, ready_patient)
    committed_physical = _physical(clinic)
    patient, export_id, locators = _abandoned(clinic)
    _configure_tick(monkeypatch, clinic)
    scheduler = jobs.WorkerScheduler(engine=worker)
    try:
        tick = scheduler.run_tick()
        assert tick["cleanup"] == 1
        assert tick["push"] == 0
        after = _state(clinic)
        assert _export_rows(after, "patient_exports", export_id)[0]["state"] == "FAILED"
        assert (
            _export_rows(after, "staging_attempts", export_id)[0]["state"] == "DISPOSED"
        )
        assert _quota_observed(clinic, patient) == (0, 0)
        _ready_evidence(after, ready)
        assert _quota_observed(clinic, ready_patient) == (
            2,
            sum(
                artifact["byte_length"]
                for artifact in _export_rows(
                    after, "export_artifacts", UUID(ready["export_id"])
                )
            ),
        )
        assert _physical(clinic) == _after_disposal(committed_physical, *locators)
        claim = _claim_row(clinic, export_id)
        assert claim is not None and claim[1] is True
        # A restarted process finds no remaining eligible candidate: the
        # completed B-21 claim fences re-attempts at the same generation and
        # the READY artifact stays committed with its original bytes.
        assert scheduler.run_tick()["cleanup"] == 0
        assert _state(clinic) == after
        assert _physical(clinic) == _after_disposal(committed_physical, *locators)
    finally:
        scheduler.close()


def test_worker_tick_advances_bounded_cleanup_cursor_across_ticks(
    exports, worker, monkeypatch
):
    clinic = exports
    first = _abandoned(clinic)
    second = _abandoned(clinic)
    _configure_tick(monkeypatch, clinic, CP_WORKER_CLEANUP_BATCH_LIMIT="1")
    scheduler = jobs.WorkerScheduler(engine=worker)
    try:
        assert scheduler.run_tick()["cleanup"] == 1
        assert scheduler.run_tick()["cleanup"] == 1
        for patient, _, _ in (first, second):
            assert _quota_observed(clinic, patient) == (0, 0)
        assert scheduler.run_tick()["cleanup"] == 0
        assert all(
            _claim_row(clinic, export_id)[1] is True
            for _, export_id, _ in (first, second)
        )
    finally:
        scheduler.close()


def test_disabled_disposal_tick_has_zero_cleanup_effects(exports, worker, monkeypatch):
    clinic = exports
    patient, export_id, locators = _abandoned(clinic)
    before, remaining = _state(clinic), _physical(clinic)
    _configure_tick(monkeypatch, clinic, CP_FILE_DISPOSAL_ENABLED="false")
    scheduler = jobs.WorkerScheduler(engine=worker)
    try:
        assert scheduler.run_tick()["cleanup"] == 0
        assert _state(clinic) == before
        assert _physical(clinic) == remaining
        assert _claim_row(clinic, export_id) is None
        # The same handler disposes the identical generation once the
        # capability is explicitly enabled on a later tick.
        _configure_tick(monkeypatch, clinic)
        assert scheduler.run_tick()["cleanup"] == 1
        assert _claim_row(clinic, export_id)[1] is True
        assert _physical(clinic) == _after_disposal(remaining, *locators)
        assert _quota_observed(clinic, patient) == (0, 0)
    finally:
        scheduler.close()


def _wire_module(status=201):
    """Reuse the B-24 controlled DNS/socket/TLS boundary for one transport."""
    import io
    import socket
    import ssl
    from types import SimpleNamespace

    written: list[bytes] = []
    connected: list[tuple] = []
    current: list[object] = []

    class _Connection:
        def settimeout(self, timeout):
            assert timeout > 0

        def connect(self, address):
            connected.append(address)

        def getpeername(self):
            return "8.8.8.8", 443

        def sendall(self, data):
            written.append(data)

        def makefile(self, mode):
            assert mode == "rb"
            return io.BytesIO(
                (f"HTTP/1.1 {status} Synthetic\r\nContent-Length: 0\r\n\r\n").encode(
                    "ascii"
                )
            )

        def close(self):
            pass

    def resolve(host, port, **kwargs):
        assert host == "push.b24.example.invalid" and port == 443
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                ("8.8.8.8", port),
            )
        ]

    def wrap_tls(context, raw, *, server_hostname):
        # The B-24 owner keeps the real default TLS context; the controlled
        # wire pins the TCP/TLS boundary exactly as in the owner suite.
        assert raw is current[-1] and server_hostname == "push.b24.example.invalid"
        return raw

    def allocate(*args):
        assert args == (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP)
        connection = _Connection()
        current.append(connection)
        return connection

    return (
        SimpleNamespace(
            AF_INET=socket.AF_INET,
            AF_INET6=socket.AF_INET6,
            SOCK_STREAM=socket.SOCK_STREAM,
            IPPROTO_TCP=socket.IPPROTO_TCP,
            getaddrinfo=resolve,
            socket=allocate,
        ),
        written,
        connected,
        wrap_tls,
        ssl.SSLContext,
    )


def _vapid_pem(tmp_path):
    pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    key_file = tmp_path / "vapid.pem"
    key_file.write_bytes(pem)
    return key_file


def _configure_push(monkeypatch, key_file, **overrides):
    env = {
        "CP_WORKER_PUSH_BATCH_LIMIT": "10",
        "CP_WORKER_PUSH_LEASE_SECONDS": "120",
        "CP_WORKER_PUSH_MAX_ATTEMPTS": "2",
        "CP_WORKER_PUSH_RETRY_SECONDS": "1",
        "CP_PUSH_VAPID_PRIVATE_KEY_FILE": str(key_file),
        "CP_PUSH_VAPID_SUBJECT": "mailto:synthetic@example.invalid",
        "CP_PUSH_TRANSPORT_TIMEOUT_SECONDS": "2",
        "CP_PUSH_TTL_SECONDS": "60",
        "CP_PUSH_VAPID_EXPIRY_SECONDS": "60",
    }
    env.update(overrides)
    for key, value in env.items():
        monkeypatch.setenv(key, value)


def _attendance_event(clinic, device):
    from test_w3_cancel_replace import book_case
    from test_w3_intake import set_intake_schedule
    from test_w4_notifications import source

    set_intake_schedule(clinic)
    appointment = book_case(clinic, waiting=True)
    event = source(clinic, appointment, "APPOINTMENT_INTAKE")
    return UUID(event.id)


def _attempt_row(clinic, device, event_id):
    with clinic.migration.connect() as conn:
        return conn.execute(
            text("""SELECT generation, outcome, payload_ceiling
                FROM public.push_attempts
                WHERE organization_id=:tenant AND event_id=:event
                    AND device_subscription_id=:device"""),
            {"tenant": clinic.tenant, "event": event_id, "device": device},
        ).first()


def test_worker_tick_sends_doctor_attendance_push_via_b24_handler(
    exports, worker, monkeypatch, tmp_path
):
    clinic = exports
    device, _material = _enroll(clinic)
    event_id = _attendance_event(clinic, device)
    _configure_tick(monkeypatch, clinic, CP_FILE_DISPOSAL_ENABLED="false")
    _configure_push(monkeypatch, _vapid_pem(tmp_path))
    wire, written, connected, wrap_tls, context_class = _wire_module()
    monkeypatch.setattr(webpush, "socket", wire)
    monkeypatch.setattr(context_class, "wrap_socket", wrap_tls)
    scheduler = jobs.WorkerScheduler(engine=worker)
    try:
        tick = scheduler.run_tick()
        assert tick["push"] == 1
        assert tick["cleanup"] == 0
        assert _attempt_row(clinic, device, event_id) == (1, "SENT", "NAME_ONLY")
        assert connected == [("8.8.8.8", 443)] and len(written) == 1
        # The committed terminal attempt leaves no due work for a later tick.
        assert scheduler.run_tick()["push"] == 0
        assert len(written) == 1
    finally:
        scheduler.close()


def test_combined_worker_tick_invokes_cleanup_and_push_owners(
    exports, worker, monkeypatch, tmp_path
):
    clinic = exports
    device, _material = _enroll(clinic)
    event_id = _attendance_event(clinic, device)
    patient, export_id, locators = _abandoned(clinic)
    before = _physical(clinic)
    _configure_tick(monkeypatch, clinic)
    _configure_push(monkeypatch, _vapid_pem(tmp_path))
    wire, written, _connected, wrap_tls, context_class = _wire_module()
    monkeypatch.setattr(webpush, "socket", wire)
    monkeypatch.setattr(context_class, "wrap_socket", wrap_tls)
    scheduler = jobs.WorkerScheduler(engine=worker)
    try:
        assert scheduler.run_tick() == {
            "notifications": 0,
            "cutoffs": 0,
            "cleanup": 1,
            "push": 1,
            "mail": None,
        }
        assert (
            _export_rows(_state(clinic), "patient_exports", export_id)[0]["state"]
            == "FAILED"
        )
        assert _physical(clinic) == _after_disposal(before, *locators)
        assert _attempt_row(clinic, device, event_id)[1] == "SENT"
        assert len(written) == 1
        assert _quota_observed(clinic, patient) == (0, 0)
    finally:
        scheduler.close()


def test_b27_discovery_denies_unauthorized_worker_logins(exports, role_engine):
    clinic = exports
    _new(clinic)
    for role in _FORBIDDEN_ROLES:
        engine = role_engine(role)
        try:
            with pytest.raises(DBAPIError) as denied, engine.begin() as conn:
                conn.execute(
                    text(
                        "SELECT * FROM public.f01_b27_cleanup_selections(NULL, NULL, 60, 10)"
                    )
                )
            assert denied.value.orig.sqlstate == "42501"
            with pytest.raises(DBAPIError) as denied_push, engine.begin() as conn:
                conn.execute(
                    text("SELECT * FROM public.f01_b27_push_selections(NULL, NULL, 10)")
                )
            assert denied_push.value.orig.sqlstate == "42501"
        finally:
            engine.dispose()
    worker_engine = role_engine("carepulse_worker")
    try:
        with worker_engine.begin() as conn:
            assert (
                conn.execute(
                    text(
                        "SELECT * FROM public.f01_b27_cleanup_selections(NULL, NULL, 60, 10)"
                    )
                ).all()
                == []
            )
            assert (
                conn.execute(
                    text("SELECT * FROM public.f01_b27_push_selections(NULL, NULL, 10)")
                ).all()
                == []
            )
    finally:
        worker_engine.dispose()


def test_b27_discovery_rejects_partial_and_out_of_bound_keys(exports, role_engine):
    clinic = exports
    export_id = _new(clinic)
    worker_engine = role_engine("carepulse_worker")
    statements = (
        (
            "SELECT * FROM public.f01_b27_cleanup_selections(:tenant, NULL, 60, 10)",
            {"tenant": export_id},
        ),
        ("SELECT * FROM public.f01_b27_cleanup_selections(NULL, NULL, 0, 10)", {}),
        ("SELECT * FROM public.f01_b27_cleanup_selections(NULL, NULL, 60, 1001)", {}),
        (
            "SELECT * FROM public.f01_b27_push_selections(:tenant, NULL, 10)",
            {"tenant": export_id},
        ),
        ("SELECT * FROM public.f01_b27_push_selections(NULL, NULL, 1001)", {}),
    )
    try:
        for statement, parameters in statements:
            with pytest.raises(DBAPIError) as rejected, worker_engine.begin() as conn:
                conn.execute(text(statement), parameters)
            assert rejected.value.orig.sqlstate == "22023"
    finally:
        worker_engine.dispose()
