"""B-09 signed booking acceptance against disposable PostgreSQL."""

import asyncio
import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from hmac import new
from urllib.parse import urlencode
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from carepulse.appointments.book import book_appointment
from carepulse.appointments.booking_contracts import BookAppointment
from carepulse.identity.signing import canonical_payload, canonical_query
from carepulse.main import app
from carepulse.policies.schedule_service import load_current_schedule
from carepulse.policies.slots import candidates_for_date
from carepulse.policies.versions import append_version
from runtime_identity_fixture import db_proof_headers, signed_test_transaction
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError
from test_appointment_persistence import (
    _activate_clinic,
    _patient,
    _persist_with_status,
)
from test_patients import create_patient, private_request
from test_patients import effects as patient_effects
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_pricing import _patch, pricing_request
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_schedule import SERVICE_DAY, _config, publish_signed_schedule


def booking_request(
    clinic,
    actor,
    *,
    method="POST",
    path="/v1/appointments",
    body=None,
    key="",
    query=None,
    raw_body=None,
    stream_chunks=None,
    declared_length=None,
):
    encoded = (
        raw_body
        if raw_body is not None
        else json.dumps(body, separators=(",", ":")).encode()
        if body is not None
        else b""
    )
    signed = replace(
        actor,
        method=method,
        path=path,
        query=canonical_query(urlencode(query or {}, doseq=True)),
        body_sha256=sha256(encoded).hexdigest(),
        purpose="APPOINTMENT_BOOKING",
        timestamp=str(int(datetime.now(UTC).timestamp() * 1000)),
        nonce=f"synthetic_{uuid4().hex}",
        idempotency_key=key,
    )
    fields = (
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
    headers = [
        (
            f"x-carepulse-{field.replace('_', '-')}".encode(),
            str(getattr(signed, field)).encode(),
        )
        for field in fields
    ] + [
        (b"content-type", b"application/json"),
        (b"x-carepulse-service-key", clinic.config.service_key.encode()),
        (
            b"x-carepulse-signature",
            new(clinic.config.service_key.encode(), canonical_payload(signed), sha256)
            .hexdigest()
            .encode(),
        ),
    ]
    headers.extend(db_proof_headers(signed))
    if declared_length is not None:
        headers.append((b"content-length", str(declared_length).encode()))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "scheme": "http",
        "method": method,
        "path": path,
        "raw_path": path.encode(),
        "query_string": signed.query.encode(),
        "root_path": "",
        "headers": headers,
        "client": ("synthetic", 1),
        "server": ("api", 8000),
    }
    messages = []

    chunks = stream_chunks if stream_chunks is not None else [encoded]
    cursor = iter(enumerate(chunks))

    async def receive():
        index, chunk = next(cursor)
        return {
            "type": "http.request",
            "body": chunk,
            "more_body": index < len(chunks) - 1,
        }

    async def send(message):
        messages.append(message)

    asyncio.run(app(scope, receive, send))
    return messages[0]["status"], json.loads(
        b"".join(message.get("body", b"") for message in messages[1:])
    )


@pytest.fixture
def booking_clinic(patient_backend):
    clinic = patient_backend
    status, response = pricing_request(
        clinic,
        clinic.owner,
        method="PATCH",
        body=_patch(standard_new_exam_egp="100.00"),
        key=str(uuid4()),
    )
    assert status == 200, response
    publish_signed_schedule(clinic, _config(mode="OPEN"))
    return clinic


def booking_body(patient, *, day=SERVICE_DAY, **changes):
    return {
        "patient_id": str(patient),
        "service_date": day.isoformat(),
        "requested_service_type": "NEW_EXAMINATION",
        "discount": {
            "discount_type": "NONE",
            "discount_value": "0",
            "discount_reason": None,
        },
        "expected_base_egp": "100.00",
        "expected_net_egp": "100.00",
        "expected_price_revision": 2,
        "expected_followup_revision": 1,
        "expected_schedule_revision": 2,
        **changes,
    }


def booking_effects(clinic):
    tables = {
        "appointments": None,
        "appointment_day_counters": None,
        "appointment_number_assignments": None,
        "appointment_price_snapshots": None,
        "appointment_history": None,
        "sensitive_audit": "action = 'appointments.book'",
        "outbox_events": "event_type = 'APPOINTMENT_BOOKED'",
        "idempotency_receipts": "operation = 'appointments.book'",
    }
    # Sensitive audits are intentionally hidden from unbound runtime SELECT by RLS.
    with clinic.migration.connect() as connection:
        return tuple(
            connection.scalar(
                text(
                    f"SELECT count(*) FROM public.{table} WHERE organization_id = :tenant"
                    + (f" AND {condition}" if condition else "")
                ),
                {"tenant": clinic.tenant},
            )
            for table, condition in tables.items()
        )


def new_patient(clinic):
    with clinic.migration.begin() as connection:
        return _patient(connection, clinic.tenant)


@pytest.mark.parametrize("cents", ("01", "99"))
def test_signed_numeric_max_quote_booking_snapshot_and_receipt(booking_clinic, cents):
    clinic = booking_clinic
    base = "9" * 131_072 + f".{cents}"
    changed_status, _ = pricing_request(
        clinic,
        clinic.owner,
        method="PATCH",
        body=_patch(expected_price_revision=2, standard_new_exam_egp=base),
        key=str(uuid4()),
    )
    assert changed_status == 200
    percentage = "12.34567890123456789"
    quote_status, quoted = pricing_request(
        clinic,
        clinic.receptionist,
        query={
            "service_type": "NEW_EXAMINATION",
            "discount_type": "PERCENT",
            "discount_value": percentage,
        },
    )
    assert quote_status == 200
    quote = quoted["data"]["price_quote"]
    assert quote["base_egp"] == base
    body = booking_body(
        new_patient(clinic),
        discount={
            "discount_type": "PERCENT",
            "discount_value": percentage,
            "discount_reason": "Approved exact percentage",
        },
        expected_base_egp=quote["base_egp"],
        expected_net_egp=quote["net_egp"],
        expected_price_revision=quote["price_revision"],
    )
    key = str(uuid4())
    status, saved = booking_request(clinic, clinic.owner, body=body, key=key)
    assert status == 201
    assert saved["data"]["base_egp"] == base
    assert saved["data"]["net_egp"] == quote["net_egp"]
    assert saved["data"]["discount_value"] == percentage
    with clinic.migration.connect() as connection:
        persisted = connection.execute(
            text("""
                SELECT base_egp, net_egp, creation_standard_base_egp,
                       discount_percent_text
                FROM public.appointment_price_snapshots
                WHERE organization_id=:tenant AND appointment_id=:appointment
            """),
            {"tenant": clinic.tenant, "appointment": UUID(saved["data"]["id"])},
        ).one()
    assert persisted == (
        Decimal(base),
        Decimal(quote["net_egp"]),
        Decimal(base),
        percentage,
    )
    before = booking_effects(clinic)
    assert booking_request(clinic, clinic.owner, body=body, key=key) == (status, saved)
    assert booking_effects(clinic) == before


def test_signed_booking_rejects_historical_unrepresentable_price_atomically(
    booking_clinic,
):
    clinic = booking_clinic
    oversized = "1" + "0" * 131_072 + ".00"
    with clinic.migration.begin() as connection:
        append_version(
            connection,
            clinic.tenant,
            "PRICE",
            {
                "standard_new_exam_egp": oversized,
                "preferential_followup_egp": None,
                "urgent_base_egp": None,
                "urgent_enabled": False,
            },
            2,
        )
    before = booking_effects(clinic)
    query_status, query_denied = pricing_request(
        clinic,
        clinic.receptionist,
        query={
            "service_type": "NEW_EXAMINATION",
            "discount_type": "NONE",
            "discount_value": "0",
        },
    )
    assert query_status == 422
    assert query_denied["error"]["code"] == "INVALID_INPUT"
    patient = new_patient(clinic)
    body = booking_body(patient, expected_price_revision=3)
    key = str(uuid4())
    status, denied = booking_request(clinic, clinic.owner, body=body, key=key)
    assert status == 422
    assert denied["error"]["code"] == "INVALID_INPUT"
    assert denied["error"]["message"] == "Invalid request"
    assert booking_effects(clinic) == before
    assert (
        booking_request(
            clinic,
            clinic.owner,
            body={**body, "expected_base_egp": oversized},
            key=str(uuid4()),
        )[0]
        == 422
    )
    assert booking_effects(clinic) == before


def test_signed_booking_rejects_unrepresentable_reason_then_replays_valid_receipt(
    booking_clinic,
):
    clinic = booking_clinic
    body = booking_body(
        new_patient(clinic),
        discount={
            "discount_type": "FIXED",
            "discount_value": "5.00",
            "discount_reason": None,
        },
        expected_net_egp="95.00",
    )
    key = str(uuid4())
    before = booking_effects(clinic)
    for invalid in ("Approved\x00reduction", "Approved\ud800reduction"):
        body["discount"]["discount_reason"] = invalid
        status, response = booking_request(clinic, clinic.owner, body=body, key=key)
        assert status == 422, response
        assert (response["error"]["code"], response["error"]["message"]) == (
            "INVALID_INPUT",
            "Invalid request",
        )
        assert booking_effects(clinic) == before

    reason = "  approved hardship  "
    body["discount"]["discount_reason"] = reason
    status, response = booking_request(clinic, clinic.owner, body=body, key=key)
    assert status == 201, response
    with clinic.migration.connect() as connection:
        assert (
            connection.scalar(
                text("""
                SELECT discount_reason FROM public.appointment_price_snapshots
                WHERE organization_id=:tenant AND appointment_id=:appointment
            """),
                {"tenant": clinic.tenant, "appointment": UUID(response["data"]["id"])},
            )
            == reason
        )
    after = booking_effects(clinic)
    assert booking_request(clinic, clinic.owner, body=body, key=key) == (201, response)
    assert booking_effects(clinic) == after


def test_signed_booking_deep_json_denies_before_receipt_and_replays_valid_body(
    booking_clinic,
):
    clinic = booking_clinic
    body = booking_body(new_patient(clinic))
    key = str(uuid4())
    valid_json = json.dumps(body, separators=(",", ":"))
    deeply_nested = b'{"deep_input":' + b"[" * 12000 + b"0" + b"]" * 12000 + b"}"
    assert len(deeply_nested) == 24016
    duplicate_key = (
        valid_json[:-1] + ',"service_date":"' + body["service_date"] + '"}'
    ).encode()
    nonfinite = valid_json.replace(
        '"expected_price_revision":2', '"expected_price_revision":NaN'
    ).encode()
    assert b'"expected_price_revision":NaN' in nonfinite
    before = booking_effects(clinic)
    for invalid in (deeply_nested, duplicate_key, nonfinite):
        status, response = booking_request(
            clinic, clinic.owner, raw_body=invalid, key=key
        )
        assert status == 422, response
        assert (response["error"]["code"], response["error"]["message"]) == (
            "INVALID_INPUT",
            "Invalid request",
        )
        assert booking_effects(clinic) == before

    status, saved = booking_request(clinic, clinic.owner, body=body, key=key)
    assert status == 201, saved
    after = booking_effects(clinic)
    assert booking_request(clinic, clinic.owner, body=body, key=key) == (201, saved)
    assert booking_effects(clinic) == after


@pytest.mark.parametrize("role", ["owner", "receptionist"])
def test_signed_open_booking_commits_frozen_ledger_and_readback(booking_clinic, role):
    clinic = booking_clinic
    patient = new_patient(clinic)
    actor = getattr(clinic, role)
    body = booking_body(
        patient,
        discount={
            "discount_type": "PERCENT",
            "discount_value": "12.345",
            "discount_reason": "Synthetic approved reduction",
        },
        expected_net_egp="87.66",
    )
    status, response = booking_request(clinic, actor, body=body, key=str(uuid4()))
    assert status == 201, response
    saved = response["data"]
    assert (
        saved["status"],
        saved["service_type"],
        saved["classification"],
        saved["lane"],
        saved["booking_mode"],
    ) == ("Booked", "NEW_EXAMINATION", "ROUTINE", "MAIN", "OPEN")
    assert (saved["patient_id"], saved["doctor_staff_id"]) == (
        str(patient),
        clinic.owner.staff_id,
    )
    assert (
        saved["number"],
        saved["revision"],
        saved["base_egp"],
        saved["net_egp"],
        saved["discount_value"],
    ) == (1, 0, "100.00", "87.66", "12.345")
    assert saved["starts_at"] is saved["ends_at"] is None
    assert len(saved["history"]) == 1 and saved["history"][0]["action"] == "CREATED"
    assert booking_effects(clinic) == (1, 1, 1, 1, 1, 1, 1, 1)
    with clinic.migration.connect() as connection:
        assert connection.execute(
            text("""
            SELECT a.id, a.current_number, n.number, s.net_egp, s.discount_value,
                   s.discount_percent_text, h.appointment_revision
            FROM public.appointments a
            JOIN public.appointment_number_assignments n
              ON n.id = a.current_assignment_id
            JOIN public.appointment_price_snapshots s ON s.appointment_id = a.id
            JOIN public.appointment_history h ON h.appointment_id = a.id
            WHERE a.id = :id
        """),
            {"id": UUID(saved["id"])},
        ).one() == (UUID(saved["id"]), 1, 1, Decimal("87.66"), None, "12.345", 0)
        # Neither an absent future table nor an existing one may contain admission.
        for table in ("visits", "queue_entries"):
            if (
                connection.scalar(
                    text("SELECT to_regclass(:table)"), {"table": f"public.{table}"}
                )
                is not None
            ):
                assert (
                    connection.scalar(
                        text(
                            f"SELECT count(*) FROM public.{table} WHERE organization_id=:tenant"
                        ),
                        {"tenant": clinic.tenant},
                    )
                    == 0
                )
    assert (
        booking_request(
            clinic, actor, method="GET", path=f"/v1/appointments/{saved['id']}"
        )[1]["data"]
        == saved
    )
    status, listed = booking_request(
        clinic, actor, method="GET", query={"patient_id": str(patient)}
    )
    assert status == 200 and len(listed["data"]["items"]) == 1
    assert listed["data"]["items"][0]["id"] == saved["id"]
    assert listed["data"]["items"][0]["patient_name"] == "Synthetic Appointment Patient"
    assert "patient_name" not in saved
    assert booking_effects(clinic) == (1, 1, 1, 1, 1, 1, 1, 1)


def test_signed_booking_roundtrips_16384_digit_percentage_and_receipt(booking_clinic):
    clinic = booking_clinic
    patient = new_patient(clinic)
    percentage = "0.005" + "0" * 16380 + "1"
    body = booking_body(
        patient,
        discount={
            "discount_type": "PERCENT",
            "discount_value": percentage,
            "discount_reason": "Synthetic exact percentage",
        },
        expected_net_egp="99.99",
    )
    key = str(uuid4())
    status, first = booking_request(clinic, clinic.owner, body=body, key=key)
    assert status == 201, first
    assert first["data"]["discount_value"] == percentage
    assert first["data"]["net_egp"] == "99.99"
    before = booking_effects(clinic)
    assert booking_request(clinic, clinic.owner, body=body, key=key) == (201, first)
    assert booking_effects(clinic) == before
    with clinic.migration.connect() as connection:
        numeric_value, text_value, net = connection.execute(
            text("""
                SELECT discount_value, discount_percent_text, net_egp
                FROM public.appointment_price_snapshots
                WHERE organization_id=:tenant AND appointment_id=:appointment
            """),
            {
                "tenant": clinic.tenant,
                "appointment": UUID(first["data"]["id"]),
            },
        ).one()
        assert numeric_value is None
        assert text_value == percentage
        assert net == Decimal("99.99")


def test_signed_booking_one_mib_boundary_and_oversized_denial_has_no_effects(
    booking_clinic,
):
    clinic = booking_clinic
    valid = json.dumps(
        booking_body(new_patient(clinic)), separators=(",", ":")
    ).encode()
    exact = valid + b" " * (1_048_576 - len(valid))
    assert len(exact) == 1_048_576
    status, saved = booking_request(
        clinic, clinic.owner, raw_body=exact, key=str(uuid4())
    )
    assert status == 201, saved
    before = booking_effects(clinic)
    oversized = exact + b" "
    for extras in (
        {"declared_length": len(oversized)},
        {"stream_chunks": [oversized[:524_288], oversized[524_288:]]},
    ):
        status, denied = booking_request(
            clinic, clinic.owner, raw_body=oversized, key=str(uuid4()), **extras
        )
        assert status == 422 and denied["error"]["code"] == "INVALID_INPUT"
        assert booking_effects(clinic) == before


def test_signed_appointment_list_keyset_cursor_and_strict_query_boundaries(
    booking_clinic,
):
    clinic = booking_clinic
    confirmed = set()
    for _ in range(2):
        status, response = booking_request(
            clinic,
            clinic.receptionist,
            body=booking_body(new_patient(clinic)),
            key=str(uuid4()),
        )
        assert status == 201, response
        confirmed.add(response["data"]["id"])
    before = booking_effects(clinic)
    status, first = booking_request(
        clinic, clinic.receptionist, method="GET", query={"limit": "1"}
    )
    assert status == 200, first
    assert len(first["data"]["items"]) == 1
    assert first["data"]["next_cursor"]
    status, second = booking_request(
        clinic,
        clinic.receptionist,
        method="GET",
        query={"limit": "1", "cursor": first["data"]["next_cursor"]},
    )
    assert status == 200, second
    assert second["data"]["next_cursor"] is None
    assert {
        first["data"]["items"][0]["id"],
        second["data"]["items"][0]["id"],
    } == confirmed
    for invalid in ("0", "101", "abc", ["1", "2"]):
        status, _ = booking_request(
            clinic, clinic.receptionist, method="GET", query={"limit": invalid}
        )
        assert status == 422
    assert booking_effects(clinic) == before


def test_in_examination_discovery_pages_cross_date_and_lane_with_bound_cursor(
    booking_clinic,
):
    """U-06 T012: bounded cross-date discovery with no date selector."""
    from test_pricing import _fresh_receptionist_session, _owner_changes_manager

    clinic = booking_clinic
    doctor = UUID(clinic.owner.staff_id)
    first_day, second_day = SERVICE_DAY, SERVICE_DAY + timedelta(days=1)
    candidates = {}
    with clinic.migration.begin() as connection:
        for day, lane, classification in (
            (first_day, "MAIN", "ROUTINE"),
            (first_day, "EMERGENCY", "EMERGENCY"),
            (second_day, "MAIN", "ROUTINE"),
            (second_day, "EMERGENCY", "EMERGENCY"),
        ):
            saved = _persist_with_status(
                connection,
                clinic.tenant,
                _patient(connection, clinic.tenant),
                doctor,
                "In Examination",
                service_date=day,
                lane=lane,
                classification=classification,
            )
            candidates[saved["id"]] = (day.isoformat(), lane)
        # Distractors in the same tenant and days never enter discovery.
        for status in ("Booked", "Waiting", "Completed"):
            _persist_with_status(
                connection,
                clinic.tenant,
                _patient(connection, clinic.tenant),
                doctor,
                status,
                service_date=first_day,
            )
        # A foreign tenant's open examination is never discovered here.
        operator = connection.scalar(
            text(
                "SELECT created_by_operator_id FROM public.organizations "
                "WHERE id = :tenant"
            ),
            {"tenant": clinic.other},
        )
        foreign_doctor = _activate_clinic(connection, clinic.other, operator)
        foreign = _persist_with_status(
            connection,
            clinic.other,
            _patient(connection, clinic.other),
            foreign_doctor,
            "In Examination",
            service_date=first_day,
        )

    def discover(actor):
        items, cursor, pages = [], None, 0
        while True:
            query = {"status": "In Examination", "limit": "3"}
            if cursor is not None:
                query["cursor"] = cursor
            status, reply = booking_request(clinic, actor, method="GET", query=query)
            assert status == 200, reply
            pages += 1
            assert len(reply["data"]["items"]) <= 3
            items.extend(reply["data"]["items"])
            cursor = reply["data"]["next_cursor"]
            if cursor is None:
                return items, pages
            assert pages < 10

    before = booking_effects(clinic)
    for actor in (clinic.owner, clinic.receptionist):
        items, pages = discover(actor)
        assert pages == 2
        assert {
            item["id"]: (item["service_date"], item["lane"]) for item in items
        } == candidates
        assert foreign["id"] not in {item["id"] for item in items}
        assert all(item["status"] == "In Examination" for item in items)
        assert {item["service_date"] for item in items} == {
            first_day.isoformat(),
            second_day.isoformat(),
        }
        assert {item["lane"] for item in items} == {"MAIN", "EMERGENCY"}
        assert not any(
            field in item
            for item in items
            for field in ("examination", "diagnosis", "medical_notes")
        )
    # The cursor is bound to tenant, role and the exact query scope.
    status, first = booking_request(
        clinic,
        clinic.owner,
        method="GET",
        query={"status": "In Examination", "limit": "3"},
    )
    assert status == 200, first
    cursor = first["data"]["next_cursor"]
    assert cursor
    tampered = cursor[:-1] + ("A" if cursor[-1] != "A" else "B")
    for actor, query in (
        (clinic.owner, {"status": "In Examination", "limit": "3", "cursor": tampered}),
        (
            clinic.receptionist,
            {"status": "In Examination", "limit": "3", "cursor": cursor},
        ),
        (
            clinic.owner,
            {
                "status": "In Examination",
                "lane": "MAIN",
                "limit": "3",
                "cursor": cursor,
            },
        ),
        (clinic.owner, {"status": "Booked", "limit": "3", "cursor": cursor}),
        (
            clinic.owner,
            {
                "status": "In Examination",
                "service_date": first_day.isoformat(),
                "limit": "3",
                "cursor": cursor,
            },
        ),
    ):
        status, _ = booking_request(clinic, actor, method="GET", query=query)
        assert status == 422
    _owner_changes_manager(clinic, True, 0)
    manager = _fresh_receptionist_session(clinic, 1)
    items, pages = discover(manager)
    assert pages == 2
    assert {item["id"] for item in items} == set(candidates)
    assert booking_effects(clinic) == before


def test_collection_current_name_after_rename_and_archive_preserves_booking_receipt(
    booking_clinic,
):
    from test_pricing import _fresh_receptionist_session, _owner_changes_manager

    clinic = booking_clinic
    patient = create_patient(clinic, name_parts=["Synthetic", "Original", "Patient"])
    body, key = booking_body(patient["id"]), str(uuid4())
    status, original = booking_request(clinic, clinic.owner, body=body, key=key)
    assert status == 201, original
    appointment = original["data"]
    patient_path = f"/v1/patients/{patient['id']}"
    name_parts = ["Synthetic", "  Renamed", "Patient", "علي"]
    assert (
        private_request(
            clinic,
            clinic.owner,
            patient_path,
            method="PATCH",
            body={"expected_demographic_revision": 0, "name_parts": name_parts},
        )[0]
        == 200
    )
    assert (
        private_request(
            clinic,
            clinic.owner,
            patient_path + "/archive",
            method="POST",
            body={"reason": "Synthetic archive", "expected_lifecycle_revision": 0},
        )[0]
        == 200
    )
    before = booking_effects(clinic)
    query = {"patient_id": patient["id"], "status": "Booked", "lane": "MAIN"}
    for actor in (clinic.owner, clinic.receptionist):
        status, collection = booking_request(clinic, actor, method="GET", query=query)
        assert status == 200, collection
        (item,) = collection["data"]["items"]
        assert item.pop("patient_name") == " ".join(name_parts)
        assert all(appointment[field] == value for field, value in item.items())
        assert (
            booking_request(
                clinic,
                actor,
                method="GET",
                path=f"/v1/appointments/{appointment['id']}",
            )[1]["data"]
            == appointment
        )
    _owner_changes_manager(clinic, True, 0)
    manager = _fresh_receptionist_session(clinic, 1)
    status, collection = booking_request(clinic, manager, method="GET", query=query)
    assert status == 200 and collection["data"]["items"][0]["patient_name"] == " ".join(
        name_parts
    )
    assert booking_request(clinic, clinic.owner, body=body, key=key) == (201, original)
    assert booking_request(clinic, clinic.owner, body=body, key=str(uuid4()))[0] == 409
    assert booking_effects(clinic) == before


def test_collection_batches_only_selected_page_and_preserves_cursor(
    booking_clinic, record_property
):
    clinic = booking_clinic
    expected = {}
    with clinic.migration.begin() as connection:
        for _ in range(101):
            patient = _patient(connection, clinic.tenant)
            saved = _persist_with_status(
                connection,
                clinic.tenant,
                patient,
                UUID(clinic.owner.staff_id),
                "Booked",
                service_date=SERVICE_DAY,
            )
            expected[saved["id"]] = str(patient)
    ordered = sorted(expected)
    observed_batches = []

    def observe_projection(_connection, _cursor, statement, params, _context, _many):
        if "public.f01_appointment_collection_patient_names(" in statement:
            observed_batches.append([str(identifier) for identifier in params["ids"]])

    before = (booking_effects(clinic), patient_effects(clinic))
    event.listen(clinic.runtime, "before_cursor_execute", observe_projection)
    try:
        query = {
            "limit": 100,
            "service_date": SERVICE_DAY.isoformat(),
            "status": "Booked",
        }
        status, first = booking_request(clinic, clinic.owner, method="GET", query=query)
        assert status == 200, first
        assert [item["id"] for item in first["data"]["items"]] == ordered[:100]
        assert observed_batches == [ordered[:100]]
        assert all(
            item["patient_name"] == "Synthetic Appointment Patient"
            and item["patient_id"] == expected[item["id"]]
            for item in first["data"]["items"]
        )
        status, second = booking_request(
            clinic,
            clinic.owner,
            method="GET",
            query={**query, "cursor": first["data"]["next_cursor"]},
        )
        assert status == 200 and second["data"]["next_cursor"] is None
        assert [item["id"] for item in second["data"]["items"]] == ordered[100:]
        assert (
            second["data"]["items"][0]["patient_name"]
            == "Synthetic Appointment Patient"
        )
        assert observed_batches == [ordered[:100], ordered[100:]]
        status, empty = booking_request(
            clinic, clinic.owner, method="GET", query={**query, "status": "No-show"}
        )
        assert status == 200 and empty["data"] == {"items": [], "next_cursor": None}
        assert observed_batches == [ordered[:100], ordered[100:]]
    finally:
        event.remove(clinic.runtime, "before_cursor_execute", observe_projection)
    with signed_test_transaction(
        clinic,
        clinic.owner,
        method="GET",
        path="/v1/appointments",
        purpose="APPOINTMENT_BOOKING",
    ) as (connection, _):
        plan = connection.scalar(
            text(
                "EXPLAIN (ANALYZE, FORMAT JSON) SELECT * FROM "
                "public.f01_appointment_collection_patient_names(CAST(:ids AS uuid[]))"
            ),
            {"ids": [UUID(identifier) for identifier in ordered[:100]]},
        )[0]["Plan"]
        assert plan["Actual Rows"] == 100 and plan["Actual Loops"] == 1
        record_property("f7_projection_plan", f"{plan['Node Type']}: 100 rows, 1 loop")
    # The definer's internal plan is opaque to the outer function scan. Inspect
    # the same bounded join independently using the actual maintenance owner.
    with clinic.migration.connect() as connection:
        join_plan = connection.scalar(
            text("""EXPLAIN (ANALYZE, FORMAT JSON)
                SELECT array_agg(a.id ORDER BY a.id),
                       array_agg(array_to_string(p.name_parts, ' ') ORDER BY a.id)
                FROM public.appointments a
                JOIN public.patients p ON p.organization_id = a.organization_id AND p.id = a.patient_id
                WHERE a.organization_id = :tenant AND p.organization_id = :tenant
                    AND a.id = ANY(CAST(:ids AS uuid[]))"""),
            {
                "tenant": clinic.tenant,
                "ids": [UUID(identifier) for identifier in ordered[:100]],
            },
        )[0]["Plan"]
    nodes = [join_plan]
    for node in nodes:
        nodes.extend(node.get("Plans", []))
    observed = [
        {
            key: node[key]
            for key in (
                "Node Type",
                "Relation Name",
                "Index Name",
                "Actual Rows",
                "Actual Loops",
            )
            if key in node
        }
        for node in nodes
    ]
    assert join_plan["Actual Rows"] == 1
    assert join_plan["Plans"][0]["Actual Rows"] == 100
    record_property("f7_equivalent_join_plan", str(observed))
    print(f"F7 equivalent join EXPLAIN (sanitized): {observed}")
    assert (booking_effects(clinic), patient_effects(clinic)) == before


@pytest.mark.parametrize(
    "existing_status,allowed",
    [
        ("Booked", False),
        ("Waiting", False),
        ("In Examination", False),
        ("Completed", False),
        ("Cancelled", True),
        ("No-show", True),
    ],
)
def test_counted_patient_day_guard_preserves_terminal_old_number(
    booking_clinic,
    existing_status,
    allowed,
):
    clinic = booking_clinic
    patient = new_patient(clinic)
    with clinic.migration.begin() as connection:
        previous = _persist_with_status(
            connection,
            clinic.tenant,
            patient,
            UUID(clinic.owner.staff_id),
            existing_status,
            service_date=SERVICE_DAY,
        )
    status, collection = booking_request(
        clinic,
        clinic.owner,
        method="GET",
        query={"patient_id": str(patient), "status": existing_status},
    )
    assert status == 200, collection
    assert [
        (item["id"], item["patient_name"]) for item in collection["data"]["items"]
    ] == [(previous["id"], "Synthetic Appointment Patient")]
    before = booking_effects(clinic)
    status, result = booking_request(
        clinic, clinic.owner, body=booking_body(patient), key=str(uuid4())
    )
    assert status == (201 if allowed else 409), result
    if allowed:
        assert result["data"]["id"] != previous["id"]
        assert result["data"]["number"] == previous["number"] + 1
        with clinic.migration.connect() as connection:
            assert (
                connection.scalar(
                    text("SELECT current_number FROM public.appointments WHERE id=:id"),
                    {"id": UUID(previous["id"])},
                )
                == previous["number"]
            )
    else:
        assert booking_effects(clinic) == before


@pytest.mark.parametrize(
    "change,expected",
    [
        ({"expected_price_revision": 1}, 409),
        ({"expected_schedule_revision": 1}, 409),
        ({"expected_net_egp": "99.99"}, 409),
        ({"status": "Completed"}, 422),
        ({"current_number": 999}, 422),
        ({"price_snapshot": {"net_egp": "0.00"}}, 422),
        (
            {
                "starts_at": "2030-01-01T09:00:00+02:00",
                "ends_at": "2030-01-01T09:30:00+02:00",
            },
            422,
        ),
        ({"service_date": (SERVICE_DAY - timedelta(days=100)).isoformat()}, 409),
    ],
)
def test_invalid_booking_denies_without_partial_ledger(
    booking_clinic, change, expected
):
    clinic = booking_clinic
    before = booking_effects(clinic)
    status, result = booking_request(
        clinic,
        clinic.receptionist,
        body=booking_body(new_patient(clinic), **change),
        key=str(uuid4()),
    )
    assert status == expected, result
    assert booking_effects(clinic) == before


def test_archived_patient_and_foreign_patient_cannot_create(booking_clinic):
    clinic = booking_clinic
    archived = new_patient(clinic)
    with clinic.migration.begin() as connection:
        connection.execute(
            text("""
            UPDATE public.patients SET archived = true,
                lifecycle_revision = lifecycle_revision + 1 WHERE id = :id
        """),
            {"id": archived},
        )
    with clinic.migration.begin() as connection:
        foreign = _patient(connection, clinic.other)
    before = booking_effects(clinic)
    for patient, expected in ((archived, 409), (foreign, 404)):
        status, result = booking_request(
            clinic, clinic.owner, body=booking_body(patient), key=str(uuid4())
        )
        assert status == expected, result
        assert booking_effects(clinic) == before


def test_same_phone_is_not_patient_identity_for_day_guard(booking_clinic):
    clinic = booking_clinic
    patients = [
        create_patient(clinic, phone_raw="+201001234567")["id"] for _ in range(2)
    ]
    booked = []
    for patient in patients:
        status, response = booking_request(
            clinic, clinic.owner, body=booking_body(patient), key=str(uuid4())
        )
        assert status == 201, response
        booked.append(response["data"])
    assert len({item["id"] for item in booked}) == 2
    assert {item["number"] for item in booked} == {1, 2}
    assert booking_effects(clinic) == (2, 1, 2, 2, 2, 2, 2, 2)


@pytest.mark.parametrize(
    "mode,days_ahead",
    [
        ("OPEN", 366),
        ("OPEN", 3650),
        ("EXACT_TIME", 366),
        ("EXACT_TIME", 3650),
    ],
)
def test_no_booking_horizon_but_current_rules_still_apply(
    booking_clinic,
    mode,
    days_ahead,
):
    clinic = booking_clinic
    day = datetime.now(ZoneInfo("Africa/Cairo")).date() + timedelta(days=days_ahead)
    proposal = _config(mode=mode, working_weekdays=list(range(1, 8)))
    if mode == "EXACT_TIME":
        proposal["weekly_work_periods"] = [
            {"weekday": weekday, "starts_at": "09:00", "ends_at": "12:00"}
            for weekday in range(1, 8)
        ]
    publish_signed_schedule(clinic, proposal, revision=2)
    with clinic.migration.connect() as connection:
        interval = (
            candidates_for_date(load_current_schedule(connection, clinic.tenant), day)[
                0
            ]
            if mode == "EXACT_TIME"
            else None
        )
    fields = {"expected_schedule_revision": 3}
    if interval:
        fields.update(
            starts_at=interval.starts_at.isoformat(),
            ends_at=interval.ends_at.isoformat(),
        )
    patient = new_patient(clinic)
    before = booking_effects(clinic)
    assert (
        booking_request(
            clinic,
            clinic.owner,
            body=booking_body(patient, day=day, expected_price_revision=1, **fields),
            key=str(uuid4()),
        )[0]
        == 409
    )
    assert booking_effects(clinic) == before
    status, result = booking_request(
        clinic,
        clinic.owner,
        body=booking_body(patient, day=day, **fields),
        key=str(uuid4()),
    )
    assert status == 201, result
    assert result["data"]["service_date"] == day.isoformat()
    assert booking_effects(clinic) == (1, 1, 1, 1, 1, 1, 1, 1)


def test_signed_booking_rejects_normalized_offset_and_truncated_instant(
    booking_clinic,
):
    clinic = booking_clinic
    day = date(2030, 7, 12)
    weekday = day.isoweekday()
    config = _config(
        working_weekdays=[weekday],
        weekly_work_periods=[
            {"weekday": weekday, "starts_at": "09:00", "ends_at": "12:00"}
        ],
    )
    publish_signed_schedule(clinic, config, revision=2)
    with clinic.migration.connect() as connection:
        slot = candidates_for_date(
            load_current_schedule(connection, clinic.tenant), day
        )[0]

    patient = new_patient(clinic)
    end = slot.ends_at.isoformat().replace("+00:00", "Z")
    before = booking_effects(clinic)
    for start in (
        f"{day}T09:00:00+02:60",
        f"{day}T09:00:00.0000009+03:00",
    ):
        status, denied = booking_request(
            clinic,
            clinic.owner,
            body=booking_body(
                patient,
                day=day,
                expected_schedule_revision=3,
                starts_at=start,
                ends_at=end,
            ),
            key=str(uuid4()),
        )
        assert status == 422, denied
        assert booking_effects(clinic) == before

    status, confirmed = booking_request(
        clinic,
        clinic.owner,
        body=booking_body(
            patient,
            day=day,
            expected_schedule_revision=3,
            starts_at=slot.starts_at.astimezone(ZoneInfo("Africa/Cairo")).isoformat(),
            ends_at=end,
        ),
        key=str(uuid4()),
    )
    assert status == 201, confirmed
    assert (
        datetime.fromisoformat(confirmed["data"]["starts_at"]).astimezone(UTC)
        == slot.starts_at
    )


@pytest.mark.parametrize("authority", ["disabled_staff", "suspended_clinic"])
def test_withdrawn_live_authority_denies_even_valid_booking(
    booking_clinic,
    authority,
):
    clinic = booking_clinic
    patient = new_patient(clinic)
    actor = clinic.receptionist if authority == "disabled_staff" else clinic.owner
    with clinic.migration.begin() as connection:
        if authority == "disabled_staff":
            connection.execute(
                text(
                    "UPDATE public.staff_accounts SET enabled=false, security_revision=security_revision+1 WHERE id=:id"
                ),
                {"id": UUID(clinic.receptionist.staff_id)},
            )
        else:
            connection.execute(
                text("UPDATE public.organizations SET state='SUSPENDED' WHERE id=:id"),
                {"id": clinic.tenant},
            )
    before = booking_effects(clinic)
    status, response = booking_request(
        clinic, actor, body=booking_body(patient), key=str(uuid4())
    )
    assert status in (401, 403), response
    assert booking_effects(clinic) == before


def test_receipt_survives_repricing_and_archive_but_not_changed_body_or_revocation(
    booking_clinic,
):
    clinic = booking_clinic
    patient = new_patient(clinic)
    body, key = booking_body(patient), str(uuid4())
    status, original = booking_request(clinic, clinic.owner, body=body, key=key)
    assert status == 201, original
    assert (
        pricing_request(
            clinic,
            clinic.owner,
            method="PATCH",
            key=str(uuid4()),
            body=_patch(expected_price_revision=2, standard_new_exam_egp="150.00"),
        )[0]
        == 200
    )
    with clinic.migration.begin() as connection:
        connection.execute(
            text(
                "UPDATE public.patients SET archived = true, lifecycle_revision = 1 WHERE id=:id"
            ),
            {"id": patient},
        )
    before = booking_effects(clinic)
    assert booking_request(clinic, clinic.owner, body=body, key=key) == (201, original)
    conflict, payload = booking_request(
        clinic, clinic.owner, body={**body, "expected_net_egp": "99.00"}, key=key
    )
    assert conflict == 409 and payload["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    assert booking_effects(clinic) == before
    with clinic.migration.begin() as connection:
        connection.execute(
            text('DELETE FROM public."session" WHERE id = :id'),
            {"id": clinic.owner.session_id},
        )
    assert booking_request(clinic, clinic.owner, body=body, key=key)[0] in (401, 403)
    assert booking_effects(clinic) == before


def test_lost_response_after_commit_reconciles_by_original_key(booking_clinic):
    clinic = booking_clinic
    patient = new_patient(clinic)
    body, key = booking_body(patient), str(uuid4())
    with signed_test_transaction(
        clinic,
        clinic.owner,
        method="POST",
        path="/v1/appointments",
        purpose="APPOINTMENT_BOOKING",
        body=body,
        key=key,
    ) as (connection, actor):
        book_appointment(connection, actor, BookAppointment.model_validate(body), key)
    before = booking_effects(clinic)
    status, resolved = booking_request(clinic, clinic.owner, body=body, key=key)
    assert status == 201 and resolved["data"]["number"] == 1
    assert booking_effects(clinic) == before
    assert booking_request(clinic, clinic.owner, body=body, key=str(uuid4()))[0] == 409
    assert booking_effects(clinic) == before


def test_paused_doctor_and_disabled_walkin_do_not_block_ordinary_booking(
    booking_clinic,
):
    clinic = booking_clinic
    with clinic.migration.begin() as connection:
        append_version(
            connection,
            clinic.tenant,
            "CAPACITY",
            {"capacity": 1, "paused": True},
            1,
        )
    patient = new_patient(clinic)
    status, response = booking_request(
        clinic, clinic.receptionist, body=booking_body(patient), key=str(uuid4())
    )
    assert status == 201, response
    assert response["data"]["status"] == "Booked"
    assert booking_effects(clinic) == (1, 1, 1, 1, 1, 1, 1, 1)


BOOKING_WRITE_STAGES = (
    "appointment_day_counters",
    "appointments",
    "appointment_number_assignments",
    "appointment_price_snapshots",
    "appointment_history",
    "sensitive_audit",
    "outbox_events",
    "idempotency_receipts",
)


def assert_tenant_context_cleared(connection, backend_pid, *, terminated=False):
    current_pid, organization_id = connection.execute(
        text("SELECT pg_backend_pid(), current_setting('app.organization_id', true)")
    ).one()
    if terminated:
        assert current_pid != backend_pid
    else:
        assert current_pid == backend_pid
    assert organization_id in ("", None)
    assert connection.scalar(text("SELECT public.f01_org()")) is None


@pytest.mark.parametrize("blocked_table", BOOKING_WRITE_STAGES)
def test_postgres_lock_timeout_rolls_back_all_booking_writes_and_reuses_unassigned_number(
    booking_clinic,
    blocked_table,
):
    clinic = booking_clinic
    patient = new_patient(clinic)
    command = BookAppointment.model_validate(booking_body(patient))
    key = str(uuid4())
    before = booking_effects(clinic)
    with clinic.migration.begin() as holder:
        holder.execute(text(f"LOCK TABLE public.{blocked_table} IN SHARE MODE"))
        with (
            pytest.raises(DBAPIError) as blocked,
            signed_test_transaction(
                clinic,
                clinic.owner,
                method="POST",
                path="/v1/appointments",
                purpose="APPOINTMENT_BOOKING",
                body=booking_body(patient),
                key=key,
            ) as (connection, actor),
        ):
            backend_pid = connection.scalar(text("SELECT pg_backend_pid()"))
            connection.execute(text("SET LOCAL lock_timeout = '300ms'"))
            book_appointment(connection, actor, command, key)
        assert blocked.value.orig.sqlstate == "55P03"
        with clinic.runtime.connect() as connection:
            assert_tenant_context_cleared(connection, backend_pid)
    assert booking_effects(clinic) == before
    status, saved = booking_request(
        clinic, clinic.owner, body=booking_body(patient), key=key
    )
    assert status == 201, saved
    assert saved["data"]["number"] == 1
    assert booking_effects(clinic) == (1, 1, 1, 1, 1, 1, 1, 1)


@pytest.mark.parametrize("failed_table", BOOKING_WRITE_STAGES)
def test_real_sql_error_at_each_write_stage_rolls_back_every_booking_effect(
    booking_clinic, failed_table
):
    clinic = booking_clinic
    patient = new_patient(clinic)
    command = BookAppointment.model_validate(booking_body(patient))
    key = str(uuid4())
    expected_sql = f"INSERT INTO public.{failed_table} "
    reached = []
    before = booking_effects(clinic)

    with (
        pytest.raises(DBAPIError) as failed,
        signed_test_transaction(
            clinic,
            clinic.owner,
            method="POST",
            path="/v1/appointments",
            purpose="APPOINTMENT_BOOKING",
            body=booking_body(patient),
            key=key,
        ) as (connection, actor),
    ):
        backend_pid = connection.scalar(text("SELECT pg_backend_pid()"))

        @event.listens_for(connection, "before_cursor_execute", retval=True)
        def fail_sql_write(_connection, _cursor, statement, params, _context, _many):
            if expected_sql in " ".join(statement.split()):
                reached.append(failed_table)
                return "SELECT 1 / 0", ()
            return statement, params

        book_appointment(connection, actor, command, key)

    assert reached == [failed_table]
    assert failed.value.orig.sqlstate == "22012"
    with clinic.runtime.connect() as connection:
        assert_tenant_context_cleared(connection, backend_pid)
    assert booking_effects(clinic) == before
    status, recovered = booking_request(
        clinic, clinic.owner, body=booking_body(patient), key=key
    )
    assert status == 201, recovered
    assert recovered["data"]["number"] == 1
    assert booking_effects(clinic) == (1, 1, 1, 1, 1, 1, 1, 1)


@pytest.mark.parametrize("failed_table", BOOKING_WRITE_STAGES)
def test_real_postgres_connection_loss_at_each_write_stage_rolls_back_receipt(
    booking_clinic, failed_table
):
    clinic = booking_clinic
    patient = new_patient(clinic)
    command = BookAppointment.model_validate(booking_body(patient))
    key = str(uuid4())
    terminated = []
    before = booking_effects(clinic)
    expected_sql = f"INSERT INTO public.{failed_table} "

    with (
        pytest.raises(DBAPIError) as failed,
        signed_test_transaction(
            clinic,
            clinic.owner,
            method="POST",
            path="/v1/appointments",
            purpose="APPOINTMENT_BOOKING",
            body=booking_body(patient),
            key=key,
        ) as (connection, actor),
    ):
        backend_pid = connection.scalar(text("SELECT pg_backend_pid()"))

        @event.listens_for(connection, "before_cursor_execute")
        def terminate_before_write(
            _connection, _cursor, statement, _params, _context, _many
        ):
            if expected_sql in " ".join(statement.split()):
                with clinic.runtime.connect() as killer:
                    terminated.append(
                        killer.scalar(
                            text("SELECT pg_terminate_backend(:pid, 5000)"),
                            {"pid": backend_pid},
                        )
                    )

        book_appointment(connection, actor, command, key)

    assert terminated == [True]
    assert failed.value.connection_invalidated
    assert booking_effects(clinic) == before
    with clinic.runtime.connect() as new_connection:
        assert_tenant_context_cleared(new_connection, backend_pid, terminated=True)
    status, recovered = booking_request(
        clinic, clinic.owner, body=booking_body(patient), key=key
    )
    assert status == 201, recovered
    assert recovered["data"]["number"] == 1
    assert booking_effects(clinic) == (1, 1, 1, 1, 1, 1, 1, 1)
