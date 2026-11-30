"""T053: remaining persisted admission and Follow-up holiday interactions."""

from datetime import datetime, time, timedelta
from decimal import Decimal
from functools import partial
from uuid import uuid4

import pytest
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_booking import booking_request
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
from test_w3_checkin_races import _ordered_race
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
