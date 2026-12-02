"""T053: remaining persisted admission and Follow-up holiday interactions."""

from contextlib import contextmanager
from datetime import datetime, time, timedelta
from decimal import Decimal
from functools import partial
from uuid import UUID, uuid4

import pytest
from carepulse.appointments.book import book_appointment
from carepulse.appointments.booking_contracts import BookAppointment
from runtime_identity_fixture import signed_test_transaction
from sqlalchemy import text
from test_booking import booking_body, booking_effects, booking_request, new_patient
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_followups import claim_record, completed_source, followup_body
from test_followups import followup_clinic as followup_clinic  # noqa: PLC0414
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_pricing import _fresh_receptionist_session, _owner_changes_manager
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_schedule import CAIRO, _config, publish_signed_schedule
from test_w3_admission import admission_effects, waiting_case
from test_w3_admission_confirmations import _issue
from test_w3_admission_races import (
    _active_exam,
    _admission,
    _admission_delta,
    _assert_admission,
    _assert_waiting_unchanged,
    _body,
    _case_row,
    _checkpoint,
)
from test_w3_checkin_races import _archive, _ordered_race
from test_w3_visits import effects


@pytest.mark.parametrize(
    "manager_first", [False, True], ids=["head-first", "manager-first"]
)
def test_manager_non_head_competition_preserves_single_visit_and_approval(
    booking_clinic, manager_first
):
    """Extend ordinary-receptionist race coverage to live Manager authority."""
    clinic = booking_clinic
    _active_exam(clinic, 3)
    _owner_changes_manager(clinic, True, 0)
    manager = _fresh_receptionist_session(clinic, 1)
    head, tail = waiting_case(clinic), waiting_case(clinic)
    cases = [head, tail]
    approvals = [_issue(clinic, case) for case in cases]
    bodies = [
        _body(clinic, head, confirmation_id=approvals[0]["id"]),
        _body(
            clinic,
            tail,
            confirmation_id=approvals[1]["id"],
            non_head_reason="Synthetic Manager within-lane exception",
        ),
    ]
    actors = [clinic.owner, manager]
    keys = [str(uuid4()), str(uuid4())]
    first, second = (1, 0) if manager_first else (0, 1)
    before = admission_effects(clinic)
    winner, loser = _ordered_race(
        clinic,
        partial(_admission, clinic, actors[first], bodies[first], keys[first]),
        partial(_admission, clinic, actors[second], bodies[second], keys[second]),
        denial="STALE_REVISION",
        checkpoint=_checkpoint(clinic, before),
    )
    assert loser is None
    _assert_admission(clinic, actors[first], bodies[first], keys[first], winner)
    after = admission_effects(clinic)
    _admission_delta(before, after, confirmation=True)
    _assert_waiting_unchanged(before, after, cases[second])
    identifier = approvals[second]["id"]
    assert _case_row(after, "doctor_admission_confirmations", identifier) == _case_row(
        before, "doctor_admission_confirmations", identifier
    )
    assert not any(
        row["idempotency_key"] == keys[second] for row in after["idempotency_receipts"]
    )
    assert sum(row["status"] == "In Examination" for row in after["appointments"]) == 2


@pytest.mark.parametrize("mode", ["OPEN", "EXACT_TIME"], ids=["date-only", "timed"])
def test_preferential_followup_holiday_requires_ordinary_calendar_permission(
    followup_clinic, mode
):
    clinic = followup_clinic
    source = completed_source(clinic)
    day = source["day"] + timedelta(days=2)
    timed = mode == "EXACT_TIME"
    config = _config(
        mode=mode,
        working_weekdays=[],
        weekly_work_periods=[],
        holidays=[day.isoformat()],
        holiday_booking_enabled=timed,
    )
    interval = (
        {
            field: datetime.combine(day, bound, CAIRO).isoformat()
            for field, bound in (("starts_at", time(9)), ("ends_at", time(9, 30)))
        }
        if timed
        else {}
    )
    denied_schedule = publish_signed_schedule(clinic, config, revision=3)
    body = followup_body(
        source,
        offset=2,
        expected_schedule_revision=denied_schedule["schedule_revision"],
        **interval,
    )
    before = effects(clinic)
    key = str(uuid4())
    status, reply = booking_request(clinic, clinic.receptionist, body=body, key=key)
    assert status == 409, reply
    assert set(reply) == {"error"}
    assert effects(clinic) == before

    config["holiday_booking_enabled"] = True
    if timed:
        config["override_work_periods"] = [
            {"service_date": day.isoformat(), "starts_at": "09:00", "ends_at": "10:00"}
        ]
        config["manual_slots_by_date"] = {
            day.isoformat(): [{"starts_at": "09:00", "ends_at": "09:30"}]
        }
    enabled = publish_signed_schedule(
        clinic, config, revision=denied_schedule["schedule_revision"]
    )
    body["expected_schedule_revision"] = enabled["schedule_revision"]
    before = effects(clinic)
    status, reply = booking_request(clinic, clinic.receptionist, body=body, key=key)
    assert status == 201, reply
    booked = reply["data"]
    assert (
        booked["status"],
        booked["service_type"],
        booked["classification"],
        booked["service_date"],
        booked["booking_mode"],
    ) == ("Booked", "FOLLOW_UP", "ROUTINE", day.isoformat(), mode)
    for field in ("starts_at", "ends_at"):
        if timed:
            assert datetime.fromisoformat(booked[field]) == datetime.fromisoformat(
                interval[field]
            )
        else:
            assert booked[field] is None
    claim = claim_record(clinic, booked["id"])
    assert (
        claim["state"],
        claim["source_visit_id"],
        claim["source_appointment_id"],
    ) == ("ACTIVE", source["visit"], source["appointment"])
    assert (claim["base_egp"], claim["net_egp"]) == (Decimal("30.00"), Decimal("30.00"))
    assert claim["policy_snapshot"]["actor_staff_id"] == clinic.receptionist.staff_id
    after = effects(clinic)
    for table in (
        "queue_days",
        "queue_entries",
        "visits",
        "clinical_revisions",
        "clinical_audit",
        "completion_attestations",
    ):
        assert after[table] == before[table], table
    for table in (
        "appointments",
        "appointment_number_assignments",
        "appointment_price_snapshots",
        "appointment_history",
        "followup_claims",
        "outbox_events",
        "idempotency_receipts",
    ):
        assert len(after[table]) == len(before[table]) + 1, table
        assert all(row in after[table] for row in before[table]), table
    assert booking_request(clinic, clinic.receptionist, body=body, key=key) == (
        201,
        reply,
    )
    assert effects(clinic) == after


@pytest.mark.parametrize("role", ["receptionist", "manager"])
@pytest.mark.parametrize("archive_first", [True, False])
def test_signed_archive_and_new_id_booking_both_orders(
    booking_clinic, role, archive_first
):
    clinic = booking_clinic
    archive_actor = clinic.receptionist
    if role == "manager":
        _owner_changes_manager(clinic, True, 0)
        archive_actor = _fresh_receptionist_session(clinic, 1)
    patient = new_patient(clinic)
    body, key = booking_body(patient), uuid4().hex
    command = BookAppointment.model_validate(body)
    before = effects(clinic)

    @contextmanager
    def booking():
        with signed_test_transaction(
            clinic,
            clinic.owner,
            method="POST",
            path="/v1/appointments",
            purpose="APPOINTMENT_BOOKING",
            body=body,
            key=key,
        ) as (connection, actor):
            yield connection, lambda: book_appointment(connection, actor, command, key)

    archive = partial(_archive, clinic, patient, archive_actor)

    def checkpoint(_observer):
        assert effects(clinic) == before

    if archive_first:
        archived, booked = _ordered_race(
            clinic,
            archive,
            booking,
            denial="ARCHIVED",
            checkpoint=checkpoint,
        )
        assert booked is None
        assert booking_effects(clinic) == (0,) * 8
    else:
        booked, archived = _ordered_race(
            clinic, booking, archive, checkpoint=checkpoint
        )
        assert booked["number"] == 1 and booked["status"] == "Booked"
        assert booking_effects(clinic) == (1,) * 8
    assert archived["id"] == str(patient) and archived["archived"] is True
    assert archived["lifecycle_revision"] == 1
    after = effects(clinic)
    additions = (
        {}
        if archive_first
        else {
            table: 1
            for table in (
                "appointments",
                "appointment_day_counters",
                "appointment_number_assignments",
                "appointment_price_snapshots",
                "appointment_history",
                "outbox_events",
                "idempotency_receipts",
            )
        }
    )
    additions["sensitive_audit"] = 1 if archive_first else 2
    for table in before:
        if table == "patients":
            assert len(after[table]) == len(before[table]) == 1
            assert after[table][0]["archived"] is True
            assert after[table][0]["lifecycle_revision"] == 1
            assert {
                k: v
                for k, v in after[table][0].items()
                if k
                not in {"archived", "archived_at", "lifecycle_revision", "updated_at"}
            } == {
                k: v
                for k, v in before[table][0].items()
                if k
                not in {"archived", "archived_at", "lifecycle_revision", "updated_at"}
            }
        else:
            assert len(after[table]) == len(before[table]) + additions.get(table, 0), (
                table
            )
            assert all(row in after[table] for row in before[table]), table
    with clinic.migration.connect() as connection:
        assert connection.execute(
            text("""
            SELECT actor_staff_id, actor_role, reason,
                   before_state->>'archived', before_state->>'lifecycle_revision',
                   after_state->>'archived', after_state->>'lifecycle_revision'
            FROM public.sensitive_audit WHERE organization_id=:tenant AND action='patients.archive'
              AND after_state->>'patient_id'=:patient
        """),
            {"tenant": clinic.tenant, "patient": str(patient)},
        ).all() == [
            (
                UUID(archive_actor.staff_id),
                "RECEPTIONIST",
                "CON-41 synthetic archive",
                "false",
                "0",
                "true",
                "1",
            )
        ]
    status, reply = booking_request(clinic, clinic.owner, body=body, key=key)
    if archive_first:
        assert status == 409 and "data" not in reply
    else:
        assert status == 201 and reply["data"] == booked
        assert (
            booked["patient_id"],
            booked["revision"],
            booked["base_egp"],
            booked["net_egp"],
        ) == (str(patient), 0, "100.00", "100.00")
        with clinic.migration.connect() as connection:
            assert connection.execute(
                text("""
                    SELECT a.current_number, n.number, s.base_egp, s.net_egp,
                           h.action, h.appointment_revision, h.actor_staff_id,
                           h.actor_role, a.patient_id
                    FROM public.appointments a
                    JOIN public.appointment_number_assignments n ON n.id=a.current_assignment_id
                    JOIN public.appointment_price_snapshots s ON s.appointment_id=a.id
                    JOIN public.appointment_history h ON h.appointment_id=a.id
                    WHERE a.organization_id=:tenant AND a.id=:id
                """),
                {"tenant": clinic.tenant, "id": UUID(booked["id"])},
            ).one() == (
                1,
                1,
                Decimal("100.00"),
                Decimal("100.00"),
                "CREATED",
                0,
                UUID(clinic.owner.staff_id),
                "DOCTOR_OWNER",
                patient,
            )
        event = next(
            row for row in after["outbox_events"] if row not in before["outbox_events"]
        )
        assert (event["event_type"], event["aggregate_id"], event["payload"]) == (
            "APPOINTMENT_BOOKED",
            booked["id"],
            {"appointment_id": booked["id"]},
        )
        receipt = next(
            row
            for row in after["idempotency_receipts"]
            if row not in before["idempotency_receipts"]
        )
        assert (
            receipt["staff_id"],
            receipt["operation"],
            receipt["idempotency_key"],
            receipt["result_revision"],
            receipt["result_projection"],
        ) == (
            clinic.owner.staff_id,
            "appointments.book",
            key,
            0,
            booked,
        )
        audit = next(
            row
            for row in after["sensitive_audit"]
            if row not in before["sensitive_audit"]
            and row["action"] == "appointments.book"
        )
        assert (audit["actor_staff_id"], audit["actor_role"], audit["after_state"]) == (
            clinic.owner.staff_id,
            "DOCTOR_OWNER",
            {"appointment_id": booked["id"], "revision": 0},
        )
    assert effects(clinic) == after
