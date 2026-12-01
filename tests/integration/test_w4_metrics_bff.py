"""T067: actual signed reporting boundaries and ordered PostgreSQL snapshots."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from hmac import new
from pathlib import Path
from time import monotonic, sleep
from types import SimpleNamespace
from urllib.parse import urlencode
from uuid import UUID, uuid4

import pytest
from carepulse.config import _load_policy
from carepulse.identity.signing import (
    PROTOCOL_VERSION,
    CanonicalEnvelope,
    canonical_payload,
    canonical_query,
)
from carepulse.provisioning.operators import authenticate_operator
from runtime_identity_fixture import db_proof_headers, signed_test_transaction
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_patients import browser_request
from test_patients import invited_patients as invited_patients  # noqa: PLC0414
from test_pricing import _patch as pricing_patch
from test_sessions import _database
from test_w3_cancel_replace_bff import _book, _configure, _state
from test_w3_reschedule_races import move_transaction
from test_w3_visit_bff import _admitted_visit
from test_w4_events_bff import _change_staff
from test_w4_files_bff import _denied, _http, _invite_manager, _live_owner, _public

DICTIONARY = "/metrics/dictionary"
DASHBOARD = "/dashboard"
TRENDS = "/reports/trends"
THROUGHPUT = "/reports/throughput"
PURPOSES = {
    DICTIONARY: "METRIC_DICTIONARY_READ",
    DASHBOARD: "DASHBOARD_READ",
    TRENDS: "REPORT_TRENDS_READ",
    THROUGHPUT: "REPORT_THROUGHPUT_READ",
}
MONEY = "COMPLETED_EXAMINATION_VALUE_EGP"
GROSS = "TODAY_BOOKINGS_TOTAL"
HISTORICAL = "GROSS_SCHEDULED_APPOINTMENTS"
BASE = {
    GROSS,
    "TODAY_BOOKED_CURRENT",
    "TODAY_WAITING",
    "TODAY_IN_EXAMINATION",
    "TODAY_COMPLETED",
    "TODAY_CANCELLED_SERVICE",
    "TODAY_NO_SHOW",
    HISTORICAL,
    "CANCELLATION_EVENTS",
    MONEY,
    "PATIENT_FLOW",
    "UNIQUE_PATIENTS_SERVED",
}
EXAMPLE_TREND = (
    "start_date=2026-11-21&end_date=2026-11-28&metric=TODAY_BOOKINGS_TOTAL&bucket=day"
)
EXAMPLE_FLOW = "start_at=2026-11-27T22:00:00Z&end_at=2026-11-28T22:00:00Z&bucket=day"
EXAMPLE_DAY = "service_date=2026-11-28"
NARRATIVE = "Synthetic T067 private diagnosis"


def _target(path, query=""):
    return path + ("?" + query if query else "")


def _read(cookie, path, query=""):
    return _public(cookie, "/api" + _target(path, query))


def _projection(response, fields):
    status, headers, raw = response
    assert status == 200, raw
    assert headers.get("Cache-Control") == "no-store"
    envelope = json.loads(raw)
    assert set(envelope) == {"data", "revision"} and envelope["revision"] == 0
    report = envelope["data"]
    assert set(report) == fields | {"dictionary_version", "as_of"}
    assert report["dictionary_version"] == 1
    assert datetime.fromisoformat(report["as_of"]).utcoffset() == timedelta(0)
    assert NARRATIVE not in raw.decode()
    return report


def _dashboard(cookie, day):
    report = _projection(
        _read(cookie, DASHBOARD, f"service_date={day}"), {"service_date", "metrics"}
    )
    assert report["service_date"] == str(day) and set(report["metrics"]) == BASE
    return report


def _counts(**overrides):
    return {**dict.fromkeys(BASE, 0), MONEY: "0.00", **overrides}


def _trend(cookie, start, end, metric, bucket="day"):
    query = urlencode(
        {
            "start_date": str(start),
            "end_date": str(end),
            "metric": metric,
            "bucket": bucket,
        }
    )
    return _projection(
        _read(cookie, TRENDS, query),
        {"start_date", "end_date", "metric", "bucket", "basis", "buckets"},
    )


def _flow(cookie, start, end):
    query = urlencode({"start_at": start, "end_at": end, "bucket": "day"})
    return _projection(
        _read(cookie, THROUGHPUT, query),
        {"start_at", "end_at", "metric", "bucket", "basis", "buckets"},
    )


def _actor(sessions):
    staff, session, role, revision = _live_owner(sessions)
    return CanonicalEnvelope(
        PROTOCOL_VERSION,
        os.environ["CP_SIGNING_KEY_ID"],
        "web",
        "GET",
        "/v1" + DICTIONARY,
        "",
        sha256(b"").hexdigest(),
        str(sessions.clinic),
        str(staff),
        session,
        role,
        str(revision),
        str(int(datetime.now(UTC).timestamp() * 1000)),
        f"synthetic_{uuid4().hex}",
        PURPOSES[DICTIONARY],
        "",
    )


def _signed_read(actor, path, query="", *, purpose=None, sent_query=None):
    identity = replace(
        actor,
        path="/v1" + path,
        query=canonical_query(query),
        purpose=purpose or PURPOSES[path],
        nonce=f"synthetic_{uuid4().hex}",
        timestamp=str(int(datetime.now(UTC).timestamp() * 1000)),
    )
    headers = {
        "x-carepulse-" + field.replace("_", "-"): getattr(identity, field)
        for field in (
            "protocol_version",
            "key_id",
            "service",
            "organization_id",
            "staff_id",
            "session_id",
            "role",
            "security_revision",
            "timestamp",
            "nonce",
            "purpose",
            "idempotency_key",
        )
    }
    secret = Path("/run/secrets/service_key").read_text().strip()
    headers.update(
        {
            "x-carepulse-service-key": secret,
            "x-carepulse-signature": new(
                secret.encode(), canonical_payload(identity), sha256
            ).hexdigest(),
        }
    )
    headers.update(
        {name.decode(): value.decode() for name, value in db_proof_headers(identity)}
    )
    return _http(
        "http://api:8000/v1"
        + _target(path, identity.query if sent_query is None else sent_query),
        "GET",
        headers,
    )


def _effects(tenant):
    state = _state(tenant)
    with _database() as connection:
        for table in (
            "clinic_policy_heads",
            "clinic_policy_versions",
            "clinical_revisions",
            "completion_attestations",
        ):
            state[table] = connection.execute(
                f"SELECT to_jsonb(r) FROM public.{table} r WHERE organization_id=%s ORDER BY to_jsonb(r)::text",
                (tenant,),
            ).fetchall()
    return state


def _complete(sessions):
    visit = _admitted_visit(sessions)
    path = f"/api/visits/{visit['visit_id']}"
    status, detail = browser_request(sessions.owner, path)
    assert status == 200, detail
    status, changed = browser_request(
        sessions.owner,
        path,
        method="PATCH",
        body={"expected_visit_revision": detail["revision"], "diagnosis": NARRATIVE},
        key=str(uuid4()),
    )
    assert status == 200, changed
    status, current = browser_request(sessions.receptionist, path)
    assert status == 200, current
    status, completed = browser_request(
        sessions.receptionist,
        path + "/complete",
        method="POST",
        body={
            "examination_occurred": True,
            "expected_appointment_revision": current["data"]["appointment_revision"],
            "expected_visit_revision": current["revision"],
        },
        key=str(uuid4()),
    )
    assert status == 200, completed
    with _database() as connection:
        return connection.execute(
            """SELECT a.service_date,v.admitted_at FROM public.visits v
               JOIN public.appointments a ON a.organization_id=v.organization_id AND a.id=v.appointment_id
               WHERE v.organization_id=%s AND v.id=%s""",
            (sessions.clinic, visit["visit_id"]),
        ).fetchone()


def _operator_denial(sessions, actor, role_engine):
    secret = f"synthetic-operator-{uuid4()}"
    with _database() as connection:
        (operator_id,) = connection.execute(
            "SELECT created_by_operator_id FROM public.organizations WHERE id=%s",
            (sessions.clinic,),
        ).fetchone()
        connection.execute(
            "UPDATE public.operator_identities SET credential_digest=%s WHERE id=%s",
            (sha256(secret.encode()).hexdigest(), operator_id),
        )
    engine = role_engine("carepulse_operator")
    try:
        operator = authenticate_operator(engine, operator_id, secret, _load_policy())
        assert operator.id == operator_id
        with pytest.raises(DBAPIError) as denied, engine.begin() as connection:
            connection.scalar(text("SELECT public.f01_b26_report()"))
        assert denied.value.orig.sqlstate == "42501"
        forged = replace(
            actor, staff_id=str(operator.id), role="OPERATOR", session_id=""
        )
        _denied(_signed_read(forged, DASHBOARD, EXAMPLE_DAY), 401)
    finally:
        engine.dispose()


def test_live_staff_report_projections_and_denials(invited_patients, role_engine):
    sessions = invited_patients
    manager = _invite_manager(sessions)
    day, admitted_at = _complete(sessions)
    status, other_session = browser_request(sessions.other, "/api/session")
    assert status == 200
    other_tenant = UUID(other_session["data"]["organization_id"])
    price, schedule = _configure(sessions.other)
    _book(sessions.other, "Foreign", price, schedule)
    before = _effects(sessions.clinic), _effects(other_tenant)
    foreign_day = before[1]["appointments"][0]["service_date"]
    expected = _counts(
        **{
            GROSS: 1,
            HISTORICAL: 1,
            "TODAY_COMPLETED": 1,
            MONEY: "100.00",
            "PATIENT_FLOW": 1,
            "UNIQUE_PATIENTS_SERVED": 1,
        }
    )
    # The actual admission and service day may straddle Cairo midnight.
    with _database() as connection:
        (event_day,) = connection.execute(
            "SELECT (%s::timestamptz AT TIME ZONE 'Africa/Cairo')::date", (admitted_at,)
        ).fetchone()
    expected["PATIENT_FLOW"] = int(event_day == day)
    start = admitted_at.replace(microsecond=0).astimezone(UTC)
    end = start + timedelta(seconds=1)
    for cookie in (sessions.owner, manager, sessions.receptionist):
        dictionary = _projection(_read(cookie, DICTIONARY), {"definitions"})
        assert {
            definition["id"] for definition in dictionary["definitions"]
        } == BASE | {"WEEKLY_MONTHLY_TRENDS"}
        assert _dashboard(cookie, day)["metrics"] == expected
        trend = _trend(cookie, day, day + timedelta(days=1), MONEY)
        assert trend["basis"] == "CAIRO_SERVICE_DATE" and trend["metric"] == MONEY
        assert trend["buckets"] == [{"date": str(day), "value": "100.00"}]
        flow = _flow(
            cookie,
            start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
        assert (
            flow["metric"] == "PATIENT_FLOW"
            and flow["basis"] == "CAIRO_ADMISSION_EVENT_DATE"
        )
        assert flow["buckets"] == [{"date": str(event_day), "value": 1}]
    assert _dashboard(sessions.other, foreign_day)["metrics"] == _counts(
        **{GROSS: 1, HISTORICAL: 1, "TODAY_BOOKED_CURRENT": 1}
    )
    if str(day) != foreign_day:
        assert _dashboard(sessions.other, day)["metrics"] == _counts()
    for path, query in (
        (DICTIONARY, ""),
        (DASHBOARD, EXAMPLE_DAY),
        (TRENDS, EXAMPLE_TREND),
        (THROUGHPUT, EXAMPLE_FLOW),
    ):
        status, reply = browser_request(None, "/api" + _target(path, query))
        assert status == 401 and reply["error"]["code"] == "UNAUTHENTICATED"
    for path, body in (
        ("/api/settings/pricing", pricing_patch(standard_new_exam_egp="200.00")),
        (
            "/api/settings/schedule/activate",
            {
                "preview_id": str(uuid4()),
                "expected_schedule_revision": 0,
                "expected_capacity_revision": 0,
                "reason": "Synthetic denial",
            },
        ),
    ):
        method = "PATCH" if path.endswith("pricing") else "POST"
        status, reply = browser_request(
            sessions.receptionist, path, method=method, body=body, key=str(uuid4())
        )
        assert status == 403 and reply["error"]["code"] == "FORBIDDEN"
    actor = _actor(sessions)
    _denied(
        _signed_read(
            replace(actor, organization_id=str(other_tenant)), DASHBOARD, EXAMPLE_DAY
        ),
        401,
    )
    _operator_denial(sessions, actor, role_engine)
    assert (_effects(sessions.clinic), _effects(other_tenant)) == before
    _change_staff(sessions, sessions.receptionist, "disable")
    revoked_before = _effects(sessions.clinic)
    for path, query in (
        (DICTIONARY, ""),
        (DASHBOARD, EXAMPLE_DAY),
        (TRENDS, EXAMPLE_TREND),
        (THROUGHPUT, EXAMPLE_FLOW),
    ):
        _denied(_read(sessions.receptionist, path, query), 401)
    assert _effects(sessions.clinic) == revoked_before


def test_exact_report_selectors_and_signed_boundary(invited_patients, role_engine):
    sessions = invited_patients
    actor = _actor(sessions)
    before = _effects(sessions.clinic)
    trend = _trend(sessions.owner, date(2026, 11, 21), date(2026, 11, 28), GROSS)
    assert trend["buckets"] == [
        {"date": f"2026-11-{day}", "value": 0} for day in range(21, 28)
    ]
    week = _trend(sessions.owner, date(2026, 11, 21), date(2026, 11, 28), GROSS, "week")
    assert week["buckets"] == [{"date": "2026-11-21", "value": 0}]
    flow = _projection(
        _read(sessions.owner, THROUGHPUT, EXAMPLE_FLOW),
        {"start_at", "end_at", "metric", "bucket", "basis", "buckets"},
    )
    assert flow["buckets"] == [{"date": "2026-11-28", "value": 0}]
    invalid = (
        (DICTIONARY, "service_date=2026-11-28"),
        (DASHBOARD, ""),
        (DASHBOARD, EXAMPLE_DAY + "&" + EXAMPLE_DAY),
        (DASHBOARD, EXAMPLE_DAY + "&organization_id=" + str(sessions.clinic)),
        (DASHBOARD, "service_date=2026-02-29"),
        (DASHBOARD, "service_date=0000-01-01"),
        (DASHBOARD, "service_date=2026-11-8"),
        (TRENDS, EXAMPLE_TREND.replace("bucket=day", "bucket=DAY")),
        (TRENDS, EXAMPLE_TREND.replace(GROSS, "WEEKLY_MONTHLY_TRENDS")),
        (TRENDS, EXAMPLE_TREND.replace("end_date=2026-11-28", "end_date=2026-11-21")),
        (TRENDS, EXAMPLE_TREND.replace("end_date=2026-11-28", "end_date=2028-01-01")),
        (TRENDS, EXAMPLE_TREND + "&basis=CAIRO_SERVICE_DATE"),
        (TRENDS, EXAMPLE_TREND.replace("&bucket=day", "")),
        (THROUGHPUT, EXAMPLE_FLOW.replace("bucket=day", "bucket=week")),
        (THROUGHPUT, EXAMPLE_FLOW.replace("22:00:00Z", "22:00:00.000Z")),
        (THROUGHPUT, EXAMPLE_FLOW.replace("22:00:00Z", "22:00:00%2B00:00")),
        (THROUGHPUT, EXAMPLE_FLOW.replace("2026-11-28", "2028-01-02")),
        (THROUGHPUT, EXAMPLE_FLOW.replace("end_at=2026-11-28", "end_at=2026-11-26")),
        (THROUGHPUT, EXAMPLE_FLOW + "&bucket=day"),
    )
    for path, query in invalid:
        _denied(_read(sessions.owner, path, query), 422)
        _denied(_signed_read(actor, path, query), 422)
    for path in PURPOSES:
        _denied(_public(sessions.owner, "/api" + path, method="POST"), 403)
    _denied(
        _signed_read(actor, TRENDS, EXAMPLE_TREND, purpose=PURPOSES[DASHBOARD]), 403
    )
    _denied(
        _signed_read(
            actor,
            TRENDS,
            EXAMPLE_TREND,
            sent_query=EXAMPLE_TREND.replace("2026-11-28", "2028-01-01"),
        ),
        401,
    )
    # Valid application bound but stricter database policy: F-01 independently denies.
    with _database(bootstrap=True) as connection:
        maxima = connection.execute(
            "SELECT report_trends_max_days,report_throughput_max_seconds FROM f01_private.policy WHERE singleton"
        ).fetchone()
        connection.execute(
            "UPDATE f01_private.policy SET report_trends_max_days=1,report_throughput_max_seconds=1 WHERE singleton"
        )
    try:
        _denied(_signed_read(actor, TRENDS, EXAMPLE_TREND), 403)
        _denied(_signed_read(actor, THROUGHPUT, EXAMPLE_FLOW), 403)
    finally:
        with _database(bootstrap=True) as connection:
            connection.execute(
                "UPDATE f01_private.policy SET report_trends_max_days=%s,report_throughput_max_seconds=%s WHERE singleton",
                maxima,
            )
    _unrelated_purpose_denial(actor, role_engine)
    assert _effects(sessions.clinic) == before


def _unrelated_purpose_denial(actor, role_engine):
    clinic = SimpleNamespace(
        runtime=role_engine("carepulse_api"),
        gate=role_engine("carepulse_gate"),
        config=SimpleNamespace(policy=_load_policy()),
    )
    try:
        with (
            pytest.raises(DBAPIError) as denied,
            signed_test_transaction(
                clinic,
                actor,
                method="GET",
                path="/v1/patients",
                purpose="PATIENT_REGISTRY",
            ) as (connection, _),
        ):
            connection.scalar(text("SELECT public.f01_b26_report()"))
        assert denied.value.orig.sqlstate == "42501"
    finally:
        clinic.runtime.dispose()
        clinic.gate.dispose()


def _blocked(holder, role, sql_fragment):
    deadline = monotonic() + 3
    with _database(bootstrap=True) as observer:
        observer.autocommit = True
        while monotonic() < deadline:
            row = observer.execute(
                """SELECT pid,query_start FROM pg_stat_activity
                   WHERE datname=current_database() AND usename=%s
                     AND wait_event_type='Lock' AND %s=ANY(pg_blocking_pids(pid))
                     AND query LIKE %s""",
                (role, holder, "%" + sql_fragment + "%"),
            ).fetchone()
            if row:
                return row
            sleep(0.02)
    pytest.fail(f"No PostgreSQL lock witness for {role} {sql_fragment}")


def _move_body(day, revision, schedule):
    return {
        "service_date": str(day),
        "reason": "Synthetic report snapshot move",
        "expected_appointment_revision": revision,
        "expected_schedule_revision": schedule,
    }


def _report_vector(report, *, gross):
    assert report["metrics"] == _counts(
        **{GROSS: gross, HISTORICAL: 1, "TODAY_BOOKED_CURRENT": gross}
    )
    return datetime.fromisoformat(report["as_of"])


def _move(clinic, actor, target, command):
    with move_transaction(clinic, actor, target, command, str(uuid4())) as (
        _connection,
        execute,
    ):
        return execute()


def test_ordered_real_report_snapshot_during_reschedule(invited_patients, role_engine):
    sessions = invited_patients
    price, schedule = _configure(sessions.owner)
    target = _book(sessions.receptionist, "Snapshot", price, schedule)
    original = _state(sessions.clinic)
    day = date.fromisoformat(original["appointments"][0]["service_date"])
    next_day = day + timedelta(days=1)
    actor = _actor(sessions)
    clinic = SimpleNamespace(
        runtime=role_engine("carepulse_api"),
        gate=role_engine("carepulse_gate"),
        config=SimpleNamespace(policy=_load_policy()),
    )
    try:
        pre = _report_vector(_dashboard(sessions.owner, day), gross=1)
        with ThreadPoolExecutor(max_workers=2) as executor:
            with move_transaction(
                clinic, actor, target, _move_body(next_day, 0, schedule), str(uuid4())
            ) as (connection, execute):
                execute()
                holder = connection.scalar(text("SELECT pg_backend_pid()"))
                report = executor.submit(_dashboard, sessions.receptionist, day)
                waiter, _ = _blocked(
                    holder, "carepulse_auth", "lock_active_organization"
                )
                assert waiter != holder and not report.done()
                assert _state(sessions.clinic) == original
            after = _report_vector(report.result(timeout=8), gross=0)
            assert pre < after
            print(
                f"T067_REPORT_ORDER mutation_first holder={holder} auth_waiter={waiter} pre={pre.isoformat()} post={after.isoformat()} current=1->0 historical=1"
            )
            _report_vector(_dashboard(sessions.owner, next_day), gross=1)
            trend_end = next_day + timedelta(days=2)
            pre_buckets = [
                {"date": str(next_day), "value": 1},
                {"date": str(next_day + timedelta(days=1)), "value": 0},
            ]
            assert (
                _trend(sessions.owner, next_day, trend_end, GROSS)["buckets"]
                == pre_buckets
            )
            # The actual report statement has entered PostgreSQL and holds its
            # live F-01 authority while an independent relation lock pauses it.
            with _database(bootstrap=True) as checkpoint:
                checkpoint.execute(
                    "LOCK TABLE public.appointments IN ACCESS EXCLUSIVE MODE"
                )
                (blocker,) = checkpoint.execute("SELECT pg_backend_pid()").fetchone()
                held = executor.submit(
                    _trend, sessions.receptionist, next_day, trend_end, GROSS
                )
                report_pid, started = _blocked(
                    blocker, "carepulse_api", "f01_b26_report"
                )
                writer = executor.submit(
                    _move,
                    clinic,
                    actor,
                    target,
                    _move_body(next_day + timedelta(days=1), 1, schedule),
                )
                writer_pid, _ = _blocked(report_pid, "carepulse_api", "f01_activate")
                assert len({blocker, report_pid, writer_pid}) == 3
                assert not held.done() and not writer.done()
                (release_at,) = checkpoint.execute(
                    "SELECT clock_timestamp()"
                ).fetchone()
            held_trend = held.result(timeout=8)
            assert held_trend["buckets"] == pre_buckets
            held_as_of = datetime.fromisoformat(held_trend["as_of"])
            writer.result(timeout=8)
            assert started <= held_as_of <= release_at
        fresh = _report_vector(_dashboard(sessions.owner, next_day), gross=0)
        assert held_as_of < fresh
        print(
            f"T067_REPORT_ORDER report_first checkpoint={blocker} report={report_pid} writer={writer_pid} statement={started.isoformat()} as_of={held_as_of.isoformat()} release={release_at.isoformat()} post={fresh.isoformat()} buckets=[1,0]->[0,1]"
        )
        _report_vector(
            _dashboard(sessions.owner, next_day + timedelta(days=1)), gross=1
        )
        assert _trend(sessions.owner, next_day, trend_end, GROSS)["buckets"] == [
            {**pre_buckets[0], "value": 0},
            {**pre_buckets[1], "value": 1},
        ]
    finally:
        clinic.runtime.dispose()
        clinic.gate.dispose()


def test_missing_bound_disables_only_affected_report(invited_patients):
    # CI recreates web without the trends bound and API without the throughput bound.
    sessions = invited_patients
    before = _effects(sessions.clinic)
    actor = _actor(sessions)
    _denied(_read(sessions.owner, TRENDS, EXAMPLE_TREND), 503)
    _projection(
        _signed_read(actor, TRENDS, EXAMPLE_TREND),
        {"start_date", "end_date", "metric", "bucket", "basis", "buckets"},
    )
    _denied(_read(sessions.owner, THROUGHPUT, EXAMPLE_FLOW), 503)
    _denied(_signed_read(actor, THROUGHPUT, EXAMPLE_FLOW), 503)
    _projection(_read(sessions.owner, DICTIONARY), {"definitions"})
    assert _dashboard(sessions.owner, "2026-11-28")["metrics"] == _counts()
    assert _effects(sessions.clinic) == before
