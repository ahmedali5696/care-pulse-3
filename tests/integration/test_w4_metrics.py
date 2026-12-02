"""T066: literal reporting reconciliation through actual signed PostgreSQL reads."""

from contextlib import contextmanager
from datetime import UTC, date, datetime, time, timedelta
from urllib.parse import urlencode
from uuid import UUID, uuid4

import pytest
from carepulse.db import transaction
from carepulse.identity.contracts import ContractError
from carepulse.identity.signing import canonical_query
from runtime_identity_fixture import signed_test_transaction
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_appointment_persistence import (
    _activate_clinic,
    _patient,
    _persist_with_status,
)
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_booking import new_patient
from test_followups import followup_body
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_pricing import _fresh_receptionist_session, _owner_changes_manager
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_schedule import CAIRO
from test_w3_admission import admit_body, admit_request
from test_w3_cancel_replace import book_case, cancel_body, change_request, replace_body
from test_w3_checkin import _seed_booked, queue_request
from test_w3_intake import _policy_revision, intake_body, intake_request
from test_w3_intake import intake_clinic as intake_clinic  # noqa: PLC0414
from test_w3_reconciliation import _body as absence_body
from test_w3_reconciliation import _request as absence_request
from test_w3_reschedule import move_body, move_request
from test_w3_visits import detail, effects, terminal_body, visit_request

METRICS = (
    "TODAY_BOOKINGS_TOTAL",
    "TODAY_BOOKED_CURRENT",
    "TODAY_WAITING",
    "TODAY_IN_EXAMINATION",
    "TODAY_COMPLETED",
    "TODAY_CANCELLED_SERVICE",
    "TODAY_NO_SHOW",
    "GROSS_SCHEDULED_APPOINTMENTS",
    "CANCELLATION_EVENTS",
    "COMPLETED_EXAMINATION_VALUE_EGP",
    "PATIENT_FLOW",
    "UNIQUE_PATIENTS_SERVED",
)
STATUSES = ["Booked", "Waiting", "In Examination", "Completed", "Cancelled", "No-show"]
BASES = (
    *("CAIRO_SERVICE_DATE",) * 7,
    "CAIRO_HISTORICAL_SERVICE_DATE",
    "CAIRO_EVENT_DATE",
    "CAIRO_SERVICE_DATE",
    "CAIRO_ADMISSION_EVENT_DATE",
    "CAIRO_SERVICE_DATE",
)
ROUTES = {
    "dictionary": ("/v1/metrics/dictionary", "METRIC_DICTIONARY_READ"),
    "dashboard": ("/v1/dashboard", "DASHBOARD_READ"),
    "trends": ("/v1/reports/trends", "REPORT_TRENDS_READ"),
    "throughput": ("/v1/reports/throughput", "REPORT_THROUGHPUT_READ"),
}


@pytest.fixture(autouse=True)
def report_policy(monkeypatch):
    monkeypatch.setenv("CP_REPORT_TRENDS_MAX_DAYS", "400")
    monkeypatch.setenv("CP_REPORT_THROUGHPUT_MAX_SECONDS", "34560000")


def _report(clinic, actor, route, **query):
    path, purpose = ROUTES[route]
    status, reply = queue_request(
        clinic, actor, method="GET", path=path, purpose=purpose, query=query
    )
    assert status == 200, reply
    assert set(reply) == {"data", "revision"} and reply["revision"] == 0
    projection = reply["data"]
    assert projection["dictionary_version"] == 1
    assert projection["as_of"].endswith("Z")
    assert datetime.fromisoformat(projection.pop("as_of")).utcoffset() == timedelta(0)
    return projection


def _dashboard(clinic, actor, day, expected):
    assert _report(clinic, actor, "dashboard", service_date=day.isoformat()) == {
        "dictionary_version": 1,
        "service_date": day.isoformat(),
        "metrics": dict(zip(METRICS, expected, strict=True)),
    }


def _trend(clinic, actor, metric, bucket, start, end, expected):
    assert _report(
        clinic,
        actor,
        "trends",
        metric=metric,
        bucket=bucket,
        start_date=start,
        end_date=end,
    ) == {
        "dictionary_version": 1,
        "metric": metric,
        "bucket": bucket,
        "basis": BASES[METRICS.index(metric)],
        "start_date": start,
        "end_date": end,
        "buckets": [{"date": day, "value": value} for day, value in expected],
    }


def _throughput(clinic, actor, start, end, expected):
    assert _report(
        clinic, actor, "throughput", start_at=start, end_at=end, bucket="day"
    ) == {
        "dictionary_version": 1,
        "metric": "PATIENT_FLOW",
        "bucket": "day",
        "basis": "CAIRO_ADMISSION_EVENT_DATE",
        "start_at": start,
        "end_at": end,
        "buckets": [{"date": day, "value": value} for day, value in expected],
    }


def _assert_dictionary(clinic, actor):
    projection = _report(clinic, actor, "dictionary")
    assert set(projection) == {"dictionary_version", "definitions"}
    entries = projection["definitions"]
    assert [entry["id"] for entry in entries] == [*METRICS, "WEEKLY_MONTHLY_TRENDS"]
    expected = [
        ("appointments", "Appointment", STATUSES, "CAIRO_SERVICE_DATE", False, "zero"),
        *[
            (
                "appointments",
                "Appointment",
                [status],
                "CAIRO_SERVICE_DATE",
                False,
                "zero",
            )
            for status in STATUSES
        ],
        (
            "appointments",
            "AppointmentNumberAssignment",
            STATUSES,
            "CAIRO_HISTORICAL_SERVICE_DATE",
            False,
            "zero",
        ),
        (
            "cancellation_actions",
            "SensitiveAudit",
            ["Cancelled"],
            "CAIRO_EVENT_DATE",
            False,
            "zero",
        ),
        (
            "EGP",
            "AppointmentPriceSnapshot",
            ["Completed"],
            "CAIRO_SERVICE_DATE",
            False,
            "0.00",
        ),
        ("admissions", "Visit", [], "CAIRO_ADMISSION_EVENT_DATE", False, "zero"),
        ("patients", "Appointment", ["Completed"], "CAIRO_SERVICE_DATE", True, "zero"),
        (
            "base_metric_unit",
            "SelectedBaseMetric",
            [],
            "BASE_METRIC_BASIS",
            False,
            "base_metric_empty_population",
        ),
    ]
    semantics = [
        ("retained cancelled originals", "Distinct qualifying Appointment IDs"),
        *[("moved-away IDs", "Distinct qualifying Appointment IDs")] * 6,
        ("including moved-away IDs", "Distinct historically assigned Appointment IDs"),
        ("exclude outbox copies", "Distinct cancellation action IDs"),
        (
            "preferential Follow-up",
            "Sum of frozen net EGP; completed service value, not collected cash",
        ),
        ("repeated admissions", "Distinct admitted Visit IDs"),
        ("each Patient once", "Distinct served Patient IDs"),
        ("weeks start Saturday", "Selected base metric per calendar bucket"),
    ]
    for entry, definition, (replacement, numerator) in zip(
        entries, expected, semantics, strict=True
    ):
        assert set(entry) == {
            "id",
            "unit",
            "source_entity",
            "included_statuses",
            "date_basis",
            "replacement_treatment",
            "numerator",
            "denominator",
            "empty_population",
            "optional",
        }
        assert (
            tuple(
                entry[key]
                for key in (
                    "unit",
                    "source_entity",
                    "included_statuses",
                    "date_basis",
                    "optional",
                    "empty_population",
                )
            )
            == definition
        )
        assert replacement in entry["replacement_treatment"]
        assert entry["numerator"] == numerator and entry["denominator"] is None


@contextmanager
def _historical_clock(connection):
    """Backdate only immutable fixture history; restore the real trigger before commit."""
    original = connection.scalar(
        text(
            "SELECT pg_get_functiondef('public.guard_appointment_history_insert()'::regprocedure)"
        )
    )
    marker = "NEW.occurred_at := date_trunc('second', clock_timestamp());"
    assert original.count(marker) == 1
    connection.exec_driver_sql(
        original.replace(
            marker,
            """NEW.occurred_at := date_trunc('second', COALESCE(
            NULLIF(current_setting('cp.b26_fixture_time', true), '')::timestamptz,
            clock_timestamp()));""",
        ),
        execution_options={"no_parameters": True},
    )
    yield
    connection.exec_driver_sql(original, execution_options={"no_parameters": True})


def _historical_appointment(
    connection, clinic, patient, day, moment, status="Completed"
):
    connection.execute(
        text("SELECT set_config('cp.b26_fixture_time', :moment, true)"),
        {"moment": moment},
    )
    saved = _persist_with_status(
        connection,
        clinic.tenant,
        patient,
        UUID(clinic.owner.staff_id),
        status,
        service_date=day,
    )
    visit = connection.scalar(
        text(
            "SELECT id FROM public.visits WHERE organization_id=:tenant AND appointment_id=:id"
        ),
        {"tenant": clinic.tenant, "id": UUID(saved["id"])},
    )
    return saved, visit


def _admit_waiting(clinic, appointment, day, lane="MAIN"):
    body = admit_body(
        clinic,
        {
            "appointment_id": str(appointment),
            "service_date": day.isoformat(),
            "lane": lane,
        },
        physical_presence_confirmed=True,
    )
    status, reply = admit_request(clinic, clinic.owner, body)
    assert status == 200, reply
    return UUID(reply["data"]["visit_id"])


def _terminal(clinic, visit, operation="complete"):
    status, reply = visit_request(
        clinic,
        clinic.owner,
        visit,
        operation,
        terminal_body(detail(clinic, visit), cancel=operation == "cancel"),
    )
    assert status == 200, reply


def _intake(clinic, patient, day, kind="routine", **overrides):
    status, reply = intake_request(
        clinic,
        clinic.receptionist,
        kind,
        intake_body(clinic, patient, kind, **overrides),
    )
    assert status == 201, reply
    assert reply["data"]["service_date"] == day.isoformat()
    return reply["data"]["id"]


def _foreign_completed(clinic, day):
    with clinic.migration.begin() as connection:
        operator = connection.scalar(
            text(
                "SELECT created_by_operator_id FROM public.organizations WHERE id=:tenant"
            ),
            {"tenant": clinic.other},
        )
        doctor = _activate_clinic(connection, clinic.other, operator)
    with transaction(clinic.migration, clinic.other) as connection:
        for _ in range(2):
            _persist_with_status(
                connection,
                clinic.other,
                _patient(connection, clinic.other),
                doctor,
                "Completed",
                service_date=day,
            )


def test_signed_lifecycle_reconciles_all_metrics_and_staff_roles(intake_clinic):
    clinic = intake_clinic
    today = datetime.now(CAIRO).date()
    prior, tomorrow = today - timedelta(days=1), today + timedelta(days=1)
    # Historical admission followed by a real current completion crosses midnight.
    old_instant = f"{prior.isoformat()}T23:59:59"
    with (
        transaction(clinic.migration, clinic.tenant) as connection,
        _historical_clock(connection),
    ):
        historical_at = (
            datetime.fromisoformat(old_instant).replace(tzinfo=CAIRO).isoformat()
        )
        repeat_patient = _patient(connection, clinic.tenant)
        _, source_visit = _historical_appointment(
            connection, clinic, repeat_patient, prior, historical_at
        )
        _, overnight_visit = _historical_appointment(
            connection,
            clinic,
            _patient(connection, clinic.tenant),
            prior,
            historical_at,
            status="In Examination",
        )
        _historical_appointment(
            connection,
            clinic,
            _patient(connection, clinic.tenant),
            prior,
            historical_at,
            status="Waiting",
        )
    _terminal(clinic, overnight_visit)

    absent = _seed_booked(clinic, new_patient(clinic), prior)["id"]
    assert (
        absence_request(clinic, clinic.owner, absent, absence_body(), uuid4().hex)[0]
        == 200
    )
    cancelled_prior = _seed_booked(clinic, new_patient(clinic), prior)["id"]
    assert (
        change_request(
            clinic,
            clinic.owner,
            cancelled_prior,
            "cancel",
            cancel_body(clinic, cancelled_prior),
        )[0]
        == 200
    )

    original = book_case(clinic, waiting=True)
    status, replacement = change_request(
        clinic,
        clinic.receptionist,
        original,
        "replace-urgent",
        replace_body(clinic, original),
    )
    assert status == 201, replacement
    replacement_id = replacement["data"]["replacement_appointment_id"]
    assert replacement_id != original
    _terminal(clinic, _admit_waiting(clinic, replacement_id, today))

    moved = book_case(clinic)
    status, moved_reply = move_request(
        clinic, clinic.receptionist, moved, move_body(clinic, moved, tomorrow)
    )
    assert status == 200 and moved_reply["data"]["appointment_id"] == moved, moved_reply
    free = _intake(
        clinic,
        new_patient(clinic),
        today,
        "emergency",
        expected_net_egp="0.00",
        discount={
            "discount_type": "PERCENT",
            "discount_value": "100",
            "discount_reason": "Synthetic free examination",
        },
    )
    _terminal(clinic, _admit_waiting(clinic, free, today, "EMERGENCY"))

    followup = followup_body(
        {"patient": repeat_patient, "visit": source_visit, "day": prior},
        offset=1,
        physical_presence_confirmed=True,
        expected_price_revision=_policy_revision(clinic, "PRICE"),
        expected_schedule_revision=_policy_revision(clinic, "SCHEDULE"),
    )
    status, followup_reply = intake_request(
        clinic, clinic.receptionist, "routine", followup
    )
    assert status == 201, followup_reply
    assert followup_reply["data"]["service_type"] == "FOLLOW_UP"
    _terminal(clinic, _admit_waiting(clinic, followup_reply["data"]["id"], today))

    cancelled_visit = _admit_waiting(clinic, book_case(clinic, waiting=True), today)
    _terminal(clinic, cancelled_visit, "cancel")
    _admit_waiting(clinic, book_case(clinic, waiting=True), today)
    book_case(clinic, waiting=True)
    book_case(clinic)
    _foreign_completed(clinic, today)

    before = effects(clinic)
    foreign_before = effects(clinic, tenant=clinic.other)
    # The two old Completed records are retained on their original service day.
    prior_vector = (5, 0, 1, 0, 2, 1, 1, 5, 0, "200.00", 2, 2)
    today_vector = (8, 1, 1, 1, 3, 2, 0, 9, 3, "180.00", 5, 3)
    tomorrow_vector = (1, 1, 0, 0, 0, 0, 0, 1, 0, "0.00", 0, 0)
    empty = (0, 0, 0, 0, 0, 0, 0, 0, 0, "0.00", 0, 0)
    start_at = (
        datetime.combine(today, time.min, CAIRO)
        .astimezone(UTC)
        .strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    end_at = (
        datetime.combine(tomorrow, time.min, CAIRO)
        .astimezone(UTC)
        .strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    _dashboard(clinic, clinic.owner, prior, prior_vector)
    _dashboard(clinic, clinic.owner, tomorrow, tomorrow_vector)
    _dashboard(clinic, clinic.owner, tomorrow + timedelta(days=1), empty)
    for actor in (clinic.owner, clinic.receptionist):
        _assert_dictionary(clinic, actor)
        _dashboard(clinic, actor, today, today_vector)
        _throughput(clinic, actor, start_at, end_at, [(today.isoformat(), 5)])
        for metric, previous, current, following in zip(
            METRICS, prior_vector, today_vector, tomorrow_vector, strict=True
        ):
            _trend(
                clinic,
                actor,
                metric,
                "day",
                prior.isoformat(),
                (tomorrow + timedelta(days=1)).isoformat(),
                [
                    (prior.isoformat(), previous),
                    (today.isoformat(), current),
                    (tomorrow.isoformat(), following),
                ],
            )
    assert effects(clinic) == before
    assert effects(clinic, tenant=clinic.other) == foreign_before

    _owner_changes_manager(clinic, True, 0)
    manager = _fresh_receptionist_session(clinic, 1)
    before_manager = effects(clinic)
    _assert_dictionary(clinic, manager)
    _dashboard(clinic, manager, today, today_vector)
    _throughput(clinic, manager, start_at, end_at, [(today.isoformat(), 5)])
    _trend(
        clinic,
        manager,
        "COMPLETED_EXAMINATION_VALUE_EGP",
        "day",
        today.isoformat(),
        tomorrow.isoformat(),
        [(today.isoformat(), "180.00")],
    )
    assert effects(clinic) == before_manager
    assert effects(clinic, tenant=clinic.other) == foreign_before


def test_calendar_buckets_use_cairo_local_boundaries_and_distinct_patient_population(
    booking_clinic,
):
    clinic = booking_clinic
    # Both sides of leap/month/year, a Saturday boundary and Cairo's spring/fall DST.
    moments = (
        ("2024-02-28", "2024-02-28T21:59:59Z"),
        ("2024-02-29", "2024-02-28T22:00:00Z"),
        ("2024-03-01", "2024-02-29T22:00:00Z"),
        ("2024-04-25", "2024-04-25T21:59:59Z"),
        ("2024-04-24", "2024-04-25T22:00:00Z"),
        ("2024-04-26", "2024-04-26T20:59:59Z"),
        ("2024-04-27", "2024-04-26T21:00:00Z"),
        ("2024-10-31", "2024-10-31T20:59:59Z"),
        ("2024-10-31", "2024-10-31T21:00:00Z"),
        ("2024-11-01", "2024-10-31T22:00:00Z"),
        ("2024-11-01", "2024-11-01T21:59:59Z"),
        ("2024-11-02", "2024-11-01T22:00:00Z"),
        ("2024-12-31", "2024-12-31T21:59:59Z"),
        ("2025-01-01", "2024-12-31T22:00:00Z"),
        ("2026-11-27", "2026-11-27T21:59:59Z"),
        ("2026-11-28", "2026-11-27T22:00:00Z"),
        ("2026-11-29", "2026-11-28T22:00:00Z"),
    )
    with (
        transaction(clinic.migration, clinic.tenant) as connection,
        _historical_clock(connection),
    ):
        repeated = _patient(connection, clinic.tenant)
        for index, (day, instant) in enumerate(moments):
            patient = repeated if index < 2 else _patient(connection, clinic.tenant)
            _, visit = _historical_appointment(
                connection, clinic, patient, date.fromisoformat(day), instant
            )
            assert connection.scalar(
                text("SELECT admitted_at FROM public.visits WHERE id=:visit"),
                {"visit": visit},
            ) == datetime.fromisoformat(instant)
    before = effects(clinic)
    actor = clinic.receptionist
    _trend(
        clinic,
        actor,
        "PATIENT_FLOW",
        "week",
        "2024-02-28",
        "2024-03-02",
        [("2024-02-24", 3)],
    )
    _trend(
        clinic,
        actor,
        "UNIQUE_PATIENTS_SERVED",
        "week",
        "2024-02-28",
        "2024-03-02",
        [("2024-02-24", 2)],
    )
    _trend(
        clinic,
        actor,
        "COMPLETED_EXAMINATION_VALUE_EGP",
        "month",
        "2024-02-28",
        "2024-03-02",
        [("2024-02-01", "200.00"), ("2024-03-01", "100.00")],
    )
    _trend(
        clinic,
        actor,
        "PATIENT_FLOW",
        "month",
        "2024-12-31",
        "2025-01-02",
        [("2024-12-01", 1), ("2025-01-01", 1)],
    )
    _trend(
        clinic,
        actor,
        "PATIENT_FLOW",
        "week",
        "2026-11-21",
        "2026-11-28",
        [("2026-11-21", 1)],
    )
    _trend(
        clinic,
        actor,
        "PATIENT_FLOW",
        "week",
        "2026-11-27",
        "2026-11-29",
        [("2026-11-21", 1), ("2026-11-28", 1)],
    )
    _trend(
        clinic,
        actor,
        "PATIENT_FLOW",
        "week",
        "2024-04-20",
        "2024-04-27",
        [("2024-04-20", 3)],
    )
    _trend(
        clinic,
        actor,
        "PATIENT_FLOW",
        "week",
        "2024-10-26",
        "2024-11-02",
        [("2024-10-26", 4)],
    )
    _throughput(
        clinic,
        actor,
        "2026-11-27T22:00:00Z",
        "2026-11-28T22:00:00Z",
        [("2026-11-28", 1)],
    )
    _throughput(
        clinic,
        actor,
        "2026-11-28T22:00:00Z",
        "2026-11-28T22:00:01Z",
        [("2026-11-29", 1)],
    )
    _throughput(
        clinic,
        actor,
        "2024-04-25T21:59:59Z",
        "2024-04-25T22:00:01Z",
        [("2024-04-25", 1), ("2024-04-26", 1)],
    )
    _dashboard(
        clinic, actor, date(2024, 4, 24), (1, 0, 0, 0, 1, 0, 0, 1, 0, "100.00", 0, 1)
    )
    _dashboard(
        clinic, actor, date(2024, 4, 26), (1, 0, 0, 0, 1, 0, 0, 1, 0, "100.00", 2, 1)
    )
    _throughput(
        clinic,
        actor,
        "2024-10-31T20:59:59Z",
        "2024-10-31T22:00:01Z",
        [("2024-10-31", 2), ("2024-11-01", 1)],
    )
    _trend(
        clinic,
        actor,
        "PATIENT_FLOW",
        "day",
        "2024-02-28",
        "2024-03-03",
        [("2024-02-28", 1), ("2024-02-29", 1), ("2024-03-01", 1), ("2024-03-02", 0)],
    )
    assert effects(clinic) == before


def test_actual_login_projection_acl_and_missing_private_range(
    booking_clinic, role_engine
):
    clinic = booking_clinic
    today = datetime.now(CAIRO).date()
    query = canonical_query(urlencode({"service_date": today.isoformat()}))
    _seed_booked(clinic, new_patient(clinic), today)
    with transaction(clinic.migration, clinic.tenant) as connection:
        _persist_with_status(
            connection,
            clinic.tenant,
            _patient(connection, clinic.tenant),
            UUID(clinic.owner.staff_id),
            "Completed",
            service_date=today,
        )
    before = effects(clinic)
    with signed_test_transaction(
        clinic,
        clinic.receptionist,
        method="GET",
        path="/v1/dashboard",
        purpose="DASHBOARD_READ",
        query=query,
    ) as (connection, _):
        assert connection.scalar(text("SELECT session_user")) == "carepulse_api"
        projection = connection.scalar(text("SELECT public.f01_b26_report()"))
        assert projection["organization_id"] == str(clinic.tenant)
        assert projection["metrics"]["TODAY_BOOKED_CURRENT"] == 1
        assert not connection.scalar(
            text(
                "SELECT has_function_privilege(session_user,'public.f01_b26_scope()','EXECUTE')"
            )
        )
        for relation in (
            "appointments",
            "appointment_price_snapshots",
            "visits",
            "appointment_history",
            "sensitive_audit",
        ):
            try:
                with connection.begin_nested():
                    count = connection.scalar(
                        text(f"SELECT count(*) FROM public.{relation}")
                    )
            except DBAPIError as denied:
                assert denied.orig.sqlstate == "42501"
            else:
                assert count == 0, relation
    with clinic.runtime.begin() as connection:
        with pytest.raises(DBAPIError) as denied, connection.begin_nested():
            connection.scalar(text("SELECT public.f01_b26_report()"))
        assert denied.value.orig.sqlstate == "42501"
    with signed_test_transaction(
        clinic,
        clinic.owner,
        method="GET",
        path="/v1/appointments",
        purpose="APPOINTMENT_BOOKING",
    ) as (connection, _):
        with pytest.raises(DBAPIError) as denied, connection.begin_nested():
            connection.scalar(text("SELECT public.f01_b26_report()"))
        assert denied.value.orig.sqlstate == "42501"
    for role in (
        "carepulse_web",
        "carepulse_worker",
        "carepulse_operator",
        "carepulse_gate",
    ):
        engine = role_engine(role)
        try:
            with engine.begin() as connection:
                assert connection.scalar(text("SELECT session_user")) == role
                with pytest.raises(DBAPIError) as denied, connection.begin_nested():
                    connection.scalar(text("SELECT public.f01_b26_report()"))
                assert denied.value.orig.sqlstate == "42501"
        finally:
            engine.dispose()
    for path, purpose, rejected_query in (
        ("/v1/metrics/dictionary", "METRIC_DICTIONARY_READ", "service_date=2026-11-27"),
        ("/v1/dashboard", "DASHBOARD_READ", "service_date=2026-02-30"),
        (
            "/v1/dashboard",
            "DASHBOARD_READ",
            "service_date=2026-11-27&service_date=2026-11-27",
        ),
        (
            "/v1/reports/trends",
            "REPORT_TRENDS_READ",
            "bucket=day&end_date=2027-02-06&metric=PATIENT_FLOW&start_date=2025-11-27",
        ),
        (
            "/v1/reports/throughput",
            "REPORT_THROUGHPUT_READ",
            "bucket=day&end_at=2026-11-28T22%3A00%3A00Z&start_at=2026-11-27T24%3A00%3A00Z",
        ),
    ):
        with (
            pytest.raises(ContractError) as denied,
            signed_test_transaction(
                clinic,
                clinic.receptionist,
                method="GET",
                path=path,
                purpose=purpose,
                query=rejected_query,
            ),
        ):
            pytest.fail("Invalid selectors activated a report scope")
        assert denied.value.status_code == 403
    with clinic.migration.begin() as connection:
        connection.execute(text("SET LOCAL ROLE carepulse_identity_owner"))
        old_limits = connection.execute(
            text(
                "SELECT report_trends_max_days, report_throughput_max_seconds "
                "FROM f01_private.policy WHERE singleton"
            )
        ).one()
        assert old_limits == (400, 34560000)
        connection.execute(
            text(
                "UPDATE f01_private.policy SET report_trends_max_days=NULL, "
                "report_throughput_max_seconds=NULL WHERE singleton"
            )
        )
    try:
        for path, purpose, valid_query in (
            (
                "/v1/reports/trends",
                "REPORT_TRENDS_READ",
                "bucket=day&end_date=2026-11-28&metric=PATIENT_FLOW&start_date=2026-11-27",
            ),
            (
                "/v1/reports/throughput",
                "REPORT_THROUGHPUT_READ",
                "bucket=day&end_at=2026-11-28T22%3A00%3A00Z&start_at=2026-11-27T22%3A00%3A00Z",
            ),
        ):
            with (
                pytest.raises(ContractError) as denied,
                signed_test_transaction(
                    clinic,
                    clinic.receptionist,
                    method="GET",
                    path=path,
                    purpose=purpose,
                    query=valid_query,
                ),
            ):
                pytest.fail("Missing private policy activated a report scope")
            assert denied.value.status_code == 403
        _dashboard(
            clinic, clinic.owner, today, (2, 1, 0, 0, 1, 0, 0, 2, 0, "100.00", 1, 1)
        )
    finally:
        with clinic.migration.begin() as connection:
            connection.execute(text("SET LOCAL ROLE carepulse_identity_owner"))
            connection.execute(
                text(
                    "UPDATE f01_private.policy SET report_trends_max_days=:days, "
                    "report_throughput_max_seconds=:seconds WHERE singleton"
                ),
                {"days": old_limits[0], "seconds": old_limits[1]},
            )
    assert effects(clinic) == before
