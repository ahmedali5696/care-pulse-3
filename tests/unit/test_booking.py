"""B-09 booking intent and no-authority projection boundaries."""

import asyncio
import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import Mock
from urllib.parse import urlencode
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from carepulse.appointments.book import validate_booking_date
from carepulse.appointments.booking_contracts import AppointmentQuery, BookAppointment
from carepulse.appointments.queries import (
    _collection_projections,
    _projection,
    confirmed_followup_control,
)
from carepulse.appointments.routes import router as appointment_router
from carepulse.identity.authorization import AuthorizedStaff
from carepulse.identity.contracts import (
    ContractError,
    contract_exception_handler,
    error_response,
    normalized_request_digest,
)
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError

CAIRO = ZoneInfo("Africa/Cairo")


def _valid_command():
    return {
        "patient_id": str(uuid4()),
        "service_date": "2026-11-01",
        "requested_service_type": "NEW_EXAMINATION",
        "discount": {"discount_type": "NONE", "discount_value": "0"},
        "expected_base_egp": "100.00",
        "expected_net_egp": "100.00",
        "expected_price_revision": 1,
        "expected_schedule_revision": 1,
    }


@pytest.mark.parametrize("numeric", [1, 1.0])
def test_fallback_reaffirmation_requires_json_boolean_true(numeric):
    body = {
        **_valid_command(),
        "requested_service_type": "FOLLOW_UP",
        "expected_followup_revision": 1,
        "fallback_acknowledgment": {
            "service_type": "NEW_EXAMINATION",
            "discount_reaffirmed": numeric,
        },
    }
    with pytest.raises(ValidationError):
        BookAppointment.model_validate_json(json.dumps(body))
    body["fallback_acknowledgment"]["discount_reaffirmed"] = True
    assert (
        BookAppointment.model_validate_json(json.dumps(body)).source_family == "common"
    )


@pytest.mark.parametrize(
    "source_tokens",
    [
        {"expected_source_revision": 0, "expected_source_decision_revision": None},
        {"expected_source_revision": 0, "expected_visit_revision": None},
        {"expected_source_revision": 0, "new_booking_date_exception": None},
        {
            "expected_source_decision_revision": 0,
            "expected_visit_revision": 0,
            "expected_source_revision": None,
        },
    ],
)
def test_referenced_source_rejects_null_foreign_family_keys(source_tokens):
    body = {
        **_valid_command(),
        "requested_service_type": "FOLLOW_UP",
        "source_visit_id": str(uuid4()),
        "expected_followup_revision": 1,
        **source_tokens,
    }
    with pytest.raises(ValidationError):
        BookAppointment.model_validate(body)


def test_common_source_null_tokens_preserve_original_request_digests():
    original = {
        **_valid_command(),
        "requested_service_type": "FOLLOW_UP",
        "expected_followup_revision": 1,
        "fallback_acknowledgment": {
            "service_type": "NEW_EXAMINATION",
            "discount_reaffirmed": True,
        },
    }
    explicit_null = {
        **original,
        "source_visit_id": None,
        "expected_source_revision": None,
    }
    v2_null = {
        **original,
        "source_visit_id": None,
        "expected_source_decision_revision": None,
        "expected_visit_revision": None,
    }
    for body in (original, explicit_null, v2_null):
        command = BookAppointment.model_validate(body)
        assert command.source_family == "common"
        expected = hashlib.sha256(
            json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        assert normalized_request_digest(command) == expected
    assert normalized_request_digest(BookAppointment.model_validate(original)) != (
        normalized_request_digest(BookAppointment.model_validate(explicit_null))
    )


@pytest.mark.parametrize(
    "invalid_fields",
    [
        {"status": "Waiting"},
        {"lane": "EMERGENCY"},
        {"doctor_staff_id": str(uuid4())},
        {"organization_id": str(uuid4())},
        {"number": 200},
        {"price_snapshot": {"net_egp": "0.00"}},
        {"expected_base_egp": 100.0},
        {"expected_net_egp": 100},
        {"expected_source_revision": True},
        {"expected_schedule_revision": -1},
        {"requested_service_type": "FOLLOW_UP"},
        {"source_visit_id": str(uuid4())},
        {"starts_at": "2026-11-01T09:00:00+02:00"},
    ],
)
def test_forbidden_authority_and_unqualified_booking_intents_rejected(invalid_fields):
    with pytest.raises(ValidationError):
        BookAppointment.model_validate({**_valid_command(), **invalid_fields})


@pytest.mark.parametrize("reason", [None, " ", "bad\x00reason", "bad\ud800reason"])
def test_discount_reason_is_validated_before_booking_transaction(reason):
    body = _valid_command()
    body["discount"] = {
        "discount_type": "FIXED",
        "discount_value": "5.00",
        "discount_reason": reason,
    }
    with pytest.raises(ValidationError):
        BookAppointment.model_validate(body)
    body["discount"]["discount_reason"] = "  approved hardship  "
    assert BookAppointment.model_validate(body).discount.discount_reason == (
        "  approved hardship  "
    )


def test_untimed_and_complete_timed_intents_have_distinct_fields():
    open_booking = BookAppointment.model_validate(_valid_command())
    assert open_booking.starts_at is open_booking.ends_at is None
    timed = BookAppointment.model_validate(
        {
            **_valid_command(),
            "starts_at": "2026-11-01T09:00:00+02:00",
            "ends_at": "2026-11-01T09:30:00+02:00",
        }
    )
    assert timed.starts_at is not None and timed.ends_at is not None


@pytest.mark.parametrize(
    "invalid_date",
    [
        "2026-11-01T00:00:00",
        "2026-11-01T00:00:00+02:00",
        1793491200,
        "1793491200",
        "2026-11-1",
        "2026-02-30",
        date(2026, 11, 1),
    ],
)
def test_booking_and_appointment_query_reject_noncanonical_dates(invalid_date):
    with pytest.raises(ValidationError):
        BookAppointment.model_validate(
            {**_valid_command(), "service_date": invalid_date}
        )
    with pytest.raises(ValidationError):
        AppointmentQuery.model_validate({"service_date": invalid_date})


@pytest.mark.parametrize(
    "invalid_date",
    ["2026-11-01T00:00:00", "2026-11-01T00:00:00+02:00", 1793491200, "2026-11-1"],
)
def test_booking_and_appointment_query_reject_noncanonical_dates_with_http_422(
    invalid_date,
):
    app = FastAPI()
    app.include_router(appointment_router)
    app.add_exception_handler(ContractError, contract_exception_handler)
    app.add_exception_handler(
        RequestValidationError, lambda _request, _error: error_response(422)
    )

    def request(method, *, body=None, query=None):
        payload = json.dumps(body).encode() if body is not None else b""
        messages = []

        async def receive():
            return {"type": "http.request", "body": payload, "more_body": False}

        async def send(message):
            messages.append(message)

        asyncio.run(
            app(
                {
                    "type": "http",
                    "asgi": {"version": "3.0"},
                    "http_version": "1.1",
                    "scheme": "http",
                    "method": method,
                    "path": "/v1/appointments",
                    "raw_path": b"/v1/appointments",
                    "query_string": urlencode(query or {}).encode(),
                    "root_path": "",
                    "headers": [(b"content-type", b"application/json")],
                    "client": ("synthetic", 1),
                    "server": ("api", 8000),
                },
                receive,
                send,
            )
        )
        return messages[0]["status"], json.loads(
            b"".join(message.get("body", b"") for message in messages[1:])
        )

    for status, response in (
        request("POST", body={**_valid_command(), "service_date": invalid_date}),
        request("GET", query={"service_date": str(invalid_date)}),
    ):
        assert status == 422
        assert response["error"]["code"] == "INVALID_INPUT"


def test_booking_and_appointment_query_parse_canonical_date():
    day = date(2026, 11, 1)
    assert BookAppointment.model_validate(_valid_command()).service_date == day
    assert (
        AppointmentQuery.model_validate({"service_date": day.isoformat()}).service_date
        == day
    )


def test_booking_date_has_no_arbitrary_future_horizon():
    now = datetime(2026, 10, 30, 10, 0, tzinfo=UTC)
    today = now.astimezone(CAIRO).date()
    with pytest.raises(ContractError) as invalid:
        validate_booking_date(today - timedelta(days=1), now)
    assert invalid.value.status_code == 409
    for day in (today, today + timedelta(days=366), today + timedelta(days=3650)):
        validate_booking_date(day, now)


def test_operational_projection_excludes_clinical_visit_content_and_preserves_percent():
    row = {
        "id": uuid4(),
        "patient_id": uuid4(),
        "doctor_staff_id": uuid4(),
        "service_date": date(2026, 11, 1),
        "status": "Booked",
        "service_type": "NEW_EXAMINATION",
        "classification": "ROUTINE",
        "lane": "MAIN",
        "booking_mode": "OPEN",
        "starts_at": None,
        "ends_at": None,
        "current_number": 8,
        "revision": 0,
        "base_egp": Decimal("100.00"),
        "discount_type": "PERCENT",
        "discount_value": Decimal("12.345"),
        "discount_reason": "Authorized",
        "is_free": False,
        "net_egp": Decimal("87.66"),
        "pricing_version": 2,
        "creation_standard_base_egp": Decimal("100.00"),
    }
    projection = _projection(row)
    assert projection["discount_value"] == "12.345"
    assert projection["net_egp"] == "87.66"
    assert projection["number"] == 8
    assert set(projection) == set(row) - {"current_number"} | {"number"}
    assert "visit" not in projection and "diagnosis" not in projection


@pytest.mark.parametrize(
    "invalid", ["missing", "foreign", "duplicate", "null", "nonstring", "blank"]
)
def test_collection_projection_rejects_incomplete_or_invalid_name_mapping(invalid):
    first, second, foreign = uuid4(), uuid4(), uuid4()
    good_name = "Synthetic Patient Name"
    names = {
        "missing": [(first, good_name)],
        "foreign": [(first, good_name), (foreign, good_name)],
        "duplicate": [(first, good_name), (second, good_name), (second, good_name)],
        "null": [(first, good_name), (second, None)],
        "nonstring": [(first, good_name), (second, 123)],
        "blank": [(first, good_name), (second, " ")],
    }
    connection = Mock()
    connection.execute.return_value.all.return_value = names[invalid]
    with pytest.raises(ContractError) as unavailable:
        _collection_projections(connection, [{"id": first}, {"id": second}])
    assert unavailable.value.status_code == 503


@pytest.mark.parametrize(
    "changed",
    [
        None,
        "visit_revision",
        "followup_revision",
        "authorization_revision",
        "source_decision_revision",
        "source_appointment_revision",
        "claim_revision",
        "target_revision",
        "outer_revision",
    ],
)
def test_legacy_followup_evidence_requires_unchanged_read_snapshot(changed):
    actor = AuthorizedStaff(uuid4(), uuid4(), "RECEPTIONIST", False, 0, 0, 0, False)
    target_appointment_id = uuid4()
    source_visit_id = uuid4()
    tail_event_id = uuid4()
    claim = {
        "id": uuid4(),
        "source_visit_id": source_visit_id,
        "claim_revision": 1,
        "state": "ACTIVE",
        "approved_deadline": date(2026, 11, 8),
        "visit_revision": 0,
        "source_doctor_id": uuid4(),
        "source_decision_revision": None,
        "provenance_state": None,
        "decision": None,
        "decision_actor_role": None,
        "source_status": "Completed",
        "source_type": "NEW_EXAMINATION",
        "source_classification": "ROUTINE",
        "source_appointment_id": uuid4(),
        "source_appointment_revision": 1,
        "source_matches": True,
        "source_ledger_matches": True,
        "claim_matches": True,
        "target_matches": True,
        "completion_date": date(2026, 11, 1),
        "event_deadline": date(2026, 11, 10),
        "legacy_deadline": None,
        "authorization_revision": 1,
        "target_revision": 0,
        "target_classification": "ROUTINE",
        "target_lane": "MAIN",
        "target_status": "Booked",
        "price_provenance_matches": True,
        "followup_revision": 1,
        "extension_id": tail_event_id,
        "extension_deadline": date(2026, 11, 10),
        "target_appointment_id": target_appointment_id,
        "tail_event_id": tail_event_id,
        "tail_kind": "EXTENSION",
        "tail_new_deadline": date(2026, 11, 10),
        "tail_prior_deadline": date(2026, 11, 8),
        "tail_authorization_revision": 1,
        "tail_claim_revision": 1,
        "tail_appointment_id": target_appointment_id,
        "tail_source_visit_id": source_visit_id,
        "tail_appointment_revision": 0,
        "tail_reason": "Synthetic extension reason",
    }
    rechecked = dict(claim)
    if changed and changed != "outer_revision":
        rechecked[changed] = (rechecked[changed] or 0) + 1
    connection = Mock()
    connection.execute.return_value.mappings.return_value.one_or_none.side_effect = [
        claim,
        rechecked,
    ]
    connection.scalar.return_value = {"state": "VERIFIED"}
    control = confirmed_followup_control(
        connection, actor, uuid4(), int(changed == "outer_revision")
    )
    assert control["approved_deadline"] == ("2026-11-08" if changed is None else None)
    assert control["current_extension"] == (
        {"event_id": str(claim["extension_id"]), "extended_deadline": "2026-11-10"}
        if changed is None
        else None
    )
    assert control["extension_evidence"] == (
        {
            "approved_deadline": "2026-11-08",
            "effective_deadline": "2026-11-10",
            "latest_extension": {
                "event_id": str(tail_event_id),
                "authorization_revision": 1,
                "extended_deadline": "2026-11-10",
            },
        }
        if changed is None
        else None
    )


def _c2_claim(**overrides):
    target_appointment_id = uuid4()
    source_visit_id = uuid4()
    tail_event_id = uuid4()
    claim = {
        "id": uuid4(),
        "source_visit_id": source_visit_id,
        "claim_revision": 1,
        "state": "ACTIVE",
        "approved_deadline": date(2026, 11, 8),
        "visit_revision": 0,
        "source_doctor_id": uuid4(),
        "source_decision_revision": 1,
        "provenance_state": "VERIFIED",
        "decision": {"kind": "DEFAULT"},
        "decision_actor_role": "RECEPTIONIST",
        "source_status": "Completed",
        "source_type": "NEW_EXAMINATION",
        "source_classification": "ROUTINE",
        "source_appointment_id": uuid4(),
        "source_appointment_revision": 1,
        "source_matches": True,
        "source_ledger_matches": True,
        "claim_matches": True,
        "target_matches": True,
        "completion_date": date(2026, 11, 1),
        "event_deadline": date(2026, 11, 10),
        "legacy_deadline": None,
        "authorization_revision": 1,
        "target_revision": 3,
        "target_classification": "ROUTINE",
        "target_lane": "MAIN",
        "target_status": "In Examination",
        "price_provenance_matches": True,
        "followup_revision": 1,
        "extension_id": tail_event_id,
        "extension_deadline": date(2026, 11, 10),
        "target_appointment_id": target_appointment_id,
        "tail_event_id": tail_event_id,
        "tail_kind": "EXTENSION",
        "tail_new_deadline": date(2026, 11, 10),
        "tail_prior_deadline": date(2026, 11, 8),
        "tail_authorization_revision": 1,
        "tail_claim_revision": 1,
        "tail_appointment_id": target_appointment_id,
        "tail_source_visit_id": source_visit_id,
        "tail_appointment_revision": 2,
        "tail_reason": "Synthetic extension reason",
    }
    claim.update(overrides)
    return claim


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        (
            {},
            {
                "approved_deadline": "2026-11-08",
                "effective_deadline": "2026-11-10",
                "latest_extension": {
                    "event_id": "tail",
                    "authorization_revision": 1,
                    "extended_deadline": "2026-11-10",
                },
            },
        ),
        (
            {
                "authorization_revision": 0,
                "event_deadline": None,
                "tail_event_id": None,
            },
            {
                "approved_deadline": "2026-11-08",
                "effective_deadline": "2026-11-08",
                "latest_extension": None,
            },
        ),
        (
            {
                "authorization_revision": 1,
                "tail_kind": "NEW_DATE",
                "tail_new_deadline": date(2026, 11, 9),
                "event_deadline": date(2026, 11, 9),
            },
            {
                "approved_deadline": "2026-11-08",
                "effective_deadline": "2026-11-09",
                "latest_extension": None,
            },
        ),
        (
            {
                "legacy_deadline": date(2026, 11, 9),
                "event_deadline": None,
                "authorization_revision": 0,
                "tail_event_id": None,
            },
            {
                "approved_deadline": "2026-11-08",
                "effective_deadline": "2026-11-09",
                "latest_extension": None,
            },
        ),
        ({"tail_reason": None}, None),
        ({"tail_prior_deadline": date(2026, 11, 11)}, None),
        ({"tail_appointment_id": uuid4()}, None),
        ({"tail_authorization_revision": 0}, None),
        ({"tail_appointment_revision": 4}, None),
        ({"target_status": "Completed"}, None),
    ],
)
def test_dedicated_extension_evidence_binds_tail_and_floor(overrides, expected):
    actor = AuthorizedStaff(uuid4(), uuid4(), "RECEPTIONIST", False, 0, 0, 0, False)
    claim = _c2_claim(**overrides)
    if expected is not None and expected["latest_extension"] is not None:
        expected = {
            **expected,
            "latest_extension": {
                **expected["latest_extension"],
                "event_id": str(claim["tail_event_id"]),
            },
        }
    connection = Mock()
    connection.execute.return_value.mappings.return_value.one_or_none.return_value = (
        claim
    )
    control = confirmed_followup_control(
        connection, actor, uuid4(), claim["target_revision"]
    )
    assert control["extension_evidence"] == expected
    assert control["approved_deadline"] is None
    assert control["current_extension"] is None
