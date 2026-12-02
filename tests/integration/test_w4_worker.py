"""T047: process-backed Compose worker, private socket sender, cutoff DST, and recovery."""

import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen
from uuid import UUID, uuid4

import pytest
from carepulse.config import ConfigError, _load_policy, validate_worker_readiness_config
from carepulse.health import _database_ready
from carepulse.notifications import email_sender
from carepulse.notifications.delivery_material import encrypt_delivery_token
from carepulse.notifications.evidence import (
    ClaimPolicy,
    claim_delivery_job,
    confirm_delivery_handoff_fence,
    create_delivery_job,
    record_delivery_handoff_fence,
)
from cryptography.hazmat.primitives import serialization
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_recovery import _post, _seed_owner
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_schedule import CAIRO
from test_sessions import _database
from test_w3_admission import _admit, admit_body, waiting_case
from test_w3_checkin import _new_patient, _seed_booked
from test_w3_cutoff_races import _configure, _today
from test_w3_intake import intake_clinic as intake_clinic  # noqa: PLC0414
from test_w4_notifications import cancel_source, delivery, notifications

from apps.worker import jobs
from apps.worker.status import STATUS_PATH, probe_status


def _mailbox(recipient: str) -> list[str]:
    with urlopen("http://mail:8025/api/v1/messages", timeout=6) as response:
        mailbox = json.load(response)
    return [
        message["ID"]
        for message in mailbox["messages"]
        if any(address["Address"] == recipient for address in message["To"])
    ]


def _wait_until(
    predicate, *, timeout_seconds: float = 25.0, message: str = "Condition timed out"
):
    deadline = time.monotonic() + timeout_seconds
    while True:
        value = predicate()
        if value:
            return value
        if time.monotonic() >= deadline:
            pytest.fail(message, pytrace=False)
        time.sleep(0.25)


def _notification_progress(clinic, event_id):
    # Observe only counts and constrained delivery states through the existing test role.
    with clinic.migration.connect() as conn:
        return dict(
            conn.execute(
                text("""
            WITH target AS (
                SELECT organization_id, occurred_at, id FROM public.outbox_events
                WHERE organization_id=:tenant AND id=:event
            )
            SELECT
                (SELECT count(*) FROM public.organizations WHERE state='ACTIVE') AS active_tenants,
                (SELECT count(*) FROM public.organizations WHERE state='ACTIVE'
                    AND id<:tenant) AS earlier_tenants,
                (SELECT count(*) FROM public.outbox_events e
                    LEFT JOIN public.outbox_deliveries d ON
                        (d.organization_id,d.event_id)=(e.organization_id,e.id)
                        AND d.consumer='IN_APP'
                    WHERE e.organization_id=t.organization_id
                        AND (e.occurred_at,e.id)<(t.occurred_at,t.id)
                        AND public.b23_source_supported(e.event_type)
                        AND (d.event_id IS NULL OR d.outcome IN ('CLAIMED','RETRY'))
                ) AS earlier_unsettled,
                coalesce(d.outcome,'ABSENT') AS outcome,
                d.generation, d.attempt_count, d.failure_category, d.published_count
            FROM target t LEFT JOIN public.outbox_deliveries d ON
                (d.organization_id,d.event_id)=(t.organization_id,t.id)
                AND d.consumer='IN_APP'
        """),
                {"tenant": clinic.tenant, "event": event_id},
            )
            .mappings()
            .one()
        )


def _seed_invitation_job(
    migration,
    *,
    organization_id: UUID | None = None,
    purpose: str = "FIRST_OWNER",
    state: str = "PROVISIONING",
    expires_in: timedelta = timedelta(minutes=20),
    issued_by_staff_id: UUID | None = None,
):
    if purpose == "RECEPTIONIST" and issued_by_staff_id is None:
        raise ValueError("RECEPTIONIST invitation seed requires issued_by_staff_id")
    operator, invite, job = (uuid4() for _ in range(3))
    tenant = organization_id or uuid4()
    token = secrets.token_urlsafe(32)
    recipient = f"w4worker{uuid4().hex}@example.invalid"
    public_key_path = os.environ.get("CP_DELIVERY_PUBLIC_KEY_FILE")
    configured_key_id = os.environ.get("CP_DELIVERY_KEY_ID")
    if configured_key_id and public_key_path and Path(public_key_path).is_file():
        key_id = configured_key_id
        public_pem = Path(public_key_path).read_bytes()
    else:
        key_id, private_path = (
            os.environ["CP_DELIVERY_PRIVATE_KEY_FILES"].split(",")[0].split("=", 1)
        )
        private_key = serialization.load_pem_private_key(
            Path(private_path).read_bytes(), password=None
        )
        public_pem = private_key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    with migration.begin() as connection:
        expires = connection.scalar(
            text("SELECT clock_timestamp() + :expires_in"), {"expires_in": expires_in}
        )
        org_exists = connection.scalar(
            text("SELECT 1 FROM public.organizations WHERE id = :tenant"),
            {"tenant": tenant},
        )
        if purpose == "FIRST_OWNER" or org_exists is None:
            connection.execute(
                text("""
                    INSERT INTO public.operator_identities
                        (id, credential_digest, issued_by_reference, issued_at)
                    VALUES (:operator, :digest, 'synthetic-b25-worker', clock_timestamp())
                """),
                {
                    "operator": operator,
                    "digest": hashlib.sha256(operator.bytes).hexdigest(),
                },
            )
        if org_exists is None:
            connection.execute(
                text("""
                    INSERT INTO public.organizations (id, branch, state, created_by_operator_id)
                    VALUES (:tenant, 'Synthetic B-25 worker', :state, :operator)
                """),
                {"tenant": tenant, "state": state, "operator": operator},
            )
        staff_id = None
        if purpose == "RECEPTIONIST":
            staff_id = uuid4()
            user_id = str(uuid4())
            connection.execute(
                text("""
                    INSERT INTO public."user" (id, name, email, "emailVerified", "createdAt", "updatedAt")
                    VALUES (:uid, 'Synthetic B25 Receptionist', :recipient, true, clock_timestamp(), clock_timestamp())
                """),
                {"uid": user_id, "recipient": recipient},
            )
            connection.execute(
                text("""
                    INSERT INTO public.staff_accounts
                        (id, organization_id, auth_user_id, verified_email, role, enabled, verified)
                    VALUES (:sid, :tenant, :uid, :recipient, 'RECEPTIONIST', true, true)
                """),
                {
                    "sid": staff_id,
                    "tenant": tenant,
                    "uid": user_id,
                    "recipient": recipient,
                },
            )
        connection.execute(
            text("""
                INSERT INTO public.invitations
                    (id, organization_id, staff_id, purpose, target_email, proof_digest,
                     issued_by_operator_id, issued_by_staff_id, expires_at)
                VALUES (:invite, :tenant, :staff_id, :purpose, :recipient, :digest,
                        :operator, :issued_by_staff_id, :expires)
            """),
            {
                "invite": invite,
                "tenant": tenant,
                "staff_id": staff_id,
                "purpose": purpose,
                "recipient": recipient,
                "digest": hashlib.sha256(token.encode()).hexdigest(),
                "operator": operator if purpose == "FIRST_OWNER" else None,
                "issued_by_staff_id": (
                    issued_by_staff_id if purpose == "RECEPTIONIST" else None
                ),
                "expires": expires,
            },
        )
        template = (
            "FIRST_OWNER_INVITE" if purpose == "FIRST_OWNER" else "RECEPTIONIST_INVITE"
        )
        context = {
            "job_id": str(job),
            "proof_reference": str(invite),
            "purpose": purpose,
            "tenant_id": str(tenant),
            "committed_recipient": recipient,
            "expiry_epoch_ms": str(int(expires.timestamp() * 1000)),
        }
        material = encrypt_delivery_token(token, context, key_id, public_pem)
        create_delivery_job(
            connection,
            {
                "id": job,
                "organization_id": tenant,
                "staff_id": staff_id,
                "invitation_id": invite,
                "verification_id": None,
                "recovery_operation_id": None,
                "proof_reference": str(invite),
                "purpose": purpose,
                "recipient": recipient,
                "template": template,
                "logical_key": str(invite),
                "proof_expires_at": expires,
            },
            {
                "delivery_key_id": material["key_id"],
                "ciphertext_base64url": material["ciphertext_base64url"],
            },
        )
    return tenant, invite, job, recipient, token


def _worker_subprocess_env(
    socket_path: Path,
    *,
    mail_enabled: bool = True,
    configured: bool = True,
) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(
            ("CP_SENDER_", "CP_DELIVERY_PRIVATE_", "CP_SMTP_", "CP_MAIL_BASE_")
        )
    }
    env["CP_DB_USER"] = "carepulse_worker"
    env["CP_DB_PASSWORD_FILE"] = "/run/secrets/worker_db_password"
    env["CP_FILE_ENCRYPTION_KEY_FILE"] = "/run/secrets/file_encryption_key"
    env["CP_MAIL_ENABLED"] = "true" if mail_enabled else "false"
    env["CP_SCAN_ENABLED"] = "false"
    env["CP_WORKER_MAIL_SOCKET_PATH"] = str(socket_path)
    if configured:
        env["CP_WORKER_TICK_SECONDS"] = "1"
        env["CP_WORKER_NOTIFICATION_BATCH_LIMIT"] = "16"
        env["CP_WORKER_NOTIFICATION_LEASE_SECONDS"] = "30"
        env["CP_WORKER_NOTIFICATION_MAX_ATTEMPTS"] = "3"
        env["CP_WORKER_NOTIFICATION_RETRY_SECONDS"] = "1"
        env["CP_WORKER_CUTOFF_BATCH_LIMIT"] = "16"
        env["CP_WORKER_MAIL_TIMEOUT_SECONDS"] = "2"
    else:
        for key in tuple(env):
            if key.startswith("CP_WORKER_"):
                env.pop(key)
    return env


def _expire_delivery_lease(migration, job: UUID) -> None:
    with migration.begin() as connection:
        connection.execute(
            text("ALTER TABLE public.delivery_jobs DISABLE TRIGGER delivery_jobs_guard")
        )
        connection.execute(
            text("""
                UPDATE public.delivery_jobs
                SET claimed_at = clock_timestamp() - interval '2 hours',
                    lease_expires_at = clock_timestamp() - interval '1 hour'
                WHERE id = :job AND state = 'CLAIMED'
            """),
            {"job": job},
        )
        connection.execute(
            text("ALTER TABLE public.delivery_jobs ENABLE TRIGGER delivery_jobs_guard")
        )


def _job_row(migration, job: UUID):
    with migration.connect() as connection:
        return connection.execute(
            text("""
                SELECT state, attempts, claim_generation,
                       handoff_owner, handoff_generation, last_outcome,
                       EXISTS(SELECT 1 FROM public.protected_delivery_material m
                              WHERE m.job_id = j.id) AS has_material
                FROM public.delivery_jobs j WHERE j.id = :job
            """),
            {"job": job},
        ).one()


def _cairo_today_and_yesterday() -> tuple:
    today = _today()
    return today, today - timedelta(days=1)


def _cutoff_enabled(clinic) -> bool:
    with clinic.migration.connect() as conn:
        enabled = conn.execute(
            text("""SELECT (v.payload->'no_show_cutoff'->>'enabled')::boolean
                FROM public.clinic_policy_heads h
                JOIN public.clinic_policy_versions v ON
                    (v.organization_id, v.kind, v.version) =
                    (h.organization_id, h.kind, h.current_version)
                WHERE h.organization_id=:tenant AND h.kind='SCHEDULE'"""),
            {"tenant": clinic.tenant},
        ).scalar_one()
    assert isinstance(enabled, bool)
    return enabled


def _assert_no_secrets_in_text(
    text_blob: str, extra_secrets: tuple[str, ...] = ()
) -> None:
    secret_files = (
        "/run/secrets/worker_db_password",
        "/run/secrets/sender_db_password",
        "/run/secrets/delivery_private_key",
        "/run/secrets/file_encryption_key",
    )
    for path_str in secret_files:
        path = Path(path_str)
        if path.is_file():
            secret = path.read_text(encoding="utf-8").strip()
            assert secret and secret not in text_blob
    for item in extra_secrets:
        assert item and item not in text_blob


@pytest.mark.usefixtures("disposable_ci")
def test_compose_scheduled_worker_delivers_mail_notifications_and_due_cutoffs(
    role_engine, intake_clinic
):
    compose = json.loads(Path(os.environ["CP_COMPOSE_CONFIG_PATH"]).read_text())
    worker_cfg = compose["services"]["worker"]
    sender_cfg = compose["services"]["sender"]
    assert "mail_socket" in {v.get("source") for v in worker_cfg["volumes"]}
    assert "delivery_private_key" not in {
        s["source"] for s in worker_cfg.get("secrets", ())
    }
    assert "CP_SENDER_DB_PASSWORD_FILE" not in worker_cfg["environment"]
    assert sender_cfg["command"] == ["--serve-worker"]

    # Also prove the socket is owned 0600 by UID 65532 in the shared mount.
    sock_path = Path(
        os.environ.get("CP_WORKER_MAIL_SOCKET_PATH", "/run/carepulse-mail/worker.sock")
    )
    info = os.lstat(sock_path)
    assert (info.st_mode & 0o777) == 0o600 and info.st_uid == os.geteuid()

    migration = role_engine("carepulse_migration")
    try:
        # 1. Seed a PROVISIONING first-owner job and an ACTIVE password-reset job.
        _, _, job_owner, owner_recipient, owner_token = _seed_invitation_job(migration)
        _, _, job_recp, recp_recipient, _ = _seed_invitation_job(
            migration,
            organization_id=intake_clinic.tenant,
            purpose="RECEPTIONIST",
            issued_by_staff_id=UUID(str(intake_clinic.owner.staff_id)),
        )
        # Seed B-23 notification source and multi-tenant/older-day/disabled cutoff targets.
        event_id = cancel_source(intake_clinic)
        today, yesterday = _cairo_today_and_yesterday()
        # The intake fixture already publishes a disabled cutoff; no-op activation is invalid.
        assert _cutoff_enabled(intake_clinic) is False
        due_today = UUID(
            _seed_booked(
                intake_clinic,
                UUID(_new_patient(intake_clinic, intake_clinic.owner, "Due today")),
                today,
            )["id"]
        )
        due_older = UUID(
            _seed_booked(
                intake_clinic,
                UUID(_new_patient(intake_clinic, intake_clinic.owner, "Due older")),
                yesterday,
            )["id"]
        )
        admitted_waiting = waiting_case(intake_clinic, day=today)
        exam_proj = _admit(
            intake_clinic,
            intake_clinic.owner,
            admit_body(
                intake_clinic, admitted_waiting, physical_presence_confirmed=True
            ),
        )
        exam_id = UUID(exam_proj["appointment_id"])
        waiting = waiting_case(intake_clinic, day=today)
        waiting_id = UUID(waiting["appointment_id"])
        future_day = today + timedelta(days=5)
        future_booked = UUID(
            _seed_booked(
                intake_clinic,
                UUID(_new_patient(intake_clinic, intake_clinic.owner, "Future booked")),
                future_day,
            )["id"]
        )
        # Establish protected Waiting/In Examination states before discovery can act.
        version = _configure(intake_clinic, enabled=True, clock="00:00")

        # Request-time auth recovery throttling remains enforced while worker delivers.
        with _database() as conn:
            conn.execute(
                "DELETE FROM public.auth_login_attempts WHERE dimension='source'"
            )
            reset_owner = _seed_owner(conn)
            throttle_owner = _seed_owner(conn)
        status_code, reply = _post(
            "/api/auth/reset-request", {"email": reset_owner.email}
        )
        assert status_code == 200 and reply == {"data": {"acknowledged": True}}
        with migration.connect() as conn:
            reset_job, reset_digest = conn.execute(
                text("""SELECT id, proof_reference FROM public.delivery_jobs
                    WHERE organization_id = :tenant AND recipient = :email
                      AND purpose = 'PASSWORD_RESET' ORDER BY created_at DESC LIMIT 1"""),
                {"tenant": reset_owner.clinic, "email": reset_owner.email},
            ).one()

        # Verify throttling still blocks after max configured recovery attempts
        # using a separate owner so reset_owner receives exactly one scheduled reset email.
        with _database() as conn:
            conn.execute(
                "DELETE FROM public.auth_login_attempts WHERE dimension='source'"
            )
        for _ in range(_load_policy().recovery_max_attempts):
            ok_status, _ = _post(
                "/api/auth/reset-request", {"email": throttle_owner.email}
            )
            assert ok_status == 200
        throttled_status, throttled_body = _post(
            "/api/auth/reset-request", {"email": throttle_owner.email}
        )
        assert (
            throttled_status == 429
            and throttled_body["error"]["code"] == "RATE_LIMITED"
        )

        # Wait for Compose worker + request-driven sender (no manual CLI!).
        _wait_until(
            lambda: (
                len(_mailbox(owner_recipient)) == 1
                and len(_mailbox(recp_recipient)) == 1
                and len(_mailbox(reset_owner.email)) == 1
            ),
            timeout_seconds=30.0,
            message="Compose worker/sender did not deliver scheduled mail",
        )
        with urlopen(
            f"http://mail:8025/api/v1/message/{_mailbox(owner_recipient)[0]}", timeout=6
        ) as resp:
            owner_msg = json.load(resp)
        assert owner_token in owner_msg["Text"]
        with urlopen(
            f"http://mail:8025/api/v1/message/{_mailbox(reset_owner.email)[0]}",
            timeout=6,
        ) as resp:
            reset_msg = json.load(resp)
        link = re.search(r"https?://[^\s<>]+/auth/reset#[^\s<>]+", reset_msg["Text"])
        assert link is not None
        reset_proof = parse_qs(urlsplit(link.group()).fragment)["proof"][0]
        assert hashlib.sha256(reset_proof.encode()).hexdigest() == reset_digest

        before_wait = _notification_progress(intake_clinic, event_id)
        try:
            _wait_until(
                lambda: (
                    delivery(intake_clinic, event_id) is not None
                    and delivery(intake_clinic, event_id)["outcome"] == "PUBLISHED"
                ),
                timeout_seconds=25.0,
                message="Compose worker did not publish B-23 notification",
            )
        except pytest.fail.Exception:
            print(f"Notification wait start: {before_wait}")
            print(
                f"Notification wait end: {_notification_progress(intake_clinic, event_id)}"
            )
            raise
        assert len(notifications(intake_clinic, event_id)) > 0

        def cutoffs_settled():
            with migration.connect() as conn:
                statuses = dict(
                    conn.execute(
                        text(
                            "SELECT id, status FROM public.appointments WHERE id = ANY(:ids)"
                        ),
                        {
                            "ids": [
                                due_today,
                                due_older,
                                waiting_id,
                                exam_id,
                                future_booked,
                            ]
                        },
                    ).all()
                )
            return (
                statuses
                if statuses.get(due_today) == "No-show"
                and statuses.get(due_older) == "No-show"
                else None
            )

        final_statuses = _wait_until(
            cutoffs_settled,
            timeout_seconds=25.0,
            message="Compose worker did not apply due Booked cutoffs",
        )
        assert final_statuses[waiting_id] == "Waiting"
        assert final_statuses[exam_id] == "In Examination"
        assert final_statuses[future_booked] == "Booked"
        assert _job_row(migration, job_owner)[:2] == ("SENT", 1)
        assert _job_row(migration, job_recp)[:2] == ("SENT", 1)
        assert _job_row(migration, reset_job)[:2] == ("SENT", 1)
        assert version >= 1
    finally:
        try:
            if _cutoff_enabled(intake_clinic):
                _configure(intake_clinic, enabled=False)
        finally:
            migration.dispose()


def test_subprocess_worker_restart_stop_points_and_confirmed_fence_crash(
    role_engine, tmp_path
):
    migration = role_engine("carepulse_migration")
    sender_engine = role_engine("carepulse_sender")
    sock_dir = tmp_path / "mail-sock"
    sock_dir.mkdir(mode=0o700)
    sock_path = sock_dir / "worker.sock"

    worker_log = tmp_path / "worker.log"
    sender_log = tmp_path / "sender.log"
    extra_secrets: list[str] = []

    def run_pair(predicate, *, timeout_seconds: float = 25.0):
        w_env = _worker_subprocess_env(sock_path)
        w_env["PYTHONPATH"] = "/srv/apps/api:/srv"
        s_env = dict(os.environ)
        s_env["CP_SENDER_TENANT_BATCH_LIMIT"] = "16"
        s_env["PYTHONPATH"] = "/srv/apps/api:/srv"
        sender_proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "carepulse.notifications.email_sender",
                "--serve-worker",
                "--socket-path",
                str(sock_path),
            ],
            env=s_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        worker_proc = None
        try:
            _wait_until(
                lambda: sock_path.exists(),
                timeout_seconds=10.0,
                message="Socket did not bind",
            )
            worker_proc = subprocess.Popen(
                [sys.executable, "/srv/apps/worker/main.py"],
                env=w_env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            _wait_until(
                lambda: (
                    probe_status(STATUS_PATH, "live", worker_proc.pid)
                    and probe_status(STATUS_PATH, "ready", worker_proc.pid)
                ),
                message="Fresh worker process did not become live and ready",
            )
            _wait_until(
                predicate,
                timeout_seconds=timeout_seconds,
                message="Worker/sender pair did not reach expected state",
            )
        finally:
            try:
                if worker_proc is not None:
                    worker_proc.terminate()
                    w_out, _ = worker_proc.communicate(timeout=10)
                    worker_log.write_text(
                        worker_log.read_text() + w_out if worker_log.exists() else w_out
                    )
            finally:
                sender_proc.terminate()
                s_out, _ = sender_proc.communicate(timeout=10)
                sender_log.write_text(
                    sender_log.read_text() + s_out if sender_log.exists() else s_out
                )
        return w_out, s_out

    def next_witness_tenant(after: UUID) -> UUID:
        with migration.connect() as connection:
            occupied = set(
                connection.scalars(text("SELECT id FROM public.organizations"))
            )
        candidate = UUID(int=after.int + 1)
        while candidate in occupied:
            candidate = UUID(int=candidate.int + 1)
        assert candidate > after and candidate not in occupied
        return candidate

    try:
        # 1. Stop before claim, restart -> delivers exactly once without re-sending.
        t1, _, j1, r1, tok1 = _seed_invitation_job(migration)
        extra_secrets.extend([tok1, r1])
        run_pair(
            lambda: len(_mailbox(r1)) == 1 and _job_row(migration, j1)[0] == "SENT"
        )
        assert len(_mailbox(r1)) == 1
        assert _job_row(migration, j1)[:3] == ("SENT", 1, 1)
        t1_w, _, j1_w, r1_w, tok1_w = _seed_invitation_job(
            migration, organization_id=next_witness_tenant(t1)
        )
        extra_secrets.extend([tok1_w, r1_w])
        run_pair(
            lambda: len(_mailbox(r1_w)) == 1 and _job_row(migration, j1_w)[0] == "SENT"
        )
        assert len(_mailbox(r1)) == 1

        # 2. Stop after claim (no fence yet), expire lease -> restart reclaims (gen 2) and delivers once.
        t2, _, j2, r2, tok2 = _seed_invitation_job(migration)
        extra_secrets.extend([tok2, r2])
        policy = ClaimPolicy(timedelta(seconds=30), 3)
        with sender_engine.begin() as conn:
            email_sender._tenant(conn, t2)
            assert claim_delivery_job(conn, policy, j2) is not None
        _expire_delivery_lease(migration, j2)
        run_pair(
            lambda: len(_mailbox(r2)) == 1 and _job_row(migration, j2)[0] == "SENT"
        )
        assert len(_mailbox(r2)) == 1
        assert _job_row(migration, j2)[:3] == ("SENT", 2, 2)

        # 3. Crash across ordinary handoff (confirmed pre-handoff fence), expire lease
        #    with proof still usable & retry budget remaining -> restart causes ZERO second handoff.
        t3, _, j3, r3, tok3 = _seed_invitation_job(migration)
        extra_secrets.extend([tok3, r3])
        with sender_engine.begin() as conn:
            email_sender._tenant(conn, t3)
            c3 = claim_delivery_job(conn, policy, j3)
            assert c3 is not None
        with sender_engine.begin() as conn:
            email_sender._tenant(conn, t3)
            assert record_delivery_handoff_fence(conn, c3)
        with sender_engine.begin() as conn:
            email_sender._tenant(conn, t3)
            assert confirm_delivery_handoff_fence(conn, t3, c3) is not None
        _expire_delivery_lease(migration, j3)
        t3_w, _, j3_w, r3_w, tok3_w = _seed_invitation_job(
            migration,
            organization_id=next_witness_tenant(max(t1, t1_w, t2, t3)),
        )
        assert t1 < t1_w < t3_w and t3_w > max(t2, t3)
        extra_secrets.extend([tok3_w, r3_w])
        run_pair(
            lambda: len(_mailbox(r3_w)) == 1 and _job_row(migration, j3_w)[0] == "SENT"
        )
        assert len(_mailbox(r3)) == 0
        row3 = _job_row(migration, j3)
        assert row3[0] == "CLAIMED" and row3[3:5] == (c3.owner, 1) and row3[6] is True

        # 4. Private socket refuses any caller attempt to supply tenant/job/material selectors.
        s_env = dict(os.environ)
        s_env["CP_SENDER_TENANT_BATCH_LIMIT"] = "16"
        s_env["PYTHONPATH"] = "/srv/apps/api:/srv"
        s_proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "carepulse.notifications.email_sender",
                "--serve-worker",
                "--socket-path",
                str(sock_path),
            ],
            env=s_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        try:
            _wait_until(lambda: sock_path.exists(), timeout_seconds=10.0)
            for malicious in (
                json.dumps({"op": "poll", "organization_id": str(t1)}).encode() + b"\n",
                json.dumps({"op": "poll", "job_id": str(j3)}).encode() + b"\n",
                b'{"op":"poll","material":"secret"}\n',
            ):
                client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                client.settimeout(2.0)
                with client:
                    client.connect(str(sock_path))
                    client.sendall(malicious)
                    assert json.loads(client.recv(128).decode()) == {
                        "disposition": "DENIED"
                    }
        finally:
            s_proc.terminate()
            s_out, _ = s_proc.communicate(timeout=10)
            sender_log.write_text(sender_log.read_text() + s_out)

        _assert_no_secrets_in_text(
            worker_log.read_text() + sender_log.read_text(), tuple(extra_secrets)
        )
    finally:
        shutil.rmtree(sock_dir, ignore_errors=True)
        sender_engine.dispose()
        migration.dispose()


def test_worker_policy_omission_readiness_and_metadata_authority_denials(
    role_engine, intake_clinic, tmp_path, monkeypatch
):
    sock_path = tmp_path / "missing.sock"
    # Omitted notification/cutoff env vars disable affected worker scheduling without error.
    for key in (
        "CP_WORKER_TICK_SECONDS",
        "CP_WORKER_NOTIFICATION_BATCH_LIMIT",
        "CP_WORKER_NOTIFICATION_LEASE_SECONDS",
        "CP_WORKER_NOTIFICATION_MAX_ATTEMPTS",
        "CP_WORKER_NOTIFICATION_RETRY_SECONDS",
        "CP_WORKER_CUTOFF_BATCH_LIMIT",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("CP_DB_USER", "carepulse_worker")
    monkeypatch.setenv("CP_DB_PASSWORD_FILE", "/run/secrets/worker_db_password")
    monkeypatch.setenv(
        "CP_FILE_ENCRYPTION_KEY_FILE", "/run/secrets/file_encryption_key"
    )
    monkeypatch.setenv("CP_MAIL_ENABLED", "false")
    monkeypatch.setenv("CP_WORKER_MAIL_SOCKET_PATH", str(sock_path))

    event_id = cancel_source(intake_clinic)
    today = _today()
    _configure(intake_clinic, enabled=True, clock="00:00")
    booked = UUID(
        _seed_booked(
            intake_clinic,
            UUID(_new_patient(intake_clinic, intake_clinic.owner, "Omit policy")),
            today,
        )["id"]
    )
    try:
        scheduler = jobs.WorkerScheduler()
        try:
            assert scheduler.run_tick() == {
                "notifications": 0,
                "cutoffs": 0,
                "cleanup": 0,
                "push": 0,
                "mail": None,
            }
        finally:
            scheduler.close()
        assert delivery(intake_clinic, event_id) is None

        # Invalid/missing socket with mail_enabled=true fails worker readiness closed.
        monkeypatch.setenv("CP_MAIL_ENABLED", "true")
        monkeypatch.setenv("CP_WORKER_MAIL_TIMEOUT_SECONDS", "2")
        assert _database_ready("worker") is False

        # Partial notification config fails readiness closed.
        monkeypatch.setenv("CP_MAIL_ENABLED", "false")
        monkeypatch.setenv("CP_WORKER_NOTIFICATION_BATCH_LIMIT", "10")
        with pytest.raises(ConfigError):
            validate_worker_readiness_config(jobs.load_config("worker"))
    finally:
        _configure(intake_clinic, enabled=False)

    # Actual-login authority: wrong login cannot run discovery functions or read clinical tables.
    for forbidden_role in (
        "carepulse_api",
        "carepulse_web",
        "carepulse_gate",
        "carepulse_sender",
        "carepulse_operator",
    ):
        eng = role_engine(forbidden_role)
        try:
            with pytest.raises(DBAPIError) as denied, eng.begin() as conn:
                conn.execute(
                    text(
                        "SELECT * FROM public.f01_b25_cutoff_selections(NULL, NULL, 10)"
                    )
                )
            assert denied.value.orig.sqlstate == "42501"
        finally:
            eng.dispose()
    w_eng = role_engine("carepulse_worker")
    try:
        for table in (
            "patients",
            "visits",
            "clinical_revisions",
            "delivery_jobs",
            "protected_delivery_material",
        ):
            with pytest.raises(DBAPIError) as denied, w_eng.begin() as conn:
                conn.execute(text(f"SELECT count(*) FROM public.{table}"))
            assert denied.value.orig.sqlstate == "42501"
        with pytest.raises(DBAPIError) as denied, w_eng.begin() as conn:
            conn.execute(text("SELECT * FROM public.f01_b25_sender_tenants(NULL, 10)"))
        assert denied.value.orig.sqlstate == "42501"
    finally:
        w_eng.dispose()
    with intake_clinic.migration.connect() as conn:
        assert (
            conn.scalar(
                text("SELECT status FROM public.appointments WHERE id = :id"),
                {"id": booked},
            )
            == "Booked"
        )


def test_cairo_dst_midnight_disabled_and_stale_cutoff_discovery(
    role_engine, intake_clinic, tmp_path, monkeypatch
):
    migration = intake_clinic.migration
    worker_engine = role_engine("carepulse_worker")
    try:
        # 1. Cairo DST spring-forward gap & autumn fall-back fold instants match B-20 rules.
        with migration.connect() as conn:
            gap = conn.scalar(
                text(
                    "SELECT public.b20_cutoff_instant('2026-04-24'::date, '00:30'::time)"
                )
            )
            fold = conn.scalar(
                text(
                    "SELECT public.b20_cutoff_instant('2026-10-29'::date, '23:30'::time)"
                )
            )
            assert gap == datetime(2026, 4, 23, 22, tzinfo=UTC)
            assert fold == datetime(2026, 10, 29, 21, 30, tzinfo=UTC)
            assert gap.astimezone(CAIRO).strftime("%H:%M") == "01:00"
            assert fold.astimezone(CAIRO).utcoffset() == timedelta(hours=2)

        # 2. Disabled cutoff + restart performs zero mutations even at past dates.
        assert _cutoff_enabled(intake_clinic) is False
        today, yesterday = _cairo_today_and_yesterday()
        disabled_appt = UUID(
            _seed_booked(
                intake_clinic,
                UUID(
                    _new_patient(intake_clinic, intake_clinic.owner, "Disabled cutoff")
                ),
                yesterday,
            )["id"]
        )
        monkeypatch.setenv("CP_DB_USER", "carepulse_worker")
        monkeypatch.setenv("CP_DB_PASSWORD_FILE", "/run/secrets/worker_db_password")
        monkeypatch.setenv(
            "CP_FILE_ENCRYPTION_KEY_FILE", "/run/secrets/file_encryption_key"
        )
        monkeypatch.setenv("CP_MAIL_ENABLED", "false")
        monkeypatch.setenv("CP_WORKER_CUTOFF_BATCH_LIMIT", "100")
        monkeypatch.setenv("CP_WORKER_MAIL_SOCKET_PATH", str(tmp_path / "unused.sock"))

        sched = jobs.WorkerScheduler(engine=worker_engine)
        assert all(
            tenant != intake_clinic.tenant
            for tenant, _, _ in jobs.enumerate_due_cutoffs(worker_engine, None, 100)
        )
        sched.run_tick()
        with migration.connect() as conn:
            assert (
                conn.scalar(
                    text("SELECT status FROM public.appointments WHERE id = :id"),
                    {"id": disabled_appt},
                )
                == "Booked"
            )

        # 3. Seed due older day + future + stale version across discovery restarts.
        version = _configure(intake_clinic, enabled=True, clock="00:00")
        due_older = UUID(
            _seed_booked(
                intake_clinic,
                UUID(_new_patient(intake_clinic, intake_clinic.owner, "Older due")),
                yesterday,
            )["id"]
        )
        due_future = UUID(
            _seed_booked(
                intake_clinic,
                UUID(_new_patient(intake_clinic, intake_clinic.owner, "Future")),
                today + timedelta(days=3),
            )["id"]
        )
        _configure(intake_clinic, enabled=False)
        latest_version = _configure(intake_clinic, enabled=True, clock="00:00")
        with pytest.raises(DBAPIError) as stale_version_err:
            jobs.apply_selected_cutoff(
                worker_engine, intake_clinic.tenant, yesterday, version
            )
        assert stale_version_err.value.orig.sqlstate == "23514"
        restarted = jobs.WorkerScheduler(engine=worker_engine)
        discovered = jobs.enumerate_due_cutoffs(worker_engine, None, 100)
        assert (intake_clinic.tenant, yesterday, latest_version) in discovered
        assert all(day <= today for _, day, _ in discovered)

        # Scheduled tick discovers latest version and processes due records across restart.
        assert restarted.run_tick()["cutoffs"] >= 1
        with migration.connect() as conn:
            statuses = dict(
                conn.execute(
                    text(
                        "SELECT id, status FROM public.appointments WHERE id = ANY(:ids)"
                    ),
                    {"ids": [disabled_appt, due_older, due_future]},
                ).all()
            )
        assert statuses[disabled_appt] == "No-show"
        assert statuses[due_older] == "No-show"
        assert statuses[due_future] == "Booked"
    finally:
        try:
            if _cutoff_enabled(intake_clinic):
                _configure(intake_clinic, enabled=False)
        finally:
            worker_engine.dispose()


def test_definite_smtp_failure_retries_within_bounds_and_ambiguous_ack_holds(
    role_engine, intake_clinic, monkeypatch
):
    migration = intake_clinic.migration
    sender = role_engine("carepulse_sender")
    settings = email_sender.SenderSettings(
        ClaimPolicy(timedelta(seconds=30), 2), 5, 0, sender.url
    )
    try:
        # 1. Definite NOT_SENT retries once then reaches terminal FAILED and disposes material.
        tenant_fail, _, job_fail, recipient_fail, _ = _seed_invitation_job(migration)
        monkeypatch.setattr(
            email_sender,
            "_node_call",
            lambda payload, _t: "SENT" if payload is None else "NOT_SENT",
        )
        assert email_sender.send_one_job(tenant_fail, job_fail, settings) == "READY"
        assert _job_row(migration, job_fail)[:2] == ("READY", 1)
        assert _job_row(migration, job_fail)[6] is True
        assert email_sender.send_one_job(tenant_fail, job_fail, settings) == "FAILED"
        fail_row = _job_row(migration, job_fail)
        assert fail_row[0:2] == ("FAILED", 2) and fail_row[5] == "ATTEMPTS_EXHAUSTED"
        assert fail_row[6] is False
        assert email_sender.send_one_job(tenant_fail, job_fail, settings) == "NOT_DUE"

        # 2. Ambiguous SMTP acknowledgment holds fence & material without auto-resend.
        tenant_amb, _, job_amb, recipient_amb, _ = _seed_invitation_job(migration)
        calls = []
        monkeypatch.setattr(
            email_sender,
            "_node_call",
            lambda payload, _t: (
                "SENT" if payload is None else (calls.append(1) or "AMBIGUOUS")
            ),
        )
        assert email_sender.send_one_job(tenant_amb, job_amb, settings) == "AMBIGUOUS"
        _expire_delivery_lease(migration, job_amb)
        assert email_sender.send_one_job(tenant_amb, job_amb, settings) == "NOT_DUE"
        assert len(calls) == 1
        amb_row = _job_row(migration, job_amb)
        assert amb_row[0] == "CLAIMED" and amb_row[4] == 1 and amb_row[6] is True
        assert _mailbox(recipient_fail) == [] and _mailbox(recipient_amb) == []
    finally:
        sender.dispose()
