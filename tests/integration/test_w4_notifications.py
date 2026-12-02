"""T040: committed business sources, actual worker delivery and recovery."""

from copy import copy
from dataclasses import replace
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from carepulse.notifications import outbox
from carepulse.notifications.outbox import NotificationPolicy
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_appointment_persistence import _activate_clinic
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_booking import new_patient
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_pricing import (
    _fresh_receptionist_session,
    _owner_changes_manager,
    _patch,
    pricing_request,
)
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w3_admission_controls import _pause_body, control_request
from test_w3_cancel_replace import book_case, cancel_body, change_request
from test_w3_cancel_replace_races import _command
from test_w3_checkin import _check_in
from test_w3_cutoff_races import worker as worker  # noqa: PLC0414
from test_w3_intake import _today, intake_body, intake_request, set_intake_schedule
from test_w3_intake import intake_clinic as intake_clinic  # noqa: PLC0414
from test_w3_reschedule import move_body, move_request
from test_w3_reschedule_races import move_transaction
from test_w3_visit_races import _visit_command
from test_w3_visits import admitted, detail, effects, terminal_body, visit_request

POLICY = NotificationPolicy(120, 2, 60)
DELIVERY_TABLES = (
    "outbox_deliveries",
    "recipient_notifications",
    "tenant_stream_state",
)
WORKER_FUNCTIONS = {
    "f01_b23_notification_tenants",
    "f01_b23_claim",
    "f01_b23_publish",
    "f01_b23_reconcile",
    "f01_b23_fail",
}
API_FUNCTIONS = {"f01_b23_batch", "f01_b23_snapshot", "f01_b23_mark_read"}
IDENTITY_FUNCTIONS = {"f01_b23_scope", "f01_b23_cursor"}


def source(clinic, target, kind):
    with clinic.migration.connect() as conn:
        return conn.execute(
            text("""SELECT id, payload FROM public.outbox_events
                WHERE organization_id=:tenant AND aggregate_id=:target AND event_type=:kind"""),
            {"tenant": clinic.tenant, "target": str(target), "kind": kind},
        ).one()


def notifications(clinic, event_id, *, tenant=None):
    with clinic.migration.connect() as conn:
        return list(
            conn.scalars(
                text("""SELECT to_jsonb(n) FROM public.recipient_notifications n
            WHERE organization_id=:tenant AND event_id=:event ORDER BY position"""),
                {"tenant": tenant or clinic.tenant, "event": event_id},
            )
        )


def delivery(clinic, event_id):
    with clinic.migration.connect() as conn:
        return conn.scalar(
            text("""SELECT to_jsonb(d) FROM public.outbox_deliveries d
            WHERE organization_id=:tenant AND event_id=:event AND consumer='IN_APP'"""),
            {"tenant": clinic.tenant, "event": event_id},
        )


def cancel_source(clinic):
    target = book_case(clinic)
    status, reply = change_request(
        clinic, clinic.owner, target, "cancel", cancel_body(clinic, target)
    )
    assert status == 200, reply
    return source(clinic, target, "DOCTOR_CANCELLED_APPOINTMENT").id


def active_other_clinic(clinic):
    """Give the independent synthetic tenant actual signed Owner and staff identities."""
    foreign = copy(clinic)
    foreign.tenant, foreign.other = clinic.other, clinic.tenant
    with foreign.migration.begin() as conn:
        operator = conn.scalar(
            text(
                "SELECT created_by_operator_id FROM public.organizations WHERE id=:tenant"
            ),
            {"tenant": foreign.tenant},
        )
        owner = _activate_clinic(conn, foreign.tenant, operator)
        owner_user = conn.scalar(
            text("SELECT auth_user_id FROM public.staff_accounts WHERE id=:staff"),
            {"staff": owner},
        )
        receptionist, user = uuid4(), str(uuid4())
        email = f"{user}@example.invalid"
        conn.execute(
            text("""INSERT INTO public."user" (id,name,email,"emailVerified","createdAt","updatedAt")
            VALUES (:user,'Synthetic foreign receptionist',:email,true,now(),now())"""),
            {"user": user, "email": email},
        )
        conn.execute(
            text("""INSERT INTO public.staff_accounts (id,organization_id,auth_user_id,verified_email,role,enabled,verified)
            VALUES (:staff,:tenant,:user,:email,'RECEPTIONIST',true,true)"""),
            {
                "staff": receptionist,
                "tenant": foreign.tenant,
                "user": user,
                "email": email,
            },
        )
        actors = []
        for staff_id, native_user, role in (
            (owner, owner_user, "DOCTOR_OWNER"),
            (receptionist, user, "RECEPTIONIST"),
        ):
            session = str(uuid4())
            conn.execute(
                text("""INSERT INTO public."session" (id,"userId",token,"expiresAt","createdAt","updatedAt","securityRevision","absoluteDeadline","lastActivity")
                VALUES (:id,:user,:token,now()+interval '1 hour',now(),now(),0,now()+interval '1 hour',now())"""),
                {"id": session, "user": native_user, "token": f"synthetic-{uuid4()}"},
            )
            actors.append(
                replace(
                    clinic.owner,
                    organization_id=str(foreign.tenant),
                    staff_id=str(staff_id),
                    session_id=session,
                    role=role,
                )
            )
    foreign.owner, foreign.receptionist = actors
    status, reply = pricing_request(
        foreign,
        foreign.owner,
        method="PATCH",
        body=_patch(standard_new_exam_egp="100.00"),
        key=str(uuid4()),
    )
    assert status == 200, reply
    set_intake_schedule(foreign)
    return foreign


def assert_publication(clinic, worker, event_id, expected, *, origin, status):
    before = effects(clinic)
    result = outbox.dispatch_one(worker, clinic.tenant, POLICY, event_id)
    assert result["outcome"] == "PUBLISHED"
    assert result["published_count"] == len(expected)
    rows = notifications(clinic, event_id)
    assert {r["recipient_id"]: r["notification_type"] for r in rows} == expected
    assert len(rows) == len(expected)
    for row in rows:
        payload = row["payload"]
        assert row["origin_role"] == payload["origin_role"] == origin
        assert payload["status"] == status
        assert payload["event_id"] == str(event_id)
        assert payload["notification_id"] == row["id"]
        assert set(payload) <= {
            "event_id",
            "notification_id",
            "type",
            "aggregate_type",
            "aggregate_id",
            "service_date",
            "status",
            "revision",
            "origin_role",
        }
        assert row["read_at"] is None
        assert row["position"] > 0
    assert outbox.dispatch_one(worker, clinic.tenant, POLICY, event_id) is None
    assert notifications(clinic, event_id) == rows
    assert effects(clinic) == before
    assert notifications(clinic, event_id, tenant=clinic.other) == []
    return rows


def settle_cancel_companion(clinic, worker, event_id):
    # Doctor cancellation commits a generic source as well as the review source.
    with clinic.migration.connect() as conn:
        target = conn.execute(
            text("""SELECT aggregate_id FROM public.outbox_events
                WHERE organization_id=:tenant AND id=:event"""),
            {"tenant": clinic.tenant, "event": event_id},
        ).scalar_one()
    companion = source(clinic, target, "APPOINTMENT_CANCELLED").id
    assert_publication(
        clinic, worker, companion, {}, origin="DOCTOR_OWNER", status="Cancelled"
    )


def assert_origin_rollback(clinic, transaction):
    before = effects(clinic)
    with transaction as (conn, execute):
        assert execute() is not None
        conn.rollback()
    assert effects(clinic) == before


@pytest.mark.parametrize("case", ["booked", "waiting", "examination", "reschedule"])
def test_doctor_review_sources_unique_and_safe(intake_clinic, worker, case):
    clinic = intake_clinic
    if case == "examination":
        visit = admitted(clinic)
        status, reply = visit_request(
            clinic,
            clinic.owner,
            visit,
            "clinical",
            {
                "expected_visit_revision": 0,
                "diagnosis": "Synthetic confidential narrative",
            },
        )
        assert status == 200, reply
        current = detail(clinic, visit)
        target = current["appointment_id"]
        body = terminal_body(current, cancel=True)
        assert_origin_rollback(
            clinic,
            _visit_command(clinic, clinic.owner, visit, "cancel", body, str(uuid4())),
        )
        status, reply = visit_request(clinic, clinic.owner, visit, "cancel", body)
        kind, companion, resulting_status = (
            "VISIT_EXAMINATION_CANCELLED",
            None,
            "Cancelled",
        )
    else:
        target = book_case(clinic, waiting=case == "waiting")
        if case == "reschedule":
            body = move_body(clinic, target, _today() + timedelta(days=1))
            assert_origin_rollback(
                clinic,
                move_transaction(
                    clinic, clinic.owner, UUID(target), body, str(uuid4())
                ),
            )
            status, reply = move_request(
                clinic,
                clinic.owner,
                target,
                body,
            )
            kind, companion, resulting_status = (
                "DOCTOR_RESCHEDULED_APPOINTMENT",
                "APPOINTMENT_RESCHEDULED",
                "Booked",
            )
        else:
            body = cancel_body(clinic, target)
            assert_origin_rollback(
                clinic, _command(clinic, clinic.owner, UUID(target), body, str(uuid4()))
            )
            status, reply = change_request(clinic, clinic.owner, target, "cancel", body)
            kind, companion, resulting_status = (
                "DOCTOR_CANCELLED_APPOINTMENT",
                "APPOINTMENT_CANCELLED",
                "Cancelled",
            )
    assert status == 200, reply
    event_id, _ = source(clinic, target, kind)
    rows = assert_publication(
        clinic,
        worker,
        event_id,
        {str(clinic.receptionist.staff_id): "RECEPTIONIST_REVIEW"},
        origin="DOCTOR_OWNER",
        status=resulting_status,
    )
    assert rows[0]["payload"]["aggregate_id"] == str(target)
    assert rows[0]["payload"]["type"] == kind
    assert rows[0]["payload"]["service_date"]
    if companion:
        other_event, _ = source(clinic, target, companion)
        assert_publication(
            clinic,
            worker,
            other_event,
            {},
            origin="DOCTOR_OWNER",
            status=resulting_status,
        )


@pytest.mark.parametrize("manager", [False, True])
def test_receptionist_origin_is_not_doctor_review(intake_clinic, worker, manager):
    clinic = intake_clinic
    target = book_case(clinic)
    actor = clinic.receptionist
    if manager:
        _owner_changes_manager(clinic, True, 0)
        actor = _fresh_receptionist_session(clinic, 1)
    status, reply = change_request(
        clinic, actor, target, "cancel", cancel_body(clinic, target)
    )
    assert status == 200, reply
    with clinic.migration.connect() as conn:
        assert (
            conn.scalar(
                text("""SELECT count(*) FROM public.outbox_events
            WHERE organization_id=:tenant AND aggregate_id=:target
            AND event_type='DOCTOR_CANCELLED_APPOINTMENT'"""),
                {"tenant": clinic.tenant, "target": str(target)},
            )
            == 0
        )
    event_id, _ = source(clinic, target, "APPOINTMENT_CANCELLED")
    assert_publication(
        clinic,
        worker,
        event_id,
        {
            str(clinic.owner.staff_id): "OPERATIONAL_UPDATE",
            str(actor.staff_id): "OPERATIONAL_UPDATE",
        },
        origin="RECEPTIONIST",
        status="Cancelled",
    )


@pytest.mark.parametrize("kind", ["routine", "emergency", "urgent"])
def test_intake_attendance_has_no_clinical_payload(intake_clinic, worker, kind):
    clinic = intake_clinic
    status, reply = intake_request(
        clinic,
        clinic.receptionist,
        kind,
        intake_body(clinic, new_patient(clinic), kind),
    )
    assert status == 201, reply
    event_id, _ = source(clinic, reply["data"]["id"], "APPOINTMENT_INTAKE")
    assert_publication(
        clinic,
        worker,
        event_id,
        {
            str(clinic.owner.staff_id): "DOCTOR_ATTENDANCE",
            str(clinic.receptionist.staff_id): "OPERATIONAL_UPDATE",
        },
        origin="RECEPTIONIST",
        status="Waiting",
    )


def test_checkin_admission_completion_and_pause(intake_clinic, worker):
    clinic = intake_clinic
    target = book_case(clinic)
    waiting = _check_in(clinic, {"id": target})
    owner, receptionist = str(clinic.owner.staff_id), str(clinic.receptionist.staff_id)
    assert_publication(
        clinic,
        worker,
        source(clinic, target, "PATIENT_CHECKED_IN").id,
        {owner: "DOCTOR_ATTENDANCE", receptionist: "OPERATIONAL_UPDATE"},
        origin="DOCTOR_OWNER",
        status="Waiting",
    )
    # Admit the actual checked-in appointment using the existing signed queue contract.
    from test_w3_admission import _admit, admit_body

    projection = _admit(
        clinic,
        clinic.owner,
        admit_body(clinic, waiting, physical_presence_confirmed=True),
    )
    assert_publication(
        clinic,
        worker,
        source(clinic, target, "APPOINTMENT_ADMITTED").id,
        {owner: "OPERATIONAL_UPDATE", receptionist: "RECEPTIONIST_ADMISSION"},
        origin="DOCTOR_OWNER",
        status="In Examination",
    )
    visit = UUID(projection["visit_id"])
    status, reply = visit_request(
        clinic, clinic.owner, visit, "complete", terminal_body(detail(clinic, visit))
    )
    assert status == 200, reply
    assert_publication(
        clinic,
        worker,
        source(clinic, target, "VISIT_EXAMINATION_COMPLETED").id,
        {owner: "OPERATIONAL_UPDATE", receptionist: "OPERATIONAL_UPDATE"},
        origin="DOCTOR_OWNER",
        status="Completed",
    )
    status, reply = control_request(
        clinic, clinic.owner, "pause", body=_pause_body(clinic, True)
    )
    assert status == 200, reply
    assert_publication(
        clinic,
        worker,
        source(clinic, owner, "DOCTOR_PAUSE_CHANGED").id,
        {owner: "OPERATIONAL_UPDATE", receptionist: "OPERATIONAL_UPDATE"},
        origin="DOCTOR_OWNER",
        status="PAUSED",
    )


def test_retry_exhaustion_and_lost_commit_reconcile(intake_clinic, worker, monkeypatch):
    clinic = intake_clinic
    # B-25 hosted timeout: idle tenants must not consume the notification batch.
    assert clinic.tenant not in outbox.enumerate_notification_tenants(
        worker, None, 1000
    )
    first = cancel_source(clinic)
    assert clinic.tenant in outbox.enumerate_notification_tenants(worker, None, 1000)
    before = effects(clinic)
    claim = outbox.claim_delivery(worker, clinic.tenant, POLICY, first)
    assert claim is not None
    assert clinic.tenant in outbox.enumerate_notification_tenants(worker, None, 1000)
    settle_cancel_companion(clinic, worker, first)
    assert clinic.tenant not in outbox.enumerate_notification_tenants(
        worker, None, 1000
    )
    assert (
        outbox.fail_delivery(worker, claim, POLICY, "PUBLICATION_FAILED")["outcome"]
        == "RETRY"
    )
    assert outbox.claim_delivery(worker, clinic.tenant, POLICY, first) is None
    assert clinic.tenant not in outbox.enumerate_notification_tenants(
        worker, None, 1000
    )
    with clinic.migration.begin() as conn:
        conn.execute(
            text("""UPDATE public.outbox_deliveries SET next_eligible_at=clock_timestamp()-interval '1 second'
            WHERE organization_id=:tenant AND event_id=:event"""),
            {"tenant": clinic.tenant, "event": first},
        )
    assert clinic.tenant in outbox.enumerate_notification_tenants(worker, None, 1000)
    final = outbox.claim_delivery(worker, clinic.tenant, POLICY, first)
    assert final is not None and final.generation == claim.generation + 1
    failed = outbox.fail_delivery(worker, final, POLICY, "PUBLICATION_FAILED")
    assert failed["outcome"] == "FAILED"
    assert failed["failure_category"] == "PUBLICATION_FAILED"
    assert failed["attempt_reference"] == str(final.claimant_id)
    assert outbox.claim_delivery(worker, clinic.tenant, POLICY, first) is None
    assert notifications(clinic, first) == []
    assert effects(clinic) == before
    assert clinic.tenant not in outbox.enumerate_notification_tenants(
        worker, None, 1000
    )
    second = cancel_source(clinic)
    settle_cancel_companion(clinic, worker, second)
    before = effects(clinic)
    real_publish = outbox.publish_delivery

    def lost_ack(engine, acquired):
        assert real_publish(engine, acquired)["outcome"] == "PUBLISHED"
        raise DBAPIError(
            "synthetic lost acknowledgement", {}, RuntimeError("synthetic")
        )

    monkeypatch.setattr(outbox, "publish_delivery", lost_ack)
    saved = outbox.dispatch_one(worker, clinic.tenant, POLICY, second)
    assert saved["outcome"] == "PUBLISHED" and saved["published_count"] == 1
    assert len(notifications(clinic, second)) == 1
    assert outbox.dispatch_one(worker, clinic.tenant, POLICY, second) is None
    assert effects(clinic) == before
    assert clinic.tenant not in outbox.enumerate_notification_tenants(
        worker, None, 1000
    )


def _assert_delivery_acl(connection, roles):
    assert connection.execute(
        text("""SELECT relname, relrowsecurity, relforcerowsecurity,
            relowner='carepulse_migration'::regrole
            FROM pg_class WHERE relnamespace='public'::regnamespace
            AND relname=ANY(:tables) ORDER BY relname"""),
        {"tables": list(DELIVERY_TABLES)},
    ).all() == [(name, True, True, True) for name in sorted(DELIVERY_TABLES)]
    assert connection.execute(
        text("""SELECT tablename, roles::text, cmd, qual, with_check
            FROM pg_policies WHERE schemaname='public' AND tablename=ANY(:tables)
            ORDER BY tablename"""),
        {"tables": list(DELIVERY_TABLES)},
    ).all() == [
        (name, "{carepulse_migration}", "ALL", "true", "true")
        for name in sorted(DELIVERY_TABLES)
    ]
    catalog_roles = [
        "public",
        "carepulse_runtime",
        "carepulse_identity_owner",
        "carepulse_policy_seed",
        *roles,
    ]
    assert (
        connection.execute(
            text("""SELECT role_name, table_name, privilege
            FROM unnest(CAST(:roles AS text[])) AS role_name
            CROSS JOIN unnest(CAST(:tables AS text[])) AS table_name
            CROSS JOIN (VALUES ('SELECT'),('INSERT'),('UPDATE'),('DELETE'),
                ('TRUNCATE'),('REFERENCES'),('TRIGGER'),('MAINTAIN')) p(privilege)
            WHERE has_table_privilege(role_name,'public.'||table_name,privilege)
                OR CASE WHEN privilege IN ('SELECT','INSERT','UPDATE','REFERENCES')
                    THEN has_any_column_privilege(role_name,'public.'||table_name,privilege)
                    ELSE false END"""),
            {"roles": catalog_roles, "tables": list(DELIVERY_TABLES)},
        ).all()
        == []
    )
    grants = set(
        connection.execute(
            text("""SELECT role_name, p.proname FROM pg_proc p
            CROSS JOIN unnest(CAST(:roles AS text[])) AS role_name
            WHERE p.pronamespace='public'::regnamespace
                AND (left(p.proname,8)='f01_b23_' OR left(p.proname,4)='b23_')
                AND has_function_privilege(role_name,p.oid,'EXECUTE')"""),
            {"roles": catalog_roles},
        ).all()
    )
    assert grants == (
        {("carepulse_worker", name) for name in WORKER_FUNCTIONS}
        | {("carepulse_api", name) for name in API_FUNCTIONS}
        | {("carepulse_identity_owner", name) for name in IDENTITY_FUNCTIONS}
    )
    assert set(
        connection.scalars(
            text("""SELECT proname FROM pg_proc
        WHERE pronamespace='public'::regnamespace AND prosecdef
            AND (left(proname,8)='f01_b23_' OR left(proname,4)='b23_')
            AND proconfig=ARRAY['search_path=pg_catalog, pg_temp']""")
        )
    ) == (WORKER_FUNCTIONS | API_FUNCTIONS | IDENTITY_FUNCTIONS)


def _assert_delivery_constraints(clinic, foreign, event_id, foreign_event):
    params = {
        "tenant": clinic.tenant,
        "event": event_id,
        "foreign_event": foreign_event,
        "foreign_recipient": foreign.receptionist.staff_id,
        "missing": uuid4(),
    }
    before = [
        (delivery(c, event), notifications(c, event), effects(c))
        for c, event in ((clinic, event_id), (foreign, foreign_event))
    ]
    with clinic.migration.begin() as conn:
        assert conn.scalar(text("SELECT session_user")) == "carepulse_migration"
        stream_before = conn.execute(
            text("""SELECT organization_id,next_position
            FROM public.tenant_stream_state WHERE organization_id IN (:tenant,:other)
            ORDER BY organization_id"""),
            {"tenant": clinic.tenant, "other": foreign.tenant},
        ).all()
        delivery_scope = " WHERE organization_id=:tenant AND event_id=:event"
        notification_copy = """WITH copy AS (SELECT n.*, gen_random_uuid() AS new_id
            FROM public.recipient_notifications n WHERE organization_id=:tenant AND event_id=:event)
            INSERT INTO public.recipient_notifications (id,organization_id,event_id,consumer,
                recipient_id,recipient_role,notification_type,payload,origin_role,position,published_at,read_at)
            SELECT new_id,organization_id,event_id,consumer,recipient_id,recipient_role,{kind},
                jsonb_set(payload,'{{notification_id}}',to_jsonb(new_id)),origin_role,{position},published_at,read_at
            FROM copy"""
        probes = (
            (
                "INSERT INTO public.outbox_deliveries SELECT * FROM public.outbox_deliveries"
                + delivery_scope,
                "23505",
            ),
            (
                "UPDATE public.outbox_deliveries SET generation=generation+1"
                + delivery_scope,
                "23514",
            ),
            (
                "UPDATE public.outbox_deliveries SET outcome='CLAIMED'"
                + delivery_scope,
                "23514",
            ),
            (
                """INSERT INTO public.outbox_deliveries SELECT organization_id,:foreign_event,
                consumer,claimant_id,generation,lease_expires_at,attempt_count,next_eligible_at,
                outcome,failure_category,attempt_reference,published_count FROM public.outbox_deliveries"""
                + delivery_scope,
                "23503",
            ),
            (
                "UPDATE public.recipient_notifications SET recipient_id=:foreign_recipient"
                + delivery_scope,
                "23503",
            ),
            (
                """UPDATE public.recipient_notifications SET event_id=:foreign_event,
                payload=jsonb_set(payload,'{event_id}',to_jsonb(CAST(:foreign_event AS uuid)))"""
                + delivery_scope,
                "23503",
            ),
            (
                notification_copy.format(
                    kind="notification_type", position="position+1"
                ),
                "23505",
            ),
            (
                notification_copy.format(
                    kind="'OPERATIONAL_UPDATE'", position="position"
                ),
                "23505",
            ),
            (
                "UPDATE public.recipient_notifications SET position=0" + delivery_scope,
                "23514",
            ),
            ("INSERT INTO public.tenant_stream_state VALUES (:missing,1)", "23503"),
            (
                "UPDATE public.tenant_stream_state SET next_position=0 WHERE organization_id=:tenant",
                "23514",
            ),
        )
        for statement, state in probes:
            with pytest.raises(DBAPIError) as rejected, conn.begin_nested():
                conn.execute(text(statement), params)
            assert rejected.value.orig.sqlstate == state
        assert (
            conn.execute(
                text("""SELECT organization_id,next_position
            FROM public.tenant_stream_state WHERE organization_id IN (:tenant,:other)
            ORDER BY organization_id"""),
                {"tenant": clinic.tenant, "other": foreign.tenant},
            ).all()
            == stream_before
        )
    assert [
        (delivery(c, event), notifications(c, event), effects(c))
        for c, event in ((clinic, event_id), (foreign, foreign_event))
    ] == before


def test_actual_login_and_foreign_scope_denials(intake_clinic, worker, role_engine):
    clinic = intake_clinic
    event_id = cancel_source(clinic)
    assert clinic.tenant in outbox.enumerate_notification_tenants(worker, None, 1000)
    assert clinic.other not in outbox.enumerate_notification_tenants(worker, None, 1000)
    roles = (
        "carepulse_api",
        "carepulse_sender",
        "carepulse_gate",
        "carepulse_operator",
        "carepulse_auth",
        "carepulse_web",
        "carepulse_worker",
    )
    with clinic.migration.connect() as conn:
        _assert_delivery_acl(conn, roles)
    for role in roles:
        engine = role_engine(role)
        try:
            with engine.connect() as conn:
                assert conn.scalar(text("SELECT session_user")) == role
                for table in DELIVERY_TABLES:
                    with pytest.raises(DBAPIError) as denied, conn.begin_nested():
                        conn.execute(text(f"SELECT count(*) FROM public.{table}"))
                    assert denied.value.orig.sqlstate == "42501"
            if role != "carepulse_worker":
                with pytest.raises(DBAPIError) as denied:
                    outbox.claim_delivery(engine, clinic.tenant, POLICY, event_id)
                assert denied.value.orig.sqlstate == "42501"
        finally:
            engine.dispose()
    with pytest.raises(DBAPIError) as denied:
        outbox.claim_delivery(worker, clinic.other, POLICY, event_id)
    assert denied.value.orig.sqlstate == "42501"
    assert delivery(clinic, event_id) is None
    assert notifications(clinic, event_id) == []
    foreign = active_other_clinic(clinic)
    assert foreign.tenant not in outbox.enumerate_notification_tenants(
        worker, None, 1000
    )
    foreign_event = cancel_source(foreign)
    assert foreign.tenant in outbox.enumerate_notification_tenants(worker, None, 1000)
    first_tenant = min(clinic.tenant, foreign.tenant)
    assert outbox.enumerate_notification_tenants(
        worker, UUID(int=first_tenant.int - 1), 1
    ) == [first_tenant]
    assert first_tenant not in outbox.enumerate_notification_tenants(
        worker, first_tenant, 1000
    )
    for tenant, wrong_event in (
        (clinic.tenant, foreign_event),
        (foreign.tenant, event_id),
    ):
        with pytest.raises(DBAPIError) as denied:
            outbox.claim_delivery(worker, tenant, POLICY, wrong_event)
        assert denied.value.orig.sqlstate == "42501"
    assert_publication(
        foreign,
        worker,
        foreign_event,
        {str(foreign.receptionist.staff_id): "RECEPTIONIST_REVIEW"},
        origin="DOCTOR_OWNER",
        status="Cancelled",
    )
    assert_publication(
        clinic,
        worker,
        event_id,
        {str(clinic.receptionist.staff_id): "RECEPTIONIST_REVIEW"},
        origin="DOCTOR_OWNER",
        status="Cancelled",
    )
    _assert_delivery_constraints(clinic, foreign, event_id, foreign_event)
