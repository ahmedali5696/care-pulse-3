"""T057/T059 actual PostgreSQL grants, claim fences and ordered revocation."""

import base64
import json
import socket
from uuid import UUID, uuid4

import pytest
from carepulse.notifications.devices import (
    PostgresPushAttemptStore,
    subscribe,
    unsubscribe,
)
from carepulse.notifications.outbox import NotificationPolicy
from carepulse.notifications.webpush import (
    PushDeliveryPolicy,
    PushSubscription,
    PushTarget,
    send_push,
)
from carepulse.provisioning.operators import authenticate_operator
from carepulse.provisioning.service import change_clinic_state
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from runtime_identity_fixture import signed_test_transaction
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_identity_persistence import _reservation
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_provisioning import operator_identity as operator_identity  # noqa: PLC0414
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w3_cancel_replace import book_case
from test_w3_checkin import _check_in
from test_w3_cutoff_races import worker as worker  # noqa: PLC0414
from test_w3_intake import intake_clinic as intake_clinic  # noqa: PLC0414
from test_w4_export_races import _withdrawal
from test_w4_file_races import _ordered
from test_w4_notifications import active_other_clinic, source

TABLES = ("doctor_device_subscriptions", "push_attempts")
WORKER_FUNCTIONS = {
    "f01_b24_claim",
    "f01_b24_prepare",
    "f01_b24_authorize",
    "f01_b24_finish",
    "f01_b24_reconcile",
}
API_FUNCTIONS = {"f01_b24_subscribe", "f01_b24_unsubscribe"}


def _policy(clinic):
    return PushDeliveryPolicy(
        NotificationPolicy(120, 2, 60), clinic.config.policy.session_idle_minutes
    )


def _b64(raw):
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _material():
    key = (
        ec.generate_private_key(ec.SECP256R1())
        .public_key()
        .public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
    )
    return PushSubscription(
        f"https://push.b24.example.invalid/{uuid4()}", _b64(key), _b64(uuid4().bytes)
    )


def _enroll(clinic, *, material=None, name_consent=True):
    material = material or _material()
    body = {
        "endpoint": material.endpoint,
        "keys": {"p256dh": material.p256dh, "auth": material.auth},
        "name_consent": name_consent,
    }
    with signed_test_transaction(
        clinic,
        clinic.owner,
        method="POST",
        path="/v1/push/subscribe",
        purpose="PUSH_SUBSCRIBE",
        body=body,
        key=str(uuid4()),
    ) as (conn, _actor):
        device = subscribe(conn, material)
    assert device["revision"] == 1 and device["revoked"] is False
    return UUID(device["subscription_id"]), material


def _withdraw_consent(clinic, device, *, name_only):
    body = {"subscription_id": str(device), "expected_revision": 1}
    if name_only:
        body["name_consent"] = False
    suffix = "subscribe" if name_only else "unsubscribe"
    with signed_test_transaction(
        clinic,
        clinic.owner,
        method="POST",
        path=f"/v1/push/{suffix}",
        purpose=f"PUSH_{suffix.upper()}",
        body=body,
        key=str(uuid4()),
    ) as (conn, _actor):
        return subscribe(conn) if name_only else unsubscribe(conn)


def _attendance(clinic, device, *, checkin=False):
    appointment = book_case(clinic, waiting=not checkin)
    if checkin:
        _check_in(clinic, {"id": appointment})
    kind = "PATIENT_CHECKED_IN" if checkin else "APPOINTMENT_INTAKE"
    return PushTarget(clinic.tenant, source(clinic, appointment, kind).id, device)


def _attempt(clinic, target):
    with clinic.migration.connect() as conn:
        return conn.scalar(
            text("""SELECT to_jsonb(a) FROM public.push_attempts a
                WHERE a.organization_id=:tenant AND a.event_id=:event
                AND a.device_subscription_id=:device"""),
            _selectors(target),
        )


def _selectors(target):
    return {
        "tenant": target.organization_id,
        "event": target.event_id,
        "device": target.device_subscription_id,
    }


def _device_state(clinic, device):
    with clinic.migration.connect() as conn:
        return conn.execute(
            text("""SELECT revision,name_consent,revoked_at,revoked_reason,last_outcome
                FROM public.doctor_device_subscriptions WHERE organization_id=:tenant AND id=:device"""),
            {"tenant": clinic.tenant, "device": device},
        ).one()


def _claim_and_authorize(clinic, store, target):
    policy = _policy(clinic)
    claim = store.claim(target, policy)
    assert claim is not None
    assert store.prepare(claim, policy) is not None
    assert store.authorize(claim, policy) is not None
    return claim


def _assert_grants(conn, roles):
    assert conn.execute(
        text("""SELECT relname,relrowsecurity,relforcerowsecurity,
                relowner='carepulse_migration'::regrole FROM pg_class
                WHERE relnamespace='public'::regnamespace AND relname=ANY(:tables)
                ORDER BY relname"""),
        {"tables": list(TABLES)},
    ).all() == [(name, True, True, True) for name in TABLES]
    assert (
        conn.execute(
            text("""SELECT role_name,table_name,privilege
            FROM unnest(CAST(:roles AS text[])) role_name
            CROSS JOIN unnest(CAST(:tables AS text[])) table_name
            CROSS JOIN (VALUES ('SELECT'),('INSERT'),('UPDATE'),('DELETE'),
                ('TRUNCATE'),('REFERENCES'),('TRIGGER'),('MAINTAIN')) p(privilege)
            WHERE has_table_privilege(role_name,'public.'||table_name,privilege)
                OR CASE WHEN privilege IN ('SELECT','INSERT','UPDATE','REFERENCES')
                    THEN has_any_column_privilege(role_name,'public.'||table_name,privilege)
                    ELSE false END"""),
            {"roles": roles, "tables": list(TABLES)},
        ).all()
        == []
    )
    assert set(
        conn.execute(
            text("""SELECT role_name,p.proname FROM pg_proc p
            CROSS JOIN unnest(CAST(:roles AS text[])) role_name
            WHERE p.pronamespace='public'::regnamespace
                AND (left(p.proname,8)='f01_b24_' OR left(p.proname,4)='b24_')
                AND has_function_privilege(role_name,p.oid,'EXECUTE')"""),
            {"roles": roles},
        ).all()
    ) == (
        {("carepulse_worker", name) for name in WORKER_FUNCTIONS}
        | {("carepulse_api", name) for name in API_FUNCTIONS}
        | {
            ("carepulse_identity_owner", "f01_b24_scope"),
            ("carepulse_identity_owner", "b24_live_session"),
        }
    )
    assert set(
        conn.scalars(
            text("""SELECT proname FROM pg_proc
        WHERE pronamespace='public'::regnamespace AND prosecdef
            AND (left(proname,8)='f01_b24_' OR left(proname,4)='b24_')
            AND proconfig=ARRAY['search_path=pg_catalog, pg_temp']""")
        )
    ) == (
        WORKER_FUNCTIONS
        | API_FUNCTIONS
        | {"f01_b24_scope", "b24_live_session", "b24_revoke_suspended_devices"}
    )


def test_actual_login_and_tenant_qualified_device_attempt_constraints(
    intake_clinic, worker, role_engine
):
    clinic = intake_clinic
    device, _ = _enroll(clinic)
    target = _attendance(clinic, device)
    foreign = active_other_clinic(clinic)
    foreign_device, _ = _enroll(foreign)
    foreign_target = _attendance(foreign, foreign_device)
    store, policy = PostgresPushAttemptStore(worker), _policy(clinic)
    assert (
        store.claim(PushTarget(clinic.tenant, foreign_target.event_id, device), policy)
        is None
    )
    assert (
        store.claim(PushTarget(clinic.tenant, target.event_id, foreign_device), policy)
        is None
    )
    assert store.claim(target, policy) is not None
    before = _attempt(clinic, target)
    roles = [
        "carepulse_api",
        "carepulse_web",
        "carepulse_gate",
        "carepulse_worker",
        "carepulse_auth",
        "carepulse_sender",
        "carepulse_operator",
    ]
    with clinic.migration.begin() as conn:
        _assert_grants(
            conn,
            [
                *roles,
                "public",
                "carepulse_runtime",
                "carepulse_identity_owner",
                "carepulse_policy_seed",
            ],
        )
        selectors = {
            **_selectors(target),
            "foreign": foreign_device,
            "foreign_event": foreign_target.event_id,
        }
        predicate = " WHERE organization_id=:tenant AND event_id=:event AND device_subscription_id=:device"
        for statement, state in (
            (
                "INSERT INTO public.push_attempts SELECT * FROM public.push_attempts",
                "23505",
            ),
            (
                "UPDATE public.push_attempts SET device_subscription_id=:foreign",
                "23503",
            ),
            ("UPDATE public.push_attempts SET event_id=:foreign_event", "23503"),
            ("UPDATE public.push_attempts SET generation=generation+1", "23514"),
            ("UPDATE public.push_attempts SET outcome='HANDOFF'", "23514"),
        ):
            with pytest.raises(DBAPIError) as denied, conn.begin_nested():
                conn.execute(text(statement + predicate), selectors)
            assert denied.value.orig.sqlstate == state
    for role in roles:
        engine = role_engine(role)
        try:
            with engine.connect() as conn:
                assert conn.scalar(text("SELECT session_user")) == role
                for table in TABLES:
                    with pytest.raises(DBAPIError) as denied, conn.begin_nested():
                        conn.execute(text(f"SELECT count(*) FROM public.{table}"))
                    assert denied.value.orig.sqlstate == "42501"
                with pytest.raises(DBAPIError) as denied, conn.begin_nested():
                    conn.execute(text("SELECT public.f01_b24_unsubscribe()"))
                assert denied.value.orig.sqlstate == "42501"
            if role != "carepulse_worker":
                with pytest.raises(DBAPIError) as denied:
                    PostgresPushAttemptStore(engine).claim(target, policy)
                assert denied.value.orig.sqlstate == "42501"
        finally:
            engine.dispose()
    assert _attempt(clinic, target) == before


def test_generation_reclaim_and_uncertain_handoff_never_duplicate(
    intake_clinic, worker, request, role_engine
):
    clinic = intake_clinic
    device, material = _enroll(clinic, name_consent=False)
    target = _attendance(clinic, device, checkin=True)
    store, policy = PostgresPushAttemptStore(worker), _policy(clinic)
    original = store.claim(target, policy)
    assert original is not None
    with clinic.migration.begin() as conn:
        conn.execute(
            text("""UPDATE public.push_attempts SET lease_expires_at=clock_timestamp()-interval '1 second'
            WHERE organization_id=:tenant AND event_id=:event AND device_subscription_id=:device"""),
            _selectors(target),
        )
    current = store.claim(target, policy)
    assert current is not None and current.generation == original.generation + 1
    assert store.prepare(original, policy) is None
    assert store.finish(original, "FAILED", policy) == "UNKNOWN"
    assert store.prepare(current, policy) == material
    assert store.authorize(current, policy) is not None
    assert store.claim(target, policy) is None
    authorized = store.reauthorize(current, policy)
    assert authorized is not None
    assert json.loads(authorized.payload()) == {"type": "DOCTOR_ATTENDANCE"}
    assert store.reauthorize(current, policy) is None
    with clinic.migration.begin() as conn:
        conn.execute(
            text("""UPDATE public.push_attempts SET lease_expires_at=clock_timestamp()-interval '1 second'
            WHERE organization_id=:tenant AND event_id=:event AND device_subscription_id=:device"""),
            _selectors(target),
        )
    assert store.claim(target, policy) is None
    assert store.reconcile(current) == "UNKNOWN"
    assert store.finish(current, "UNKNOWN", policy) == "UNKNOWN"
    saved = _attempt(clinic, target)
    assert saved["outcome"] == "UNKNOWN" and saved["payload_ceiling"] == "GENERIC"
    assert not {"endpoint", "auth", "p256dh", "payload", "patient_name"} & set(saved)
    assert store.finish(current, "FAILED", policy) == "UNKNOWN"
    assert store.claim(target, policy) is None
    assert _attempt(clinic, target) == saved
    later = _attendance(clinic, device)
    logout, _, _, _ = _authority_writer(clinic, device, "logout", request, role_engine)
    logout()
    before = _device_state(clinic, device)
    assert store.prepare(original, policy) is None
    assert store.authorize(original, policy) is None
    assert store.reauthorize(original, policy) is None
    assert store.finish(original, "EXPIRED", policy) == "UNKNOWN"
    assert store.claim(PushTarget(clinic.tenant, uuid4(), device), policy) is None
    assert _device_state(clinic, device) == before
    assert _attempt(clinic, target) == saved
    assert store.claim(later, policy) is None
    assert _device_state(clinic, device)[3] == "AUTHORITY_LOST"


def test_definite_retry_then_provider_expiry_requires_new_opt_in(intake_clinic, worker):
    clinic = intake_clinic
    device, material = _enroll(clinic)
    target = _attendance(clinic, device)
    store, policy = PostgresPushAttemptStore(worker), _policy(clinic)
    original = _claim_and_authorize(clinic, store, target)
    assert store.reauthorize(original, policy) is not None
    assert store.finish(original, "FAILED", policy) == "RETRY"
    assert store.claim(target, policy) is None
    with clinic.migration.begin() as conn:
        conn.execute(
            text("""UPDATE public.push_attempts SET next_eligible_at=clock_timestamp()-interval '1 second'
            WHERE organization_id=:tenant AND event_id=:event AND device_subscription_id=:device"""),
            _selectors(target),
        )
    current = _claim_and_authorize(clinic, store, target)
    assert current.generation == original.generation + 1
    allowed = store.reauthorize(current, policy)
    assert allowed is not None
    assert json.loads(allowed.payload()) == {
        "type": "DOCTOR_ATTENDANCE",
        "patient_name": "Synthetic Appointment Patient",
    }
    assert store.finish(current, "EXPIRED", policy) == "EXPIRED"
    assert store.reconcile(current) == "EXPIRED"
    assert _device_state(clinic, device)[3:] == ("PROVIDER_EXPIRED", "EXPIRED")
    later = _attendance(clinic, device)
    assert store.claim(later, policy) is None
    replacement, _ = _enroll(clinic, material=material, name_consent=False)
    assert replacement != device
    assert (
        store.claim(PushTarget(clinic.tenant, later.event_id, replacement), policy)
        is not None
    )


def _reset(clinic):
    with clinic.migration.begin() as conn:
        native_user = conn.scalar(
            text("SELECT auth_user_id FROM public.staff_accounts WHERE id=:id"),
            {"id": UUID(clinic.owner.staff_id)},
        )
        return _reservation(
            conn,
            clinic.tenant,
            UUID(clinic.owner.staff_id),
            native_user,
            f"synthetic-b24-{uuid4()}",
        )


def _authority_writer(clinic, device, withdrawal, request, role_engine):
    if withdrawal in ("name", "unsubscribe"):
        sql = "SELECT public.f01_b24_" + (
            "subscribe(" if withdrawal == "name" else "unsubscribe("
        )
        return (
            lambda: _withdraw_consent(clinic, device, name_only=withdrawal == "name"),
            clinic.runtime,
            sql,
            "SELECT public.f01_activate()",
        )
    if withdrawal == "logout":
        engine = role_engine("carepulse_auth")
        request.addfinalizer(engine.dispose)
        sql = 'DELETE FROM public."session"'

        def logout():
            with engine.begin() as conn:
                assert (
                    conn.execute(
                        text(sql + " WHERE id=:id"), {"id": clinic.owner.session_id}
                    ).rowcount
                    == 1
                )

        return logout, engine, sql, sql
    if withdrawal == "reset":
        return (
            lambda: _reset(clinic),
            clinic.migration,
            "UPDATE public.staff_accounts",
            "INSERT INTO public.recovery_operations",
        )
    return _withdrawal(clinic, clinic.owner, "suspension", request)


@pytest.mark.parametrize("handoff_first", [False, True])
@pytest.mark.parametrize(
    "withdrawal", ["name", "unsubscribe", "logout", "reset", "suspension"]
)
def test_final_handoff_orders_against_live_authority(
    intake_clinic, worker, request, role_engine, withdrawal, handoff_first
):
    clinic = intake_clinic
    device, _ = _enroll(clinic)
    target = _attendance(clinic, device)
    store, policy = PostgresPushAttemptStore(worker), _policy(clinic)
    claim = _claim_and_authorize(clinic, store, target)
    before = _attempt(clinic, target)
    before_device = _device_state(clinic, device)
    assert before["outcome"] == "AUTHORIZED"
    withdraw, engine, withdrawal_sql, waiter_sql = _authority_writer(
        clinic, device, withdrawal, request, role_engine
    )
    authorize = lambda: store.reauthorize(claim, policy)
    authorize_sql = "SELECT public.f01_b24_authorize("

    def checkpoint(_observer):
        assert _attempt(clinic, target) == before
        assert _device_state(clinic, device) == before_device

    if handoff_first:
        allowed, changed = _ordered(
            clinic,
            authorize,
            withdraw,
            authorize_sql,
            checkpoint,
            holder_engine=worker,
            waiter_engine=engine,
            waiter_sql=waiter_sql,
        )
        changed.result()
    else:
        _, pending = _ordered(
            clinic,
            withdraw,
            authorize,
            withdrawal_sql,
            checkpoint,
            holder_engine=engine,
            waiter_engine=worker,
            waiter_sql=authorize_sql,
        )
        allowed = pending.result()
    if handoff_first or withdrawal == "name":
        assert allowed is not None
        payload = json.loads(allowed.payload())
        assert ("patient_name" in payload) is handoff_first
        assert set(payload) == ({"type", "patient_name"} if handoff_first else {"type"})
        assert store.reauthorize(claim, policy) is None
        assert store.finish(claim, "SENT", policy) == "SENT"
        assert _attempt(clinic, target)["payload_ceiling"] == (
            "NAME_ONLY" if handoff_first else "GENERIC"
        )
    else:
        assert allowed is None
        assert store.reconcile(claim) == "SUPPRESSED"
    if withdrawal != "name":
        assert _device_state(clinic, device)[2] is not None
        assert store.claim(target, policy) is None


def test_disabled_doctor_in_valid_suspended_clinic_cannot_handoff(
    intake_clinic, worker, request
):
    clinic = intake_clinic
    device, _ = _enroll(clinic)
    target = _attendance(clinic, device)
    store, policy = PostgresPushAttemptStore(worker), _policy(clinic)
    claim = _claim_and_authorize(clinic, store, target)
    params = {"tenant": clinic.tenant, "doctor": UUID(clinic.owner.staff_id)}

    def disable():
        with clinic.migration.begin() as conn:
            conn.execute(
                text("SELECT id FROM public.organizations WHERE id=:tenant FOR UPDATE"),
                params,
            )
            conn.execute(
                text("""UPDATE public.staff_accounts SET enabled=false,
                    security_revision=security_revision+1
                    WHERE organization_id=:tenant AND id=:doctor"""),
                params,
            )

    # Existing B-04 constraints disallow an ACTIVE clinic without its enabled Owner.
    with pytest.raises(DBAPIError) as denied:
        disable()
    assert denied.value.orig.sqlstate == "23514"
    withdraw, _, _, _ = _withdrawal(clinic, clinic.owner, "suspension", request)
    withdraw()
    disable()
    with clinic.migration.connect() as conn:
        assert (
            conn.scalar(
                text("SELECT enabled FROM public.staff_accounts WHERE id=:doctor"),
                params,
            )
            is False
        )
    assert store.reauthorize(claim, policy) is None
    assert store.reconcile(claim) == "SUPPRESSED"
    assert _device_state(clinic, device)[3] == "AUTHORITY_LOST"


def test_suspend_then_reactivate_never_restores_old_device(
    intake_clinic, worker, operator_identity
):
    clinic = intake_clinic
    device, material = _enroll(clinic)
    target = _attendance(clinic, device)
    store, policy = PostgresPushAttemptStore(worker), _policy(clinic)
    _, engine, operator_id, secret = operator_identity
    verified = authenticate_operator(engine, operator_id, secret, clinic.config.policy)
    with clinic.migration.connect() as conn:
        revision = conn.scalar(
            text("SELECT lifecycle_revision FROM public.organizations WHERE id=:id"),
            {"id": clinic.tenant},
        )
    change_clinic_state(
        engine,
        verified,
        clinic.tenant,
        revision,
        "SUSPENDED",
        "Synthetic B-24 suspension",
    )
    assert _device_state(clinic, device)[3] == "AUTHORITY_LOST"
    change_clinic_state(
        engine,
        verified,
        clinic.tenant,
        revision + 1,
        "ACTIVE",
        "Synthetic B-24 reactivation",
    )
    assert store.claim(target, policy) is None
    replacement, _ = _enroll(clinic, material=material, name_consent=False)
    assert replacement != device
    assert (
        store.claim(PushTarget(clinic.tenant, target.event_id, replacement), policy)
        is not None
    )


def _assert_unlocked(clinic, target):
    with clinic.migration.begin() as conn:
        for query in (
            "SELECT id FROM public.organizations WHERE id=:tenant FOR UPDATE NOWAIT",
            """SELECT id FROM public.doctor_device_subscriptions
                WHERE organization_id=:tenant AND id=:device FOR UPDATE NOWAIT""",
            """SELECT generation FROM public.push_attempts WHERE organization_id=:tenant
                AND event_id=:event AND device_subscription_id=:device FOR UPDATE NOWAIT""",
        ):
            assert conn.scalar(text(query), _selectors(target)) is not None


@pytest.mark.parametrize("phase", ["prepare", "authorize"])
@pytest.mark.parametrize("withdrawal", ["name", "unsubscribe", "logout"])
def test_observed_withdrawal_before_handoff(
    intake_clinic, worker, request, role_engine, monkeypatch, phase, withdrawal
):
    clinic = intake_clinic
    device, material = _enroll(clinic)
    target = _attendance(clinic, device)
    policy = _policy(clinic)
    withdraw, _, _, _ = _authority_writer(
        clinic, device, withdrawal, request, role_engine
    )
    observed = []
    payloads = []

    def checkpoint():
        _assert_unlocked(clinic, target)
        observed.append(_attempt(clinic, target)["outcome"])
        withdraw()

    class CheckpointStore(PostgresPushAttemptStore):
        def prepare(self, claim, policy):
            prepared = super().prepare(claim, policy)
            if phase == "prepare":
                assert prepared == material
                checkpoint()
            return prepared

        def authorize(self, claim, policy):
            authorized = super().authorize(claim, policy)
            if phase == "authorize":
                assert authorized is not None
                assert "patient_name" in json.loads(authorized.payload())
                checkpoint()
            return authorized

    class ControlledProvider:
        def send(self, subscription, payload):
            _assert_unlocked(clinic, target)
            assert subscription == material
            assert _attempt(clinic, target)["outcome"] == "HANDOFF"
            payloads.append(json.loads(payload))
            return "SENT"

    resolve = socket.getaddrinfo

    def controlled_dns(host, *args, **kwargs):
        if host != "push.b24.example.invalid":
            return resolve(host, *args, **kwargs)
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                ("8.8.8.8", 443),
            )
        ]

    monkeypatch.setattr(socket, "getaddrinfo", controlled_dns)
    store = CheckpointStore(worker)
    provider = ControlledProvider()
    outcome = send_push(store, target, policy, provider)
    assert observed == ["CLAIMED" if phase == "prepare" else "AUTHORIZED"]
    if withdrawal == "name":
        assert outcome == "SENT"
        assert payloads == [{"type": "DOCTOR_ATTENDANCE"}]
        assert _attempt(clinic, target)["payload_ceiling"] == "GENERIC"
    else:
        assert outcome == "SUPPRESSED"
        assert payloads == []
        assert _device_state(clinic, device)[2] is not None
    assert _attempt(clinic, target)["outcome"] == outcome
    assert send_push(store, target, policy, provider) == "NO_WORK"
