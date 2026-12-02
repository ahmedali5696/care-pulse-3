"""T048: PostgreSQL claim/reclaim, pre-handoff fence, recovery, and cutoff races."""

import hashlib
import secrets
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
from threading import Event
from uuid import UUID, uuid4

import pytest
from carepulse.appointments.cutoff import apply_selected_cutoff
from carepulse.identity.contracts import ContractError
from carepulse.notifications import email_sender, outbox
from carepulse.notifications.delivery_material import encrypt_delivery_token
from carepulse.notifications.evidence import (
    ClaimPolicy,
    JobOutcome,
    claim_delivery_job,
    confirm_delivery_handoff_fence,
    create_delivery_job,
    finish_delivery_job,
    reconcile_delivery_handoff,
    record_delivery_handoff_fence,
)
from carepulse.queue.contracts import CheckInAppointment
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from postgres_locks import wait_for_postgres_lock
from psycopg import Error as PostgresError
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_followups import followup_clinic as followup_clinic  # noqa: PLC0414
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w3_checkin_races import _checkin
from test_w3_cutoff_races import _apply, _configure, _race
from test_w3_cutoff_races import worker as worker  # noqa: PLC0414
from test_w3_intake import intake_clinic as intake_clinic  # noqa: PLC0414
from test_w3_reconciliation import historical_claim
from test_w3_visits import effects
from test_w4_notifications import POLICY, cancel_source, delivery, notifications

from apps.worker.jobs import enumerate_due_cutoffs


def _public_pem() -> bytes:
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    return key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )


def _sender_settings(role_engine):
    sender = role_engine("carepulse_sender")
    return sender, email_sender.SenderSettings(
        ClaimPolicy(timedelta(seconds=30), 3),
        5,
        2,
        sender.url,
    )


def _seed_invitation_job(migration, *, expires_in=timedelta(minutes=20)):
    tenant, operator, invite, job = (uuid4() for _ in range(4))
    token = secrets.token_urlsafe(32)
    recipient = f"mail{uuid4().hex}@example.invalid"
    with migration.begin() as connection:
        expires = connection.scalar(
            text("SELECT clock_timestamp() + :expires_in"), {"expires_in": expires_in}
        )
        connection.execute(
            text("""
                INSERT INTO public.operator_identities
                    (id, credential_digest, issued_by_reference, issued_at)
                VALUES (:operator, :digest, 'synthetic-b25-race', clock_timestamp())
            """),
            {
                "operator": operator,
                "digest": hashlib.sha256(operator.bytes).hexdigest(),
            },
        )
        connection.execute(
            text("""
                INSERT INTO public.organizations (id, branch, created_by_operator_id)
                VALUES (:tenant, 'Synthetic B-25 race', :operator)
            """),
            {"tenant": tenant, "operator": operator},
        )
        connection.execute(
            text("""
                INSERT INTO public.invitations
                    (id, organization_id, purpose, target_email, proof_digest,
                     issued_by_operator_id, expires_at)
                VALUES (:invite, :tenant, 'FIRST_OWNER', :recipient,
                        :digest, :operator, :expires)
            """),
            {
                "invite": invite,
                "tenant": tenant,
                "recipient": recipient,
                "digest": hashlib.sha256(token.encode()).hexdigest(),
                "operator": operator,
                "expires": expires,
            },
        )
        context = {
            "job_id": str(job),
            "proof_reference": str(invite),
            "purpose": "FIRST_OWNER",
            "tenant_id": str(tenant),
            "committed_recipient": recipient,
            "expiry_epoch_ms": str(int(expires.timestamp() * 1000)),
        }
        material = encrypt_delivery_token(
            token, context, "synthetic-race-v1", _public_pem()
        )
        create_delivery_job(
            connection,
            {
                "id": job,
                "organization_id": tenant,
                "staff_id": None,
                "invitation_id": invite,
                "verification_id": None,
                "recovery_operation_id": None,
                "proof_reference": str(invite),
                "purpose": "FIRST_OWNER",
                "recipient": recipient,
                "template": "FIRST_OWNER_INVITE",
                "logical_key": str(invite),
                "proof_expires_at": expires,
            },
            {
                "delivery_key_id": material["key_id"],
                "ciphertext_base64url": material["ciphertext_base64url"],
            },
        )
    return tenant, invite, job


def _expire_job_lease(migration, job: UUID) -> None:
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


def _expire_outbox_lease(migration, organization_id: UUID, event_id: UUID) -> None:
    with migration.begin() as connection:
        connection.execute(
            text("""
                UPDATE public.outbox_deliveries
                SET lease_expires_at = clock_timestamp() - interval '1 hour'
                WHERE organization_id = :tenant AND event_id = :event AND consumer = 'IN_APP'
            """),
            {"tenant": organization_id, "event": event_id},
        )


def _job_snapshot(migration, job: UUID):
    with migration.connect() as connection:
        return connection.execute(
            text("""
                SELECT state, attempts, claim_generation, claim_owner,
                       handoff_owner, handoff_generation, last_outcome,
                       EXISTS(SELECT 1 FROM public.protected_delivery_material m
                              WHERE m.job_id = j.id) AS has_material
                FROM public.delivery_jobs j WHERE j.id = :job
            """),
            {"job": job},
        ).one()


def _hold_and_observe_worker_lock(
    migration, worker, statement_marker: str, holder_fn, waiter_fn, snapshot
):
    holder_pid = None
    waiter_pid = []
    waiting = Event()
    before = snapshot()

    def observe(connection, _cursor, statement, _params, _context, _many):
        if statement_marker in statement:
            waiter_pid.append(connection.connection.driver_connection.info.backend_pid)
            waiting.set()

    with ThreadPoolExecutor(max_workers=1) as pool:
        with worker.begin() as holder_conn:
            holder_pid = holder_conn.scalar(text("SELECT pg_backend_pid()"))
            holder_result = holder_fn(holder_conn)
            event.listen(worker, "before_cursor_execute", observe)
            try:
                waiter_future = pool.submit(waiter_fn)
                assert waiting.wait(timeout=15)
                assert waiter_pid[0] != holder_pid
                with migration.connect() as observer:
                    wait_for_postgres_lock(observer, waiter_pid[0], holder_pid)
                assert snapshot() == before
            finally:
                event.remove(worker, "before_cursor_execute", observe)
        return holder_result, waiter_future.result(timeout=15)


def test_active_lease_denies_reclaim_for_worker_and_sender(
    intake_clinic, worker, role_engine
):
    clinic = intake_clinic
    event_id = cancel_source(clinic)
    claim = outbox.claim_delivery(worker, clinic.tenant, POLICY, event_id)
    assert claim is not None and claim.generation == 1
    assert outbox.claim_delivery(worker, clinic.tenant, POLICY, event_id) is None

    sender, settings = _sender_settings(role_engine)
    try:
        tenant, _, job = _seed_invitation_job(clinic.migration)
        with sender.begin() as conn:
            email_sender._tenant(conn, tenant)
            first = claim_delivery_job(conn, settings.policy, job)
            assert first is not None and first.generation == 1
        before = _job_snapshot(clinic.migration, job)
        with sender.begin() as conn:
            email_sender._tenant(conn, tenant)
            assert claim_delivery_job(conn, settings.policy, job) is None
            assert claim_delivery_job(conn, settings.policy, None) is None
        assert _job_snapshot(clinic.migration, job) == before
    finally:
        sender.dispose()


def test_finish_first_blocks_or_skips_competing_reclaim(
    intake_clinic, worker, role_engine
):
    clinic = intake_clinic
    event_id = cancel_source(clinic)
    claim = outbox.claim_delivery(worker, clinic.tenant, POLICY, event_id)
    assert claim is not None

    def hold_finish(conn):
        res = conn.scalar(
            text(
                "SELECT public.f01_b23_publish(:tenant,:event,:consumer,:claimant,:generation)"
            ),
            claim.selectors(),
        )
        assert res["outcome"] == "PUBLISHED"
        return res

    published, reclaim_res = _hold_and_observe_worker_lock(
        clinic.migration,
        worker,
        "SELECT public.f01_b23_claim(",
        hold_finish,
        lambda: outbox.claim_delivery(worker, clinic.tenant, POLICY, event_id),
        lambda: (delivery(clinic, event_id), notifications(clinic, event_id)),
    )
    assert reclaim_res is None
    assert delivery(clinic, event_id)["outcome"] == "PUBLISHED"
    assert len(notifications(clinic, event_id)) == published["published_count"] > 0
    settled = (delivery(clinic, event_id), notifications(clinic, event_id))
    assert outbox.claim_delivery(worker, clinic.tenant, POLICY, event_id) is None
    assert (delivery(clinic, event_id), notifications(clinic, event_id)) == settled

    sender, settings = _sender_settings(role_engine)
    try:
        tenant, _, job = _seed_invitation_job(clinic.migration)
        with sender.begin() as conn:
            email_sender._tenant(conn, tenant)
            sender_claim = claim_delivery_job(
                conn, ClaimPolicy(timedelta(seconds=3), 3), job
            )
            assert sender_claim is not None
        before = _job_snapshot(clinic.migration, job)

        s_ready, s_release = Event(), Event()

        def finish_sender():
            with sender.begin() as conn:
                email_sender._tenant(conn, tenant)
                assert finish_delivery_job(
                    conn, sender_claim, JobOutcome("SENT", detail="SMTP_ACCEPTED")
                )
                s_ready.set()
                assert s_release.wait(10)

        with ThreadPoolExecutor(max_workers=1) as pool:
            f_sender = pool.submit(finish_sender)
            try:
                assert s_ready.wait(10)
                # The committed candidate must actually be due while the uncommitted finish holds its lock.
                with clinic.migration.connect() as observer:
                    observer.execute(
                        text("SELECT pg_sleep_until(:deadline)"),
                        {"deadline": sender_claim.lease_expires_at},
                    )
                    assert observer.scalar(
                        text("SELECT clock_timestamp() >= :deadline"),
                        {"deadline": sender_claim.lease_expires_at},
                    )
                with sender.begin() as conn:
                    email_sender._tenant(conn, tenant)
                    assert claim_delivery_job(conn, settings.policy, job) is None
                    assert claim_delivery_job(conn, settings.policy, None) is None
                assert _job_snapshot(clinic.migration, job) == before
            finally:
                s_release.set()
            f_sender.result()
        with sender.begin() as conn:
            email_sender._tenant(conn, tenant)
            assert claim_delivery_job(conn, settings.policy, job) is None
            assert claim_delivery_job(conn, settings.policy, None) is None
            assert not finish_delivery_job(
                conn, sender_claim, JobOutcome("SENT", detail="STALE")
            )
        assert _job_snapshot(clinic.migration, job)[:3] == ("SENT", 1, 1)
        assert _job_snapshot(clinic.migration, job)[3:] == (
            None,
            None,
            None,
            "SMTP_ACCEPTED",
            False,
        )
    finally:
        sender.dispose()


def test_reclaim_first_fences_stale_finish_and_retry(
    intake_clinic, worker, role_engine
):
    clinic = intake_clinic
    event_id = cancel_source(clinic)
    stale = outbox.claim_delivery(worker, clinic.tenant, POLICY, event_id)
    assert stale is not None
    _expire_outbox_lease(clinic.migration, clinic.tenant, event_id)

    def hold_reclaim(conn):
        raw = conn.scalar(
            text(
                "SELECT public.f01_b23_claim(:tenant,:event,:consumer,:claimant,:lease,:attempts)"
            ),
            {
                "tenant": clinic.tenant,
                "event": event_id,
                "consumer": "IN_APP",
                "claimant": uuid4(),
                "lease": POLICY.lease_seconds,
                "attempts": POLICY.max_attempts,
            },
        )
        return outbox.DeliveryClaim.from_projection(raw)

    def run_stale_finish():
        with pytest.raises(DBAPIError) as denied:
            outbox.publish_delivery(worker, stale)
        return denied.value.orig.sqlstate

    reclaimed_claim, sqlstate = _hold_and_observe_worker_lock(
        clinic.migration,
        worker,
        "SELECT public.f01_b23_publish(",
        hold_reclaim,
        run_stale_finish,
        lambda: (delivery(clinic, event_id), notifications(clinic, event_id)),
    )
    assert sqlstate == "42501"
    reclaimed = delivery(clinic, event_id)
    assert reclaimed["generation"] == reclaimed["attempt_count"] == 2
    assert (
        reclaimed["claimant_id"]
        == reclaimed["attempt_reference"]
        == str(reclaimed_claim.claimant_id)
    )
    assert reclaimed["outcome"] == "CLAIMED"
    assert notifications(clinic, event_id) == []
    with pytest.raises(DBAPIError) as denied:
        outbox.fail_delivery(worker, stale, POLICY, "PUBLICATION_FAILED")
    assert denied.value.orig.sqlstate == "42501"
    assert delivery(clinic, event_id) == reclaimed
    assert notifications(clinic, event_id) == []
    published = outbox.publish_delivery(worker, reclaimed_claim)
    assert published["outcome"] == "PUBLISHED" and published["generation"] == 2

    sender, settings = _sender_settings(role_engine)
    try:
        tenant, _, job = _seed_invitation_job(clinic.migration)
        with sender.begin() as conn:
            email_sender._tenant(conn, tenant)
            old_claim = claim_delivery_job(conn, settings.policy, job)
            assert old_claim is not None
        _expire_job_lease(clinic.migration, job)
        before = _job_snapshot(clinic.migration, job)

        s_ready, s_release = Event(), Event()
        new_claim = [None]

        def reclaim_sender():
            with sender.begin() as conn:
                email_sender._tenant(conn, tenant)
                new_claim[0] = claim_delivery_job(conn, settings.policy, job)
                assert new_claim[0] is not None and new_claim[0].generation == 2
                s_ready.set()
                assert s_release.wait(10)

        with ThreadPoolExecutor(max_workers=1) as pool:
            f_rec = pool.submit(reclaim_sender)
            try:
                assert s_ready.wait(10)
                with sender.begin() as conn:
                    email_sender._tenant(conn, tenant)
                    # SKIP LOCKED observes no work while generation 2 holds the candidate lock.
                    assert not finish_delivery_job(
                        conn, old_claim, JobOutcome("SENT", detail="STALE")
                    )
                assert _job_snapshot(clinic.migration, job) == before
            finally:
                s_release.set()
            f_rec.result()

        reclaimed = _job_snapshot(clinic.migration, job)
        assert reclaimed[:3] == ("CLAIMED", 2, 2)
        assert reclaimed[3:] == (new_claim[0].owner, None, None, None, True)
        for stale_outcome in (
            JobOutcome("SENT", detail="STALE"),
            JobOutcome("FAILED", detail="STALE"),
            JobOutcome("READY", not_before=old_claim.lease_expires_at, detail="STALE"),
        ):
            with sender.begin() as conn:
                email_sender._tenant(conn, tenant)
                assert not finish_delivery_job(conn, old_claim, stale_outcome)
            assert _job_snapshot(clinic.migration, job) == reclaimed
        with sender.begin() as conn:
            email_sender._tenant(conn, tenant)
            assert finish_delivery_job(
                conn, new_claim[0], JobOutcome("SENT", detail="SMTP_ACCEPTED")
            )
        assert _job_snapshot(clinic.migration, job)[:3] == ("SENT", 2, 2)
        assert _job_snapshot(clinic.migration, job)[3:] == (
            None,
            None,
            None,
            "SMTP_ACCEPTED",
            False,
        )
    finally:
        sender.dispose()


def test_failed_and_lost_db_commit_reconciles_to_one_effect(
    intake_clinic, worker, role_engine, monkeypatch
):
    clinic = intake_clinic
    event_id = cancel_source(clinic)
    claim = outbox.claim_delivery(worker, clinic.tenant, POLICY, event_id)
    assert claim is not None
    with worker.begin() as conn:
        result = conn.scalar(
            text(
                "SELECT public.f01_b23_publish(:tenant,:event,:consumer,:claimant,:generation)"
            ),
            claim.selectors(),
        )
        assert result["outcome"] == "PUBLISHED"
        conn.rollback()
    rolled_back = outbox.reconcile_delivery(worker, claim)
    assert rolled_back["outcome"] == "CLAIMED"
    assert rolled_back["generation"] == claim.generation
    assert rolled_back["attempt_reference"] == str(claim.claimant_id)
    assert notifications(clinic, event_id) == []
    settled = outbox.publish_delivery(worker, claim)
    assert settled["outcome"] == "PUBLISHED"
    reconciled = outbox.reconcile_delivery(worker, claim)
    assert (
        reconciled["outcome"] == "PUBLISHED"
        and len(notifications(clinic, event_id)) == 1
    )

    sender, settings = _sender_settings(role_engine)
    try:
        tenant, _, job = _seed_invitation_job(clinic.migration)
        with sender.begin() as conn:
            email_sender._tenant(conn, tenant)
            rolled = claim_delivery_job(conn, settings.policy, job)
            assert rolled is not None
            assert record_delivery_handoff_fence(conn, rolled)
            assert finish_delivery_job(
                conn, rolled, JobOutcome("SENT", detail="ROLLED_BACK")
            )
            conn.rollback()
        assert _job_snapshot(clinic.migration, job)[:3] == ("READY", 0, 0)

        transports = []
        monkeypatch.setattr(
            email_sender,
            "_node_call",
            lambda payload, _t: (
                "SENT" if payload is None else (transports.append(payload) or "SENT")
            ),
        )
        original_finish = email_sender.finish_delivery_job

        def commit_then_drop_ack(connection, finished_claim, outcome):
            assert original_finish(connection, finished_claim, outcome)
            connection.commit()
            err = PostgresError("lost ack after commit")
            err._sqlstate = "08006"  # type: ignore[attr-defined]
            raise DBAPIError("COMMIT", {}, err)

        monkeypatch.setattr(email_sender, "finish_delivery_job", commit_then_drop_ack)
        assert email_sender.send_one_job(tenant, job, settings) == "SENT"
        assert len(transports) == 1
        snap = _job_snapshot(clinic.migration, job)
        assert snap[:3] == ("SENT", 1, 1)
        assert snap[4:6] == (None, None)
        assert snap[7] is False
    finally:
        sender.dispose()


def test_ordinary_pre_handoff_fence_and_unknown_smtp_ack_block_reclaim_past_lease(
    intake_clinic, role_engine, monkeypatch
):
    sender, settings = _sender_settings(role_engine)
    try:
        # 1. Unknown fence commit prevents any external transport call.
        tenant_u, _, job_u = _seed_invitation_job(intake_clinic.migration)
        handoffs_u = []

        def broken_fence(connection, claim):
            assert record_delivery_handoff_fence(connection, claim)
            connection.commit()
            err = PostgresError("unknown fence commit")
            err._sqlstate = "08006"  # type: ignore[attr-defined]
            raise DBAPIError("UPDATE", {}, err)

        monkeypatch.setattr(
            email_sender,
            "_node_call",
            lambda payload, _t: (
                "SENT" if payload is None else (handoffs_u.append(1) or "SENT")
            ),
        )
        monkeypatch.setattr(email_sender, "record_delivery_handoff_fence", broken_fence)
        with pytest.raises(DBAPIError):
            email_sender.send_one_job(tenant_u, job_u, settings)
        assert handoffs_u == []
        unknown = _job_snapshot(intake_clinic.migration, job_u)
        assert unknown[:3] == ("CLAIMED", 1, 1)
        assert unknown[3] == unknown[4] and unknown[3] is not None
        assert unknown[5:] == (1, None, True)
        _expire_job_lease(intake_clinic.migration, job_u)
        assert email_sender.send_one_job(tenant_u, job_u, settings) == "NOT_DUE"
        assert email_sender.send_one_job(tenant_u, None, settings) == "NOT_DUE"
        assert handoffs_u == []
        assert _job_snapshot(intake_clinic.migration, job_u) == unknown
        monkeypatch.undo()

        # 2. Ambiguous SMTP acknowledgment and confirmed-fence crash past lease expiry
        #    block BOTH exact-job and tenant-poll reclaim with zero second handoffs.
        for scenario in ("ambiguous_ack", "crash_across_handoff"):
            tenant, _, job = _seed_invitation_job(intake_clinic.migration)
            calls = []
            monkeypatch.setattr(
                email_sender,
                "_node_call",
                lambda payload, _t, s=scenario, c=calls: (
                    "SENT"
                    if payload is None
                    else (
                        c.append(1) or ("AMBIGUOUS" if s == "ambiguous_ack" else "SENT")
                    )
                ),
            )
            if scenario == "ambiguous_ack":
                assert email_sender.send_one_job(tenant, job, settings) == "AMBIGUOUS"
                assert len(calls) == 1
                with sender.begin() as conn:
                    email_sender._tenant(conn, tenant)
                    row = conn.execute(
                        text(
                            "SELECT claim_owner, claim_generation, lease_expires_at FROM public.delivery_jobs WHERE id = :job"
                        ),
                        {"job": job},
                    ).one()
                claim = email_sender.ClaimedJob(job, row[0], row[1], row[2])
            else:
                with sender.begin() as conn:
                    email_sender._tenant(conn, tenant)
                    claim = claim_delivery_job(conn, settings.policy, job)
                    assert claim is not None
                with sender.begin() as conn:
                    email_sender._tenant(conn, tenant)
                    assert record_delivery_handoff_fence(conn, claim)
                with sender.begin() as conn:
                    email_sender._tenant(conn, tenant)
                    assert (
                        confirm_delivery_handoff_fence(conn, tenant, claim) is not None
                    )

            _expire_job_lease(intake_clinic.migration, job)
            before = _job_snapshot(intake_clinic.migration, job)
            assert tenant not in email_sender.enumerate_sender_tenants(
                sender, None, 1000
            )
            assert email_sender.send_one_job(tenant, job, settings) == "NOT_DUE"
            assert email_sender.send_one_job(tenant, None, settings) == "NOT_DUE"
            snap = _job_snapshot(intake_clinic.migration, job)
            assert snap == before
            assert len(calls) == (1 if scenario == "ambiguous_ack" else 0)
            assert (
                snap[0] == "CLAIMED"
                and snap[4:6] == (claim.owner, 1)
                and snap[7] is True
            )
            with sender.begin() as conn:
                email_sender._tenant(conn, tenant)
                assert not finish_delivery_job(
                    conn, claim, JobOutcome("SENT", detail="EXPIRED_WITHOUT_RECONCILE")
                )
            assert _job_snapshot(intake_clinic.migration, job) == before

            assert (
                reconcile_delivery_handoff(
                    sender,
                    tenant,
                    claim,
                    "AMBIGUOUS",
                    settings.policy,
                    settings.retry_seconds,
                )
                == "AMBIGUOUS"
            )
            assert _job_snapshot(intake_clinic.migration, job) == before
            if scenario == "ambiguous_ack":
                assert (
                    reconcile_delivery_handoff(
                        sender,
                        tenant,
                        claim,
                        "SENT",
                        settings.policy,
                        settings.retry_seconds,
                    )
                    == "SENT"
                )
                assert _job_snapshot(intake_clinic.migration, job)[:3] == ("SENT", 1, 1)
                assert _job_snapshot(intake_clinic.migration, job)[7] is False
                assert len(calls) == 1
            else:
                assert (
                    reconcile_delivery_handoff(
                        sender, tenant, claim, "NOT_SENT", settings.policy, 0
                    )
                    == "READY"
                )
                snap_ready = _job_snapshot(intake_clinic.migration, job)
                assert snap_ready[0] == "READY" and snap_ready[4:6] == (None, None)
                assert snap_ready[7] is True
                assert email_sender.send_one_job(tenant, job, settings) == "SENT"
                assert _job_snapshot(intake_clinic.migration, job)[:3] == ("SENT", 2, 2)
                assert len(calls) == 1
    finally:
        sender.dispose()


@contextmanager
def _worker_discovered_cutoff(worker, candidate: dict):
    with worker.begin() as connection:
        yield connection, lambda: _apply(connection, candidate)


@pytest.mark.parametrize("checkin_first", [True, False])
def test_discovered_runner_cutoff_and_signed_checkin_serialize_both_orders(
    followup_clinic, worker, checkin_first
):
    clinic = followup_clinic
    version = _configure(clinic, enabled=True, clock="00:00")
    try:
        target, day = historical_claim(clinic)

        selections = enumerate_due_cutoffs(worker, None, 100)
        assert (clinic.tenant, day, version) in selections
        with worker.begin() as conn:
            candidates = conn.execute(
                text(
                    "SELECT * FROM public.f01_b20_cutoff_candidates(:tenant,:day,:version)"
                ),
                {"tenant": clinic.tenant, "day": day, "version": version},
            ).all()
            token = next(t for a, _, t in candidates if a == target)
        candidate = {
            "tenant": clinic.tenant,
            "day": day,
            "version": version,
            "target": target,
            "revision": 0,
            "token": token,
        }

        before = effects(clinic)
        key = str(uuid4())
        command = CheckInAppointment(
            physical_presence_confirmed=True, expected_appointment_revision=0
        )

        def checking():
            return _checkin(clinic, clinic.receptionist, target, command, key)

        def cutting():
            return _worker_discovered_cutoff(worker, candidate)

        winner, future, committed = _race(
            clinic,
            worker if checkin_first else clinic.runtime,
            "SELECT public.f01_b20_cutoff_appointment"
            if checkin_first
            else "SELECT public.f01_activate()",
            checking if checkin_first else cutting,
            cutting if checkin_first else checking,
            before,
        )
        if checkin_first:
            with pytest.raises(DBAPIError) as denied:
                future.result(timeout=15)
            assert denied.value.orig.sqlstate == "23514"
            assert apply_selected_cutoff(worker, clinic.tenant, day, version) == 0
            after = effects(clinic)
            assert committed == [after]
            row = next(a for a in after["appointments"] if a["id"] == str(target))
            assert row["status"] == "Waiting"
            claim_row = next(
                c
                for c in after["followup_claims"]
                if c["appointment_id"] == str(target)
            )
            assert claim_row["state"] == "ACTIVE"
            assert (clinic.tenant, day, version) not in enumerate_due_cutoffs(
                worker, None, 100
            )
        else:
            with pytest.raises(ContractError) as denied:
                future.result(timeout=15)
            assert denied.value.status_code == 409
            after = effects(clinic)
            assert committed == [after]
            row = next(a for a in after["appointments"] if a["id"] == str(target))
            assert row["status"] == "No-show" and row["revision"] == 1
            claim_row = next(
                c
                for c in after["followup_claims"]
                if c["appointment_id"] == str(target)
            )
            assert claim_row["state"] == "RELEASED"
            assert winner["appointment_id"] == str(target)
    finally:
        _configure(clinic, enabled=False)
