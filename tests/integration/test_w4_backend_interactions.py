"""T072: combined B-25 process invocation of B-21 cleanup and B-24 push."""

import json
import os
import signal
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from carepulse.identity.contracts import ContractError
from carepulse.notifications import outbox, webpush
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_pricing import _fresh_receptionist_session, _owner_changes_manager
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w3_cancel_replace import book_case, cancel_body
from test_w3_cancel_replace_races import _command
from test_w3_cutoff_races import worker as worker  # noqa: PLC0414
from test_w3_intake import _today
from test_w3_intake import intake_clinic as intake_clinic  # noqa: PLC0414
from test_w3_reschedule import move_body
from test_w3_reschedule_races import move_transaction
from test_w3_visit_races import _visit_command
from test_w3_visits import admitted, detail, effects, terminal_body
from test_w4_export_races import (
    _after_disposal,
    _create,
    _export_rows,
    _grant_attempt,
    _new,
    _physical,
    _prepare,
    _quota_observed,
    _ready_evidence,
    _redeem,
    _state,
    _wait_abandoned,
)
from test_w4_exports import exports as exports  # noqa: PLC0414
from test_w4_file_races import _finalize, _ordered, _prepared_file
from test_w4_notification_races import CLAIM_SQL, assert_org_locked, watermark
from test_w4_notifications import DELIVERY_TABLES, POLICY
from test_w4_push_persistence import _attempt, _enroll, _withdraw_consent
from test_w4_worker import _assert_no_secrets_in_text, _wait_until

from apps.worker import jobs

_FORBIDDEN_ROLES = (
    "carepulse_api",
    "carepulse_web",
    "carepulse_gate",
    "carepulse_sender",
    "carepulse_operator",
)
_BASE_ENV = {
    "CP_DB_HOST": "db",
    "CP_DB_PORT": "5432",
    "CP_DB_NAME": "carepulse",
    "CP_DB_USER": "carepulse_worker",
    "CP_DB_PASSWORD_FILE": "/run/secrets/worker_db_password",
    "CP_FILE_ENCRYPTION_KEY_FILE": "/run/secrets/file_encryption_key",
    "CP_MAIL_ENABLED": "false",
    "CP_SCAN_ENABLED": "false",
    "CP_WORKER_MAIL_SOCKET_PATH": "/run/carepulse-mail/unused.sock",
    "CP_WORKER_TICK_SECONDS": "",
    "CP_WORKER_NOTIFICATION_BATCH_LIMIT": "",
    "CP_WORKER_NOTIFICATION_LEASE_SECONDS": "",
    "CP_WORKER_NOTIFICATION_MAX_ATTEMPTS": "",
    "CP_WORKER_NOTIFICATION_RETRY_SECONDS": "",
    "CP_WORKER_CUTOFF_BATCH_LIMIT": "",
}


def _assert_no_worker_candidates(worker, migration):
    with worker.connect() as connection:
        assert (
            connection.execute(
                text(
                    "SELECT * FROM public.f01_b27_cleanup_selections(NULL, NULL, 1, 1)"
                )
            ).first()
            is None
        ), "Cleanup requires a fresh report without unrelated candidates"
        assert (
            connection.execute(
                text("SELECT * FROM public.f01_b27_push_selections(NULL, NULL, 1)")
            ).first()
            is None
        ), "Push requires a fresh report without unrelated candidates"
    # Also reject outstanding generations whose leases are not yet due. READY
    # export and CLEAN attachment references are protected by their owners.
    with migration.connect() as connection:
        assert not connection.scalar(
            text("""
            SELECT EXISTS (
                SELECT 1 FROM public.attachments WHERE state NOT IN ('CLEAN','DISPOSED')
                UNION ALL
                SELECT 1 FROM public.patient_exports e WHERE e.state <> 'READY'
                    AND NOT EXISTS (
                        SELECT 1 FROM public.b21_cleanup_claims c
                        WHERE (c.organization_id,c.owner_kind,c.owner_id,c.generation)
                            = (e.organization_id,'EXPORT',e.id,e.generation)
                            AND c.completed)
            )
        """)
        ), "A previous fixture left an unsettled file generation"
        assert not connection.scalar(
            text("""
            SELECT EXISTS (SELECT 1 FROM public.push_attempts
                WHERE outcome IN ('CLAIMED','AUTHORIZED','HANDOFF','RETRY'))
        """)
        ), "A previous fixture left an unsettled push attempt"


@pytest.fixture(autouse=True)
def _no_unrelated_worker_candidates(worker, role_engine):
    """Fail closed before and after using per-test roots with global discovery."""
    migration = role_engine("carepulse_migration")
    try:
        _assert_no_worker_candidates(worker, migration)
        yield
        _assert_no_worker_candidates(worker, migration)
    finally:
        migration.dispose()


def _worker_config(clinic):
    return replace(
        clinic.config,
        db_user="carepulse_worker",
        mail_enabled=False,
        scan_enabled=False,
    )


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


def _claim_row(clinic, export_id, kind="EXPORT"):
    with clinic.migration.connect() as conn:
        return conn.execute(
            text("""SELECT claimant_id::text, completed
                FROM public.b21_cleanup_claims
                WHERE organization_id=:tenant AND owner_kind=:kind
                    AND owner_id=:id AND generation=1"""),
            {"tenant": clinic.tenant, "id": export_id, "kind": kind},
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
        tick = scheduler.run_tick(_worker_config(clinic))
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
        # A later tick finds no remaining eligible candidate: the
        # completed B-21 claim fences re-attempts at the same generation and
        # the READY artifact stays committed with its original bytes.
        assert scheduler.run_tick(_worker_config(clinic))["cleanup"] == 0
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
        assert scheduler.run_tick(_worker_config(clinic))["cleanup"] == 1
        assert scheduler.run_tick(_worker_config(clinic))["cleanup"] == 1
        for patient, _, _ in (first, second):
            assert _quota_observed(clinic, patient) == (0, 0)
        assert scheduler.run_tick(_worker_config(clinic))["cleanup"] == 0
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
        assert scheduler.run_tick(_worker_config(clinic))["cleanup"] == 0
        assert _state(clinic) == before
        assert _physical(clinic) == remaining
        assert _claim_row(clinic, export_id) is None
        # The same handler disposes the identical generation once the
        # capability is explicitly enabled on a later tick.
        _configure_tick(monkeypatch, clinic)
        assert scheduler.run_tick(_worker_config(clinic))["cleanup"] == 1
        assert _claim_row(clinic, export_id)[1] is True
        assert _physical(clinic) == _after_disposal(remaining, *locators)
        assert _quota_observed(clinic, patient) == (0, 0)
    finally:
        scheduler.close()


def _wire_module(status=201, *, handoff=None):
    """Witness complete POSTs, not individual writes to the controlled socket."""
    import io
    import socket
    import ssl
    from types import SimpleNamespace

    from py_vapid import Vapid

    requests: list[bytes] = []
    connected: list[tuple] = []
    current: list[object] = []

    class _Connection:
        def __init__(self):
            self.writes: list[bytes] = []
            self.peer = None
            self.tls_ready = False
            self.completed = False

        def settimeout(self, timeout):
            assert timeout > 0

        def connect(self, address):
            assert self.peer is None and address == ("8.8.8.8", 443)
            self.peer = address
            connected.append(address)

        def getpeername(self):
            assert self.peer is not None
            return self.peer

        def sendall(self, data):
            assert self.tls_ready and not self.completed
            self.writes.append(data)

        def makefile(self, mode):
            assert mode == "rb" and self.tls_ready and not self.completed
            head, separator, encrypted = b"".join(self.writes).partition(b"\r\n\r\n")
            assert separator and encrypted
            request_line, *header_lines = head.split(b"\r\n")
            method, target, version = request_line.split(b" ")
            assert method == b"POST" and version == b"HTTP/1.1"
            assert (
                target.startswith(b"/")
                and target[1:] == str(UUID(target[1:].decode())).encode()
            )
            headers = {}
            for line in header_lines:
                name, value = line.split(b": ", 1)
                name = name.lower()
                assert name not in headers
                headers[name] = value
            assert headers[b"host"] == b"push.b24.example.invalid"
            assert headers[b"content-length"] == str(len(encrypted)).encode()
            assert b"transfer-encoding" not in headers
            assert headers[b"content-encoding"] == b"aes128gcm"
            assert Vapid.verify(headers[b"authorization"].decode("ascii"))
            self.completed = True
            requests.append(request_line)
            if handoff is not None:
                with handoff.open("ab") as witness:
                    witness.write(b"x")
            return io.BytesIO(
                (f"HTTP/1.1 {status} Synthetic\r\nContent-Length: 0\r\n\r\n").encode(
                    "ascii"
                )
            )

        def close(self):
            assert self.completed, "Socket closed without a complete POST"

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
        assert raw.getpeername() == ("8.8.8.8", 443)
        assert not raw.tls_ready
        raw.tls_ready = True
        return raw

    def allocate(*args):
        assert args == (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP)
        connection = _Connection()
        current.append(connection)
        return connection

    def assert_complete():
        assert len(current) == len(connected) == len(requests)

    return (
        SimpleNamespace(
            AF_INET=socket.AF_INET,
            AF_INET6=socket.AF_INET6,
            SOCK_STREAM=socket.SOCK_STREAM,
            IPPROTO_TCP=socket.IPPROTO_TCP,
            getaddrinfo=resolve,
            socket=allocate,
            assert_complete=assert_complete,
        ),
        requests,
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
    return event.id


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
    wire, requests, connected, wrap_tls, context_class = _wire_module()
    monkeypatch.setattr(webpush, "socket", wire)
    monkeypatch.setattr(context_class, "wrap_socket", wrap_tls)
    scheduler = jobs.WorkerScheduler(engine=worker)
    try:
        tick = scheduler.run_tick(_worker_config(clinic))
        assert tick["push"] == 1
        assert tick["cleanup"] == 0
        assert _attempt_row(clinic, device, event_id) == (1, "SENT", "NAME_ONLY")
        wire.assert_complete()
        assert connected == [("8.8.8.8", 443)] and len(requests) == 1
        # The committed terminal attempt leaves no due work for a later tick.
        assert scheduler.run_tick(_worker_config(clinic))["push"] == 0
        wire.assert_complete()
        assert len(requests) == 1 and connected == [("8.8.8.8", 443)]
    finally:
        scheduler.close()


def test_combined_worker_tick_invokes_cleanup_and_push_owners(
    exports, monkeypatch, tmp_path
):
    clinic = exports
    device, _material = _enroll(clinic)
    event_id = _attendance_event(clinic, device)
    patient, export_id, locators = _abandoned(clinic)
    before = _physical(clinic)
    _configure_tick(monkeypatch, clinic)
    control = tmp_path / "process-witness"
    control.mkdir()
    handoff = control / "handoffs"
    _configure_push(monkeypatch, _vapid_pem(control))
    with _process_tick(handoff=handoff) as child:
        assert _finish_tick(child) == {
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
    assert handoff.read_bytes() == b"x"
    assert _quota_observed(clinic, patient) == (0, 0)


_CHILD_TICK = """
import json
import os
import signal
import sys
from pathlib import Path

from sqlalchemy import Engine, event

sys.path.insert(0, sys.argv[1])
from apps.worker import jobs
from carepulse.notifications import webpush
from test_w4_backend_interactions import _wire_module

stop_event, checkpoint_path, handoff_path = sys.argv[2:]
if stop_event:
    @event.listens_for(Engine, 'before_cursor_execute')
    def checkpoint(conn, cursor, statement, parameters, context, executemany):
        # Claim is already committed when the owner's next prepare starts.
        if 'public.f01_b24_prepare(' in statement and str(parameters['event']) == stop_event:
            Path(checkpoint_path).touch()
            os.kill(os.getpid(), signal.SIGSTOP)

if handoff_path:
    wire, _, _, wrap_tls, context_class = _wire_module(handoff=Path(handoff_path))
    webpush.socket = wire
    context_class.wrap_socket = wrap_tls

scheduler = jobs.WorkerScheduler()
try:
    tick = scheduler.run_tick()
    if handoff_path:
        wire.assert_complete()
    print(json.dumps(tick), flush=True)
finally:
    scheduler.close()
"""


@contextmanager
def _process_tick(*, stop_event="", checkpoint=None, handoff=None):
    """A separate OS process runs the actual scheduler with its own worker login."""
    with subprocess.Popen(
        [
            sys.executable,
            "-c",
            _CHILD_TICK,
            str(Path(__file__).resolve().parent),
            str(stop_event),
            str(checkpoint or ""),
            str(handoff or ""),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    ) as child:
        try:
            yield child
        finally:
            if child.poll() is None:
                child.kill()
            output, _ = child.communicate(timeout=10)
            _assert_no_secrets_in_text(output)


def _finish_tick(child):
    output, _ = child.communicate(timeout=25)
    _assert_no_secrets_in_text(output)
    assert child.returncode == 0, output
    return json.loads(output.splitlines()[-1])


def _cleanup_lease_expired(clinic, kind, owner_id):
    with clinic.migration.connect() as observer:
        return observer.scalar(
            text("""SELECT lease_expires_at <= clock_timestamp()
                FROM public.b21_cleanup_claims WHERE organization_id=:tenant
                    AND owner_kind=:kind AND owner_id=:id AND generation=1"""),
            {"tenant": clinic.tenant, "kind": kind, "id": owner_id},
        )


def _attachment_state(clinic, attachment):
    with clinic.migration.connect() as observer:
        return observer.execute(
            text("""SELECT state, generation FROM public.attachments
                WHERE organization_id=:tenant AND id=:id"""),
            {"tenant": clinic.tenant, "id": attachment},
        ).one()


def _abandoned_attachment(clinic):
    attachment, _, _ = _prepared_file(
        clinic, clinic.owner, _new(clinic), lease_seconds=5
    )
    clinic.file_settings = replace(clinic.file_settings, scan_timeout_seconds=1)
    with clinic.migration.connect() as observer:
        locators = observer.scalars(
            text("""SELECT relative_locator FROM public.staging_attempts
                WHERE organization_id=:tenant AND attachment_id=:id
                    AND generation=1 AND state <> 'DISPOSED'"""),
            {"tenant": clinic.tenant, "id": attachment},
        ).all()

        def eligible():
            return observer.scalar(
                text("""SELECT NOT EXISTS (
                    SELECT 1 FROM public.staging_attempts WHERE attachment_id=:id
                    AND (lease_expires_at > clock_timestamp()
                        OR created_at + interval '5 seconds' > clock_timestamp()))"""),
                {"id": attachment},
            )

        _wait_until(eligible, message="Attachment cleanup eligibility did not settle")
    assert locators
    return attachment, locators


@pytest.mark.parametrize("kind", ["EXPORT", "ATTACHMENT"])
def test_process_cleanup_resumes_durable_claim_and_preserves_committed(
    exports, monkeypatch, kind
):
    # The real private-storage directory lock blocks the child after DB claim
    # and before its first physical deletion; killing the child loses memory.
    import fcntl

    clinic = exports
    ready, _, _, _ = _create(clinic, clinic.owner, _new(clinic))
    clean_id, prepared, key = _prepared_file(clinic, clinic.owner, _new(clinic))
    assert _finalize(clinic, clinic.owner, clean_id, prepared, key)["state"] == "CLEAN"
    if kind == "EXPORT":
        patient, owner_id, locators = _abandoned(clinic)
        reserved = _quota_observed(clinic, patient)
        assert reserved[0] == 2 and reserved[1] > 0
    else:
        owner_id, locators = _abandoned_attachment(clinic)
        assert _attachment_state(clinic, owner_id) == ("SCANNING", 1)
    before = _physical(clinic)
    _configure_tick(monkeypatch, clinic)
    directory = os.open(clinic.file_settings.root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        with _process_tick() as child:
            claim = _wait_until(
                lambda: _claim_row(clinic, owner_id, kind),
                message="Child did not durably claim the cleanup generation",
            )
            assert not claim[1] and child.poll() is None
            assert _physical(clinic) == before
            if kind == "EXPORT":
                assert _quota_observed(clinic, patient) == reserved
            else:
                assert _attachment_state(clinic, owner_id) == ("CLEANUP_CLAIMED", 1)
            child.kill()
            assert child.wait(timeout=10) == -signal.SIGKILL
    finally:
        os.close(directory)
    assert _claim_row(clinic, owner_id, kind) == claim
    assert _physical(clinic) == before
    _wait_until(lambda: _cleanup_lease_expired(clinic, kind, owner_id))
    with _process_tick() as restarted:
        assert _finish_tick(restarted)["cleanup"] == 1
    assert _claim_row(clinic, owner_id, kind) == (claim[0], True)
    assert _physical(clinic) == _after_disposal(before, *locators)
    if kind == "EXPORT":
        assert _quota_observed(clinic, patient) == (0, 0)
        assert (
            _export_rows(_state(clinic), "patient_exports", owner_id)[0]["state"]
            == "FAILED"
        )
    else:
        assert _attachment_state(clinic, owner_id) == ("DISPOSED", 1)
    _ready_evidence(_state(clinic), ready)
    assert _attachment_state(clinic, clean_id) == ("CLEAN", 1)
    after = _physical(clinic)
    with _process_tick() as restarted:
        assert _finish_tick(restarted)["cleanup"] == 0
    assert _physical(clinic) == after


@pytest.mark.parametrize("withdrawal", [False, True], ids=["live", "revoked"])
def test_process_push_claim_restart_and_live_consent(
    exports, monkeypatch, tmp_path, withdrawal
):
    clinic = exports
    device, _material = _enroll(clinic)
    event_id = _attendance_event(clinic, device)
    target = webpush.PushTarget(clinic.tenant, event_id, device)
    control = tmp_path / "process-witness"
    control.mkdir()
    checkpoint, handoff = control / "claimed", control / "handoffs"
    _configure_tick(monkeypatch, clinic, CP_FILE_DISPOSAL_ENABLED="false")
    _configure_push(
        monkeypatch,
        _vapid_pem(control),
        CP_WORKER_PUSH_LEASE_SECONDS="120" if withdrawal else "2",
    )
    with _process_tick(
        stop_event=event_id, checkpoint=checkpoint, handoff=handoff
    ) as child:
        _wait_until(
            checkpoint.exists, message="Child did not reach committed push claim"
        )
        _wait_until(
            lambda: "State:\tT" in Path(f"/proc/{child.pid}/status").read_text(),
            message="Child did not stop at the push checkpoint",
        )
        claimed = _attempt(clinic, target)
        assert claimed["outcome"] == "CLAIMED" and claimed["generation"] == 1
        assert not handoff.exists() and child.poll() is None
        if withdrawal:
            _withdraw_consent(clinic, device, name_only=False)
            os.kill(child.pid, signal.SIGCONT)
            _finish_tick(child)
            assert _attempt(clinic, target)["outcome"] == "SUPPRESSED"
        else:
            child.kill()
            assert child.wait(timeout=10) == -signal.SIGKILL
    if not withdrawal:
        with clinic.migration.connect() as observer:
            _wait_until(
                lambda: observer.scalar(
                    text("""SELECT lease_expires_at <= clock_timestamp()
                        FROM public.push_attempts WHERE organization_id=:tenant
                            AND event_id=:event AND device_subscription_id=:device"""),
                    {"tenant": clinic.tenant, "event": event_id, "device": device},
                )
            )
    with _process_tick(handoff=handoff) as restarted:
        _finish_tick(restarted)
    current = _attempt(clinic, target)
    if withdrawal:
        assert current["outcome"] == "SUPPRESSED" and current["generation"] == 1
        assert not handoff.exists()
    else:
        assert current["outcome"] == "SENT" and current["generation"] == 2
        assert current["attempt_count"] == 2 and handoff.read_bytes() == b"x"
        assert current["claimant_id"] != claimed["claimant_id"]
    with _process_tick(handoff=handoff) as restarted:
        _finish_tick(restarted)
    assert _attempt(clinic, target) == current
    assert not handoff.exists() if withdrawal else handoff.read_bytes() == b"x"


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


def test_fresh_receptionist_manifest_after_manager_withdrawal(exports):
    clinic = exports
    _owner_changes_manager(clinic, True, 0)
    actor = _fresh_receptionist_session(clinic, 1)
    patient = _new(clinic)
    ready, _, _, _ = _create(clinic, actor, patient)
    export_id = UUID(ready["export_id"])
    bearer, attempt = _grant_attempt(clinic, actor, export_id, "manifest")
    _owner_changes_manager(clinic, False, 1)
    fresh = _fresh_receptionist_session(clinic, 2)
    before, physical = _state(clinic), _physical(clinic)
    for session in (actor, fresh):
        with pytest.raises(ContractError):
            _redeem(clinic, session, export_id, "manifest", bearer, attempt)
        assert _state(clinic) == before and _physical(clinic) == physical
    new_bearer, new_attempt = _grant_attempt(clinic, fresh, export_id, "manifest")
    result = _redeem(clinic, fresh, export_id, "manifest", new_bearer, new_attempt)
    assert json.loads(result.content)["patient_id"] == str(patient)
    after = _state(clinic)
    _ready_evidence(after, ready)
    assert sorted(
        row["state"] for row in _export_rows(after, "download_grants", export_id)
    ) == ["CONSUMED", "ISSUED"]


@pytest.mark.parametrize("case", ["waiting", "examination", "reschedule"])
def test_review_rollback_blocks_concurrent_notification_claim(
    intake_clinic, worker, case
):
    clinic = intake_clinic
    if case == "examination":
        visit = admitted(clinic)
        transaction = _visit_command(
            clinic,
            clinic.owner,
            visit,
            "cancel",
            terminal_body(detail(clinic, visit), cancel=True),
            str(uuid4()),
        )
        checkpoint_sql = "SELECT public.f01_b16_mutate("
    else:
        target = UUID(book_case(clinic, waiting=case == "waiting"))
        if case == "reschedule":
            transaction = move_transaction(
                clinic,
                clinic.owner,
                target,
                move_body(clinic, str(target), _today() + timedelta(days=1)),
                str(uuid4()),
            )
            checkpoint_sql = "SELECT public.f01_b18_apply("
        else:
            transaction = _command(
                clinic, clinic.owner, target, cancel_body(clinic, target), str(uuid4())
            )
            checkpoint_sql = "SELECT public.f01_b17_finish("

    # Drain earlier setup sources so a successful claim can only be the new review.
    for _ in range(len(effects(clinic)["outbox_events"]) + 1):
        if outbox.dispatch_one(worker, clinic.tenant, POLICY) is None:
            break
    else:
        pytest.fail("Setup notification sources did not settle")

    def delivery_state(observer):
        return {
            table: observer.scalars(
                text(
                    f"SELECT to_jsonb(r) FROM public.{table} r WHERE organization_id=:tenant ORDER BY to_jsonb(r)::text"
                ),
                {"tenant": clinic.tenant},
            ).all()
            for table in DELIVERY_TABLES
        }

    before = effects(clinic)
    with clinic.migration.connect() as observer:
        before_delivery = delivery_state(observer)
        before_watermark = watermark(clinic, observer)

    def rollback():
        with transaction as (conn, execute):
            assert execute() is not None
            conn.rollback()

    def checkpoint(observer):
        assert_org_locked(clinic, observer)
        assert effects(clinic) == before
        assert delivery_state(observer) == before_delivery
        assert watermark(clinic, observer) == before_watermark

    _, acquired = _ordered(
        clinic,
        rollback,
        lambda: outbox.claim_delivery(worker, clinic.tenant, POLICY),
        checkpoint_sql,
        checkpoint,
        waiter_engine=worker,
        waiter_sql=CLAIM_SQL,
    )
    assert acquired.result() is None
    assert effects(clinic) == before
    with clinic.migration.connect() as observer:
        assert delivery_state(observer) == before_delivery
        assert watermark(clinic, observer) == before_watermark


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
