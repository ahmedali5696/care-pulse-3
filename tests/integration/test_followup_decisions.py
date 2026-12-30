"""B-10 signed source decisions and confirmed extensions on real PostgreSQL."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from hmac import new
from queue import Queue
from threading import Barrier, Event
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from carepulse.db import transaction
from carepulse.identity.authorization import AuthorizedStaff
from carepulse.identity.contracts import ContractError, normalize_typed_body
from carepulse.identity.receipts import Receipt, ReceiptConflict, insert_tenant_receipt
from carepulse.identity.signing import canonical_payload
from carepulse.main import app
from carepulse.visits.eligibility import extend_followup, record_followup_decision
from carepulse.visits.eligibility_contracts import (
    ExtendFollowupV2,
    FollowupDecisionPatch,
    FollowupDecisionPatchV2,
)
from postgres_locks import wait_for_postgres_lock
from pydantic import ValidationError
from runtime_identity_fixture import db_proof_headers
from sqlalchemy import event, text
from test_appointment_persistence import _activate_clinic
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_booking import booking_effects, booking_request
from test_database import admin as admin  # noqa: PLC0414
from test_database import disposable_project as disposable_project  # noqa: PLC0414
from test_database import empty_database as empty_database  # noqa: PLC0414
from test_followup_persistence import (
    _claim,
    _followup_actor,
    _v2_source,
)
from test_followup_persistence import (
    _source as _legacy_source,
)
from test_followups import (
    doctor_decision,
    followup_body,
    signed_command_transaction,
    terminal_claim,
    upgrade_replay_clinic,
)
from test_followups import followup_clinic as followup_clinic  # noqa: PLC0414
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_pricing import (
    _fresh_receptionist_session,
    _owner_changes_manager,
    _patch,
    pricing_request,
)
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414


def _actor(tenant, staff, role="DOCTOR_OWNER", *, manager=False):
    return AuthorizedStaff(tenant, staff, role, False, 0, 0, 0, manager)


def _staff_context(connection, staff):
    connection.execute(
        text("SELECT set_config('app.staff_id', :actor, true)"),
        {"actor": str(staff)},
    )


def _source(clinic):
    with transaction(clinic.migration, clinic.tenant) as connection:
        return _v2_source(connection, clinic.tenant, UUID(clinic.owner.staff_id))


def _decision(
    kind,
    revision=0,
    *,
    visit_revision=0,
    followup_revision=1,
    deadline=None,
    reason=None,
):
    decision = {"kind": kind}
    if deadline is not None:
        decision["deadline_date"] = deadline.isoformat()
    if reason is not None:
        decision["reason"] = reason
    return FollowupDecisionPatchV2.model_validate(
        {
            "followup_decision": decision,
            "expected_source_decision_revision": revision,
            "expected_visit_revision": visit_revision,
            "expected_followup_revision": followup_revision,
        }
    )


def _extension(
    source,
    appointment,
    *,
    source_revision=0,
    visit_revision=0,
    followup_revision=1,
    claim_revision=1,
    authorization_revision=0,
    appointment_revision=0,
    deadline=None,
):
    return ExtendFollowupV2.model_validate(
        {
            "appointment_id": str(appointment),
            "extended_deadline": (
                deadline or source["day"] + timedelta(days=9)
            ).isoformat(),
            "reason": "Synthetic confirmed extension",
            "expected_source_decision_revision": source_revision,
            "expected_visit_revision": visit_revision,
            "expected_followup_revision": followup_revision,
            "expected_claim_revision": claim_revision,
            "expected_authorization_revision": authorization_revision,
            "expected_appointment_revision": appointment_revision,
        }
    )


def _confirmed(clinic, source):
    status, reply = booking_request(
        clinic, clinic.owner, body=followup_body(source, offset=1), key=str(uuid4())
    )
    assert status == 201, reply
    saved = reply["data"]
    with transaction(clinic.migration, clinic.tenant) as connection:
        claim = connection.scalar(
            text("""
                SELECT id FROM public.followup_claims
                WHERE organization_id=:tenant AND appointment_id=:appointment
            """),
            {"tenant": clinic.tenant, "appointment": UUID(saved["id"])},
        )
    assert claim is not None
    return {"id": UUID(saved["id"]), "claim": claim, "saved": saved}


def test_followup_read_flags_reject_completed_followup_source(followup_clinic):
    clinic = followup_clinic
    source = _source(clinic)
    confirmed = _confirmed(clinic, source)
    terminal_claim(clinic, confirmed["saved"], status="Completed")
    status, response = booking_request(
        clinic,
        clinic.receptionist,
        method="GET",
        path=f"/v1/appointments/{confirmed['id']}",
        query={
            "intended_service_date": (source["day"] + timedelta(days=3)).isoformat()
        },
    )
    assert status == 200, response
    assert (
        response["data"]["followup_qualification"]["decision_control"]["can_revise"]
        is False
    )
    assert response["data"]["followup_control"]["can_extend"] is False
    assert response["data"]["followup_control"]["approved_deadline"] is None
    assert response["data"]["followup_control"]["current_extension"] is None
    status, detail = booking_request(
        clinic,
        clinic.receptionist,
        method="GET",
        path=f"/v1/appointments/{confirmed['id']}",
    )
    assert status == 200, detail
    assert (
        detail["data"]["decision_control"]
        == response["data"]["followup_qualification"]["decision_control"]
    )
    assert detail["data"]["decision_control"]["can_revise"] is False


def test_signed_source_detail_controls_decision_with_active_claim(followup_clinic):
    clinic = followup_clinic
    source = _source(clinic)
    confirmed = _confirmed(clinic, source)
    detail_path = f"/v1/appointments/{source['appointment']}"
    decision_path = f"/v1/visits/{source['visit']}"
    with transaction(clinic.migration, clinic.tenant) as connection:
        frozen = _frozen_claim(connection, confirmed["claim"], clinic.tenant)
    before = booking_effects(clinic)

    def read(actor, kind, role, revision, can_revise, deadline=None):
        status, detail = booking_request(clinic, actor, method="GET", path=detail_path)
        assert status == 200, detail
        data = detail["data"]
        assert "followup_qualification" not in data
        assert "followup_control" not in data
        assert data["decision_control"] == {
            "source_visit_id": str(source["visit"]),
            "source_decision_revision": revision,
            "visit_revision": 0,
            "followup_revision": 1,
            "kind": kind,
            "deadline_date": deadline,
            "completion_local_date": source["day"].isoformat(),
            "actor_role": role,
            "can_revise": can_revise,
        }
        serialized = json.dumps(data)
        assert "PRIVATE_OPERATIONAL_REASON" not in serialized
        assert "followup_decision" not in serialized
        assert "clinical_revisions" not in serialized
        return data["decision_control"]

    def decide(actor, context, decision, expected):
        body = {
            "expected_source_decision_revision": context["source_decision_revision"],
            "expected_visit_revision": context["visit_revision"],
            "expected_followup_revision": context["followup_revision"],
            "followup_decision": decision,
        }
        status, result = _signed_visit_request(
            clinic,
            actor,
            path=decision_path,
            method="PATCH",
            body=body,
            key=str(uuid4()),
        )
        assert status == expected, result
        return result

    reception = clinic.receptionist
    doctor = clinic.owner
    context = read(reception, "NO_DECISION", None, 0, True)
    decide(reception, context, {"kind": "DEFAULT"}, 200)
    context = read(reception, "DEFAULT", "RECEPTIONIST", 1, True)
    decide(
        reception, context, {"kind": "OPTED_OUT", "reason": "Receptionist reason"}, 200
    )
    context = read(doctor, "OPTED_OUT", "RECEPTIONIST", 2, True)
    deadline = (source["day"] + timedelta(days=3)).isoformat()
    decide(
        doctor,
        context,
        {
            "kind": "DEADLINE",
            "deadline_date": deadline,
            "reason": "PRIVATE_OPERATIONAL_REASON",
        },
        200,
    )
    context = read(reception, "DEADLINE", "DOCTOR_OWNER", 3, False, deadline)
    denied_before = _effects(clinic, source["visit"], "visits.followup_decision")
    decide(reception, context, {"kind": "DEFAULT"}, 403)
    assert (
        _effects(clinic, source["visit"], "visits.followup_decision") == denied_before
    )
    context = read(doctor, "DEADLINE", "DOCTOR_OWNER", 3, True, deadline)
    decide(doctor, context, {"kind": "DEFAULT"}, 200)
    read(reception, "DEFAULT", "DOCTOR_OWNER", 4, True)
    status, result = booking_request(
        clinic,
        reception,
        method="GET",
        path=detail_path,
        query={
            "intended_service_date": (source["day"] + timedelta(days=2)).isoformat()
        },
    )
    assert status == 409, result
    assert "data" not in result
    with clinic.migration.begin() as connection:
        operator = connection.scalar(
            text(
                "SELECT created_by_operator_id FROM public.organizations WHERE id=:tenant"
            ),
            {"tenant": clinic.other},
        )
        foreign_doctor = _activate_clinic(connection, clinic.other, operator)
        foreign_actor = _followup_actor(
            connection,
            SimpleNamespace(
                owner=replace(clinic.owner, organization_id=str(clinic.other))
            ),
            foreign_doctor,
        )
    with transaction(clinic.migration, clinic.other) as connection:
        foreign = _v2_source(connection, clinic.other, foreign_doctor)
    for actor in (reception, doctor):
        for hidden in (foreign["appointment"], uuid4()):
            status, result = booking_request(
                clinic, actor, method="GET", path=f"/v1/appointments/{hidden}"
            )
            assert status == 404, result
            assert "data" not in result
    target_path = f"/v1/appointments/{confirmed['id']}"
    missing = booking_request(
        clinic, foreign_actor, method="GET", path=f"/v1/appointments/{uuid4()}"
    )
    assert missing[0] == 404 and set(missing[1]) == {"error"}
    status, hidden = booking_request(
        clinic, foreign_actor, method="GET", path=target_path
    )
    assert status == 404 and set(hidden) == {"error"}
    assert missing[1]["error"]["code"] == hidden["error"]["code"] == "NOT_FOUND"
    assert missing[1]["error"]["message"] == hidden["error"]["message"]
    status, refusal = booking_request(
        clinic, replace(doctor, role="OPERATOR"), method="GET", path=target_path
    )
    assert status in (401, 403), refusal
    assert set(refusal) == {"error"}
    assert booking_effects(clinic) == before
    with transaction(clinic.migration, clinic.tenant) as connection:
        assert _frozen_claim(connection, confirmed["claim"], clinic.tenant) == frozen


def test_receptionist_extension_flag_tracks_doctor_deadline_and_effective_claim(
    followup_clinic,
):
    clinic = followup_clinic
    source = _source(clinic)
    confirmed = _confirmed(clinic, source)
    deadline = source["day"] + timedelta(days=10)
    doctor_decision(
        clinic,
        source["visit"],
        {
            "kind": "DEADLINE",
            "deadline_date": deadline.isoformat(),
            "reason": "Reviewed window",
        },
    )
    path = f"/v1/appointments/{confirmed['id']}"

    def read(actor):
        status, response = booking_request(clinic, actor, method="GET", path=path)
        assert status == 200, response
        return response["data"]["followup_control"]

    assert read(clinic.receptionist)["can_extend"] is True
    with transaction(clinic.migration, clinic.tenant) as connection:
        frozen_deadline = _frozen_claim(connection, confirmed["claim"], clinic.tenant)[
            2
        ]
    initial_control = read(clinic.receptionist)
    assert initial_control["approved_deadline"] == frozen_deadline.isoformat()
    assert initial_control["current_extension"] is None
    endpoint = f"/v1/visits/{source['visit']}/extend-followup"
    # A legitimate nonshortening authorization can equal the frozen deadline.
    # It must not be advertised as useful evidence for an outside-deadline move.
    equal = _extension(
        source, confirmed["id"], source_revision=1, deadline=frozen_deadline
    )
    status, written = _signed_visit_request(
        clinic,
        clinic.receptionist,
        path=endpoint,
        method="POST",
        body=equal.model_dump(mode="json", exclude_unset=True),
        key=str(uuid4()),
    )
    assert status == 201, written
    read_before = _effects(clinic, source["visit"], "visits.extend_followup")
    equal_control = read(clinic.receptionist)
    assert equal_control["authorization_revision"] == 1
    assert equal_control["approved_deadline"] == frozen_deadline.isoformat()
    assert equal_control["current_extension"] is None
    assert _effects(clinic, source["visit"], "visits.extend_followup") == read_before
    command = _extension(
        source,
        confirmed["id"],
        source_revision=1,
        authorization_revision=1,
        deadline=source["day"] + timedelta(days=9),
    )
    body = command.model_dump(mode="json", exclude_unset=True)
    status, written = _signed_visit_request(
        clinic,
        clinic.receptionist,
        path=endpoint,
        method="POST",
        body=body,
        key=str(uuid4()),
    )
    assert status == 201, written
    assert (
        written["data"]["extended_deadline"]
        == (source["day"] + timedelta(days=9)).isoformat()
    )
    assert read(clinic.receptionist)["can_extend"] is True
    extended_control = read(clinic.receptionist)
    assert extended_control["approved_deadline"] == frozen_deadline.isoformat()
    assert extended_control["current_extension"] == {
        "event_id": written["data"]["event_id"],
        "extended_deadline": (source["day"] + timedelta(days=9)).isoformat(),
    }
    next_command = _extension(
        source,
        confirmed["id"],
        source_revision=1,
        authorization_revision=2,
        deadline=deadline,
    )
    status, written = _signed_visit_request(
        clinic,
        clinic.receptionist,
        path=endpoint,
        method="POST",
        body=next_command.model_dump(mode="json", exclude_unset=True),
        key=str(uuid4()),
    )
    assert status == 201, written
    assert read(clinic.receptionist)["can_extend"] is False
    latest_control = read(clinic.receptionist)
    assert set(latest_control) == {
        "source_visit_id",
        "claim_id",
        "claim_revision",
        "authorization_revision",
        "source_decision_revision",
        "visit_revision",
        "followup_revision",
        "decision_kind",
        "decision_deadline_date",
        "decision_actor_role",
        "approved_deadline",
        "current_extension",
        "can_extend",
        "extension_evidence",
    }
    assert latest_control["current_extension"] == {
        "event_id": written["data"]["event_id"],
        "extended_deadline": deadline.isoformat(),
    }
    with transaction(clinic.migration, clinic.tenant) as connection:
        tail = (
            connection.execute(
                text("""
                SELECT e.kind, e.new_deadline, e.prior_deadline, e.reason,
                       e.claim_revision AS event_claim_revision,
                       e.appointment_revision,
                       e.appointment_id, e.source_visit_id, e.authorization_revision,
                       c.state, c.revision AS claim_revision,
                       t.revision AS target_revision
                FROM public.followup_authorization_events e
                JOIN public.followup_claims c
                  ON c.organization_id=e.organization_id AND c.id=e.claim_id
                JOIN public.appointments t
                  ON t.organization_id=c.organization_id AND t.id=c.appointment_id
                WHERE e.organization_id=:tenant AND e.claim_id=:claim
                ORDER BY e.authorization_revision DESC LIMIT 1
            """),
                {"tenant": clinic.tenant, "claim": confirmed["claim"]},
            )
            .mappings()
            .one()
        )
    assert tail["kind"] == "EXTENSION" and tail["state"] == "ACTIVE", dict(tail)
    assert tail["new_deadline"].isoformat() == deadline.isoformat(), dict(tail)
    assert tail["prior_deadline"] <= tail["new_deadline"], dict(tail)
    assert tail["event_claim_revision"] == tail["claim_revision"], dict(tail)
    assert tail["appointment_revision"] <= tail["target_revision"], dict(tail)
    assert (
        tail["appointment_id"] == confirmed["id"]
        and tail["source_visit_id"] == source["visit"]
    ), dict(tail)
    assert isinstance(tail["reason"], str) and tail["reason"].strip(), dict(tail)
    with transaction(clinic.migration, clinic.tenant) as connection:
        floors = (
            connection.execute(
                text("""
                SELECT (SELECT max(new_deadline) FROM public.followup_authorization_events
                        WHERE organization_id=:tenant AND claim_id=:claim
                          AND kind IN ('NEW_DATE','EXTENSION')) AS event_floor,
                       (SELECT max(extended_deadline) FROM public.followup_extensions
                        WHERE organization_id=:tenant AND claim_id=:claim) AS legacy_floor
            """),
                {"tenant": clinic.tenant, "claim": confirmed["claim"]},
            )
            .mappings()
            .one()
        )
    assert (
        max(
            value
            for value in (
                frozen_deadline,
                floors["event_floor"],
                floors["legacy_floor"],
            )
            if value is not None
        )
        == deadline
    ), dict(floors)
    assert latest_control["extension_evidence"] == {
        "approved_deadline": frozen_deadline.isoformat(),
        "effective_deadline": deadline.isoformat(),
        "latest_extension": {
            "event_id": written["data"]["event_id"],
            "authorization_revision": latest_control["authorization_revision"],
            "extended_deadline": deadline.isoformat(),
        },
    }
    assert read(clinic.owner)["can_extend"] is True

    before = _effects(clinic, source["visit"], "visits.extend_followup")
    denied = _extension(
        source,
        confirmed["id"],
        source_revision=1,
        authorization_revision=3,
        deadline=deadline + timedelta(days=1),
    )
    status, refusal = _signed_visit_request(
        clinic,
        clinic.receptionist,
        path=endpoint,
        method="POST",
        body=denied.model_dump(mode="json", exclude_unset=True),
        key=str(uuid4()),
    )
    assert status == 409, refusal
    assert _effects(clinic, source["visit"], "visits.extend_followup") == before
    # A live operational Manager receives the same permitted evidence, and the
    # session invalidated by the grant cannot read the target anymore.
    _owner_changes_manager(clinic, True, 0)
    manager = _fresh_receptionist_session(clinic, 1)
    read_before = (
        booking_effects(clinic),
        _effects(clinic, source["visit"], "visits.extend_followup"),
    )
    assert read(manager) == latest_control
    status, refusal = booking_request(
        clinic, clinic.receptionist, method="GET", path=path
    )
    assert status in (401, 403), refusal
    assert set(refusal) == {"error"}
    assert (
        booking_effects(clinic),
        _effects(clinic, source["visit"], "visits.extend_followup"),
    ) == read_before
    with clinic.migration.begin() as connection:
        connection.execute(
            text(
                "UPDATE public.staff_accounts SET enabled=false, security_revision=security_revision+1 WHERE id=:staff"
            ),
            {"staff": UUID(manager.staff_id)},
        )
    status, refusal = booking_request(clinic, manager, method="GET", path=path)
    assert status in (401, 403), refusal
    assert set(refusal) == {"error"}
    assert (
        booking_effects(clinic),
        _effects(clinic, source["visit"], "visits.extend_followup"),
    ) == read_before


def test_receptionist_extension_flag_includes_frozen_new_date_authorization(
    followup_clinic,
):
    clinic = followup_clinic
    source = _source(clinic)
    doctor_decision(
        clinic,
        source["visit"],
        {
            "kind": "DEADLINE",
            "deadline_date": (source["day"] + timedelta(days=3)).isoformat(),
            "reason": "Doctor-specific initial window",
        },
    )
    later_day = source["day"] + timedelta(days=5)
    status, booked = booking_request(
        clinic,
        clinic.owner,
        body=followup_body(
            source,
            offset=5,
            source_revision=1,
            new_booking_date_exception={
                "selected_service_date": later_day.isoformat(),
                "reason": "Doctor-specific later review",
            },
        ),
        key=str(uuid4()),
    )
    assert status == 201, booked
    doctor_decision(
        clinic,
        source["visit"],
        {
            "kind": "DEADLINE",
            "deadline_date": (source["day"] + timedelta(days=4)).isoformat(),
            "reason": "Prospective decision change",
        },
    )
    status, result = booking_request(
        clinic,
        clinic.receptionist,
        method="GET",
        path=f"/v1/appointments/{booked['data']['id']}",
    )
    assert status == 200, result
    assert result["data"]["followup_control"]["can_extend"] is False
    assert result["data"]["followup_control"]["authorization_revision"] == 1
    assert result["data"]["followup_control"]["current_extension"] is None

    before = _effects(clinic, source["visit"], "visits.extend_followup")
    attempt = _extension(
        source,
        UUID(booked["data"]["id"]),
        source_revision=2,
        authorization_revision=1,
        deadline=later_day + timedelta(days=1),
    )
    status, denial = _signed_visit_request(
        clinic,
        clinic.receptionist,
        path=f"/v1/visits/{source['visit']}/extend-followup",
        method="POST",
        body=attempt.model_dump(mode="json", exclude_unset=True),
        key=str(uuid4()),
    )
    assert status == 409, denial
    assert _effects(clinic, source["visit"], "visits.extend_followup") == before


def _signed_visit_request(
    clinic,
    actor,
    *,
    path,
    method,
    body,
    key,
    omit_key_header=False,
    purpose="VISIT_FOLLOWUP",
):
    encoded = (
        body.encode()
        if isinstance(body, str)
        else json.dumps(body, separators=(",", ":")).encode()
    )
    envelope = replace(
        actor,
        method=method,
        path=path,
        query="",
        body_sha256=sha256(encoded).hexdigest(),
        purpose=purpose,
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
            str(getattr(envelope, field)).encode(),
        )
        for field in fields
        if not (omit_key_header and field == "idempotency_key")
    ]
    headers.extend(
        (
            (b"content-type", b"application/json"),
            (b"x-carepulse-service-key", clinic.config.service_key.encode()),
            (
                b"x-carepulse-signature",
                new(
                    clinic.config.service_key.encode(),
                    canonical_payload(envelope),
                    sha256,
                )
                .hexdigest()
                .encode(),
            ),
        )
    )
    headers.extend(db_proof_headers(envelope))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "scheme": "http",
        "method": method,
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": headers,
        "client": ("synthetic", 1),
        "server": ("api", 8000),
    }
    messages = []

    async def receive():
        return {"type": "http.request", "body": encoded, "more_body": False}

    async def send(message):
        messages.append(message)

    asyncio.run(app(scope, receive, send))
    return messages[0]["status"], json.loads(
        b"".join(message.get("body", b"") for message in messages[1:])
    )


def _effects(clinic, visit, operation):
    with transaction(clinic.migration, clinic.tenant) as connection:
        _staff_context(connection, UUID(clinic.owner.staff_id))
        return connection.execute(
            text("""
            SELECT
                (SELECT clinical_revision FROM public.visits
                 WHERE organization_id=:tenant AND id=:visit),
                (SELECT count(*) FROM public.clinical_revisions
                 WHERE organization_id=:tenant AND visit_id=:visit),
                (SELECT count(*) FROM public.followup_source_decision_events
                 WHERE organization_id=:tenant AND source_visit_id=:visit),
                (SELECT count(*) FROM public.followup_authorization_events
                 WHERE organization_id=:tenant AND source_visit_id=:visit
                   AND kind='EXTENSION'),
                (SELECT count(*) FROM public.idempotency_receipts
                 WHERE organization_id=:tenant AND operation=:operation)
        """),
            {"tenant": clinic.tenant, "visit": visit, "operation": operation},
        ).one()


def test_signed_same_key_distinct_visits_conflict_without_second_decision(
    followup_clinic,
):
    clinic = followup_clinic
    app.state.service_config, app.state.db_engine = clinic.config, clinic.runtime
    sources = [_source(clinic), _source(clinic)]
    key = str(uuid4())
    body = _decision("DEFAULT").model_dump(mode="json", exclude_unset=True)
    ready = Barrier(2)

    def decide(source):
        ready.wait(timeout=15)
        return _signed_visit_request(
            clinic,
            clinic.owner,
            path=f"/v1/visits/{source['visit']}",
            method="PATCH",
            body=body,
            key=key,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(decide, source) for source in sources]
        results = [future.result(timeout=35) for future in futures]
    assert sorted(status for status, _ in results) == [200, 403], results
    assert (
        next(result for status, result in results if status == 403)["error"]["code"]
        == "FORBIDDEN"
    )
    with transaction(clinic.migration, clinic.tenant) as connection:
        _staff_context(connection, UUID(clinic.owner.staff_id))
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM public.followup_source_decision_events "
                    "WHERE organization_id=:tenant AND source_visit_id=ANY(:visits)"
                ),
                {
                    "tenant": clinic.tenant,
                    "visits": [source["visit"] for source in sources],
                },
            )
            == 1
        )
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM public.idempotency_receipts "
                    "WHERE organization_id=:tenant AND operation='visits.followup_decision' AND idempotency_key=:key"
                ),
                {"tenant": clinic.tenant, "key": key},
            )
            == 1
        )


@pytest.mark.parametrize("operation", ["decision", "extension"])
def test_signed_deep_json_denies_visit_mutation_without_evidence_or_receipt(
    followup_clinic, operation
):
    clinic = followup_clinic
    source = _source(clinic)
    if operation == "decision":
        method, path, command, expected_status = (
            "PATCH",
            f"/v1/visits/{source['visit']}",
            _decision("DEFAULT"),
            200,
        )
    else:
        confirmed = _confirmed(clinic, source)
        method, path, command, expected_status = (
            "POST",
            f"/v1/visits/{source['visit']}/extend-followup",
            _extension(source, confirmed["id"]),
            201,
        )
    body = command.model_dump(mode="json", exclude_unset=True)
    valid_json = json.dumps(body, separators=(",", ":"))
    deeply_nested = '{"deep_input":' + "[" * 12000 + "0" + "]" * 12000 + "}"
    assert len(deeply_nested.encode()) == 24016
    duplicate_key = valid_json[:-1] + ',"expected_visit_revision":0}'
    nonfinite = valid_json.replace(
        '"expected_visit_revision":0', '"expected_visit_revision":NaN'
    )
    assert '"expected_visit_revision":NaN' in nonfinite
    key = str(uuid4())
    receipt_operation = (
        f"visits.followup_{operation}"
        if operation == "decision"
        else "visits.extend_followup"
    )
    before = _effects(clinic, source["visit"], receipt_operation)
    before_booking = booking_effects(clinic)
    with clinic.migration.connect() as connection:
        before_audit = connection.scalar(
            text(
                "SELECT count(*) FROM public.sensitive_audit WHERE organization_id=:tenant"
            ),
            {"tenant": clinic.tenant},
        )
    for invalid in (deeply_nested, duplicate_key, nonfinite):
        status, refused = _signed_visit_request(
            clinic, clinic.owner, path=path, method=method, body=invalid, key=key
        )
        assert status == 422, refused
        assert (refused["error"]["code"], refused["error"]["message"]) == (
            "INVALID_INPUT",
            "Invalid request",
        )
        assert _effects(clinic, source["visit"], receipt_operation) == before
        assert booking_effects(clinic) == before_booking
        with clinic.migration.connect() as connection:
            assert (
                connection.scalar(
                    text(
                        "SELECT count(*) FROM public.sensitive_audit WHERE organization_id=:tenant"
                    ),
                    {"tenant": clinic.tenant},
                )
                == before_audit
            )

    status, saved = _signed_visit_request(
        clinic, clinic.owner, path=path, method=method, body=body, key=key
    )
    assert status == expected_status, saved
    after = _effects(clinic, source["visit"], receipt_operation)
    assert _signed_visit_request(
        clinic, clinic.owner, path=path, method=method, body=body, key=key
    ) == (expected_status, saved)
    assert _effects(clinic, source["visit"], receipt_operation) == after


@pytest.mark.parametrize("operation", ["decision", "extension"])
def test_signed_followup_surrogate_reason_denies_without_receipt(
    followup_clinic, operation
):
    clinic = followup_clinic
    source = _source(clinic)
    path = f"/v1/visits/{source['visit']}"
    method = "PATCH"
    if operation == "decision":
        body = _decision("OPTED_OUT", reason="Valid documented reason").model_dump(
            mode="json", exclude_unset=True
        )
        receipt_operation = "visits.followup_decision"
    else:
        confirmed = _confirmed(clinic, source)
        path += "/extend-followup"
        method = "POST"
        body = _extension(source, confirmed["id"]).model_dump(
            mode="json", exclude_unset=True
        )
        receipt_operation = "visits.extend_followup"
    before = _effects(clinic, source["visit"], receipt_operation)
    key = str(uuid4())
    for surrogate in ("\ud800", "\udfff"):
        bad = (
            {
                **body,
                "followup_decision": {**body["followup_decision"], "reason": surrogate},
            }
            if operation == "decision"
            else {**body, "reason": surrogate}
        )
        status, denied = _signed_visit_request(
            clinic, clinic.owner, path=path, method=method, body=bad, key=key
        )
        assert status == 422 and denied["error"]["code"] == "INVALID_INPUT"
        assert _effects(clinic, source["visit"], receipt_operation) == before

    status, accepted = _signed_visit_request(
        clinic, clinic.owner, path=path, method=method, body=body, key=key
    )
    assert status == (200 if operation == "decision" else 201), accepted
    assert _signed_visit_request(
        clinic, clinic.owner, path=path, method=method, body=body, key=key
    ) == (status, accepted)


@pytest.mark.parametrize("operation", ["opted_out", "deadline", "extension"])
def test_signed_unicode_blank_followup_reason_denies_without_evidence(
    followup_clinic, operation
):
    clinic = followup_clinic
    source = _source(clinic)
    path = f"/v1/visits/{source['visit']}"
    method = "PATCH"
    if operation == "extension":
        confirmed = _confirmed(clinic, source)
        path += "/extend-followup"
        method = "POST"
        body = _extension(source, confirmed["id"]).model_dump(
            mode="json", exclude_unset=True
        )
        receipt_operation = "visits.extend_followup"
        invalid = {**body, "reason": "\u3000"}
    else:
        body = _decision(
            "DEADLINE" if operation == "deadline" else "OPTED_OUT",
            deadline=source["day"] + timedelta(days=8)
            if operation == "deadline"
            else None,
            reason="Approved clinical decision",
        ).model_dump(mode="json", exclude_unset=True)
        receipt_operation = "visits.followup_decision"
        invalid = {
            **body,
            "followup_decision": {**body["followup_decision"], "reason": "\u3000"},
        }
    before = _effects(clinic, source["visit"], receipt_operation)
    key = str(uuid4())
    status, refused = _signed_visit_request(
        clinic, clinic.owner, path=path, method=method, body=invalid, key=key
    )
    assert status == 422 and refused["error"]["code"] == "INVALID_INPUT"
    assert _effects(clinic, source["visit"], receipt_operation) == before
    status, accepted = _signed_visit_request(
        clinic, clinic.owner, path=path, method=method, body=body, key=key
    )
    assert status == (201 if operation == "extension" else 200), accepted
    assert _signed_visit_request(
        clinic, clinic.owner, path=path, method=method, body=body, key=key
    ) == (status, accepted)


def _frozen_claim(connection, claim, tenant):
    return connection.execute(
        text("""
        SELECT c.state, c.revision, c.approved_deadline, c.policy_snapshot,
               p.entitlement_provenance, p.base_egp, p.net_egp,
               a.service_date, a.status, a.revision AS appointment_revision
        FROM public.followup_claims c
        JOIN public.appointment_price_snapshots p
          ON (p.organization_id,p.appointment_id)=(c.organization_id,c.appointment_id)
        JOIN public.appointments a
          ON (a.organization_id,a.id)=(c.organization_id,c.appointment_id)
        WHERE c.organization_id=:tenant AND c.id=:claim
    """),
        {"tenant": tenant, "claim": claim},
    ).one()


@pytest.mark.parametrize("kind", ["DEFAULT", "OPTED_OUT", "DEADLINE"])
def test_doctor_decision_appends_actual_operational_evidence_without_clinical_change(
    patient_backend, kind
):
    clinic = patient_backend
    tenant, doctor, migration = (
        clinic.tenant,
        UUID(clinic.owner.staff_id),
        clinic.migration,
    )
    source = _source(clinic)
    command = _decision(
        kind,
        deadline=source["day"] + timedelta(days=14) if kind == "DEADLINE" else None,
        reason="Synthetic Doctor restriction" if kind != "DEFAULT" else None,
    )
    with signed_command_transaction(clinic, command, visit=source["visit"]) as (
        connection,
        actor,
        key,
    ):
        projection, revision = record_followup_decision(
            connection, actor, source["visit"], command, key
        )
        assert (projection["revision"], revision, projection["visit_revision"]) == (
            1,
            1,
            0,
        )
        assert projection["followup_decision"] == command.followup_decision.model_dump(
            mode="json", exclude_none=True
        )
        connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    with migration.connect() as connection:
        assert connection.execute(
            text(
                "SELECT clinical_revision, followup_decision FROM public.visits WHERE id=:visit"
            ),
            {"visit": source["visit"]},
        ).one() == (0, None)
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM public.clinical_revisions WHERE visit_id=:visit"
                ),
                {"visit": source["visit"]},
            )
            == 0
        )
        event = connection.execute(
            text("""
            SELECT e.source_revision, e.actor_staff_id, e.actor_role,
                   e.before_decision, e.decision, e.clinical_revision,
                   a.before_state, a.after_state
            FROM public.followup_source_decision_events e
            JOIN public.sensitive_audit a ON a.id=e.sensitive_audit_id
            WHERE e.organization_id=:tenant AND e.source_visit_id=:visit
        """),
            {"tenant": tenant, "visit": source["visit"]},
        ).one()
    assert (event.source_revision, event.actor_staff_id, event.actor_role) == (
        1,
        doctor,
        "DOCTOR_OWNER",
    )
    assert event.before_decision is None
    assert event.decision == projection["followup_decision"]
    assert event.clinical_revision == 0
    assert event.before_state["source_revision"] == 0
    assert event.after_state["source_revision"] == 1


@pytest.mark.parametrize("manager", [False, True])
def test_receptionist_can_amend_own_decision_with_authorship_preserved(
    patient_backend, manager
):
    clinic = patient_backend
    tenant, migration = clinic.tenant, clinic.migration
    staff = UUID(clinic.receptionist.staff_id)
    identity = clinic.receptionist
    if manager:
        _owner_changes_manager(clinic, True, 0)
        identity = _fresh_receptionist_session(clinic, 1)
    source = _source(clinic)
    command = _decision(
        "DEADLINE",
        deadline=source["day"] + timedelta(days=12),
        reason="Receptionist operational decision",
    )
    with signed_command_transaction(
        clinic, command, visit=source["visit"], actor=identity
    ) as (connection, actor, key):
        first, _ = record_followup_decision(
            connection,
            actor,
            source["visit"],
            command,
            key,
        )
    command = _decision("DEFAULT", 1)
    with signed_command_transaction(
        clinic, command, visit=source["visit"], actor=identity
    ) as (connection, actor, key):
        second, _ = record_followup_decision(
            connection, actor, source["visit"], command, key
        )
        assert (first["revision"], second["revision"]) == (1, 2)
    with migration.connect() as connection:
        assert connection.execute(
            text(
                "SELECT clinical_revision, followup_decision FROM public.visits WHERE id=:visit"
            ),
            {"visit": source["visit"]},
        ).one() == (0, None)
        events = connection.execute(
            text("""
            SELECT source_revision, actor_staff_id, actor_role, before_decision, decision
            FROM public.followup_source_decision_events
            WHERE organization_id=:tenant AND source_visit_id=:visit
            ORDER BY source_revision
        """),
            {"tenant": tenant, "visit": source["visit"]},
        ).all()
    assert [
        (row.source_revision, row.actor_staff_id, row.actor_role) for row in events
    ] == [(1, staff, "RECEPTIONIST"), (2, staff, "RECEPTIONIST")]
    assert events[1].before_decision == events[0].decision
    assert events[1].decision == {"kind": "DEFAULT"}


@pytest.mark.parametrize("restriction", ["OPTED_OUT", "DEADLINE"])
def test_receptionist_cannot_replace_actual_doctor_restriction(
    patient_backend, restriction
):
    clinic = patient_backend
    source = _source(clinic)
    command = _decision(
        restriction,
        deadline=source["day"] + timedelta(days=3)
        if restriction == "DEADLINE"
        else None,
        reason="Doctor clinical restriction",
    )
    with signed_command_transaction(clinic, command, visit=source["visit"]) as (
        connection,
        actor,
        key,
    ):
        record_followup_decision(
            connection,
            actor,
            source["visit"],
            command,
            key,
        )
    command = _decision("DEFAULT", 1)
    with signed_command_transaction(
        clinic, command, visit=source["visit"], actor=clinic.receptionist
    ) as (connection, actor, key):
        with pytest.raises(ContractError) as denied:
            record_followup_decision(
                connection,
                actor,
                source["visit"],
                command,
                key,
            )
        assert denied.value.status_code == 403
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM public.followup_source_decision_events WHERE source_visit_id=:visit"
                ),
                {"visit": source["visit"]},
            )
            == 1
        )


@pytest.mark.parametrize(
    ("case", "status", "code"),
    [
        ("before_completion", 422, None),
        ("stale_source", 409, "STALE_REVISION"),
        ("stale_visit", 409, "STALE_REVISION"),
        ("stale_policy", 409, "STALE_REVISION"),
        ("operator", 403, None),
        ("disabled", 403, None),
    ],
)
def test_denied_decision_keeps_clinical_operational_and_receipt_evidence_empty(
    patient_backend, case, status, code
):
    clinic = patient_backend
    tenant = clinic.tenant
    source = _source(clinic)
    command = _decision(
        "DEADLINE",
        revision=int(case == "stale_source"),
        visit_revision=int(case == "stale_visit"),
        followup_revision=2 if case == "stale_policy" else 1,
        deadline=source["day"]
        + timedelta(days=-1 if case == "before_completion" else 8),
        reason="Synthetic operational decision",
    )
    if case == "disabled":
        with clinic.migration.begin() as connection:
            connection.execute(
                text(
                    "UPDATE public.staff_accounts SET enabled=false, security_revision=security_revision+1 WHERE id=:staff"
                ),
                {"staff": UUID(clinic.receptionist.staff_id)},
            )
    with (
        pytest.raises(ContractError) as denied,
        signed_command_transaction(
            clinic,
            command,
            visit=source["visit"],
            actor=clinic.receptionist if case == "disabled" else clinic.owner,
        ) as (
            connection,
            actor,
            key,
        ),
    ):
        record_followup_decision(
            connection,
            replace(actor, role="OPERATOR", _legacy_bulk_reschedule=False)
            if case == "operator"
            else actor,
            source["visit"],
            command,
            key,
        )
    assert (denied.value.status_code, denied.value.code) == (status, code)
    with transaction(clinic.migration, tenant) as connection:
        assert connection.execute(
            text(
                "SELECT clinical_revision, followup_decision FROM public.visits WHERE id=:visit"
            ),
            {"visit": source["visit"]},
        ).one() == (0, None)
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM public.followup_source_decision_events WHERE source_visit_id=:visit"
                ),
                {"visit": source["visit"]},
            )
            == 0
        )
        assert (
            connection.scalar(
                text("""
            SELECT count(*) FROM public.idempotency_receipts
            WHERE organization_id=:tenant AND operation='visits.followup_decision'
        """),
                {"tenant": tenant},
            )
            == 0
        )


def test_v2_dto_rejects_clinical_fields_missing_reason_and_partial_tokens():
    for fields in (
        {
            "followup_decision": {"kind": "OPTED_OUT", "reason": " "},
            "expected_source_decision_revision": 0,
            "expected_visit_revision": 0,
            "expected_followup_revision": 1,
        },
        {
            "followup_decision": {"kind": "DEFAULT"},
            "expected_visit_revision": 0,
            "expected_source_decision_revision": 0,
            "expected_followup_revision": 1,
            "diagnosis": "override",
        },
        {
            "followup_decision": {"kind": "DEFAULT"},
            "expected_visit_revision": 0,
            "expected_source_decision_revision": 0,
        },
    ):
        with pytest.raises(ValidationError):
            FollowupDecisionPatchV2.model_validate(fields)
    with pytest.raises(ValidationError):
        ExtendFollowupV2.model_validate(
            {
                "appointment_id": str(uuid4()),
                "extended_deadline": "2026-11-10",
                "reason": "",
                "expected_source_decision_revision": 0,
                "expected_visit_revision": 0,
                "expected_followup_revision": 1,
                "expected_claim_revision": 1,
                "expected_authorization_revision": 0,
                "expected_appointment_revision": 0,
            }
        )


@pytest.mark.parametrize(
    ("operation", "method", "success_status"),
    [("decision", "PATCH", 200), ("extension", "POST", 201)],
)
@pytest.mark.parametrize("staff_kind", ["owner", "receptionist"])
def test_signed_v2_receipt_replay_conflict_and_revoked_session(
    followup_clinic, operation, method, success_status, staff_kind
):
    clinic = followup_clinic
    source = _source(clinic)
    confirmed = _confirmed(clinic, source) if operation == "extension" else None
    actor = getattr(clinic, staff_kind)
    path = f"/v1/visits/{source['visit']}"
    if operation == "decision":
        command = _decision("OPTED_OUT", reason="Actual staff operational reason")
        changed_decision = {"kind": "DEFAULT"}
        receipt_operation = "visits.followup_decision"
    else:
        path += "/extend-followup"
        command = _extension(source, confirmed["id"])
        receipt_operation = "visits.extend_followup"
    body = command.model_dump(mode="json", exclude_unset=True)
    changed = (
        {**body, "followup_decision": changed_decision}
        if operation == "decision"
        else {**body, "reason": "Different operational reason"}
    )
    before = _effects(clinic, source["visit"], receipt_operation)
    assert before == (0, 0, 0, 0, 0)

    for options, expected in (
        ({"key": ""}, 422),
        ({"key": str(uuid4()), "omit_key_header": True}, 401),
    ):
        refused_status, refused = _signed_visit_request(
            clinic, actor, path=path, method=method, body=body, **options
        )
        assert refused_status == expected, refused
        assert "data" not in refused
    for wrong_method, wrong_purpose in (
        ("GET", "VISIT_FOLLOWUP"),
        (method, "APPOINTMENT_BOOKING"),
    ):
        refused_status, refused = _signed_visit_request(
            clinic,
            actor,
            path=path,
            method=wrong_method,
            body=body,
            key=str(uuid4()),
            purpose=wrong_purpose,
        )
        assert refused_status == 403, refused
        assert "data" not in refused
    assert _effects(clinic, source["visit"], receipt_operation) == before

    key = str(uuid4())
    accepted_status, accepted = _signed_visit_request(
        clinic, actor, path=path, method=method, body=body, key=key
    )
    assert accepted_status == success_status, accepted
    assert accepted["revision"] == accepted["data"]["revision"] == 1
    assert accepted["data"]["visit_revision"] == 0
    assert accepted["data"]["actor_role"] == (
        "DOCTOR_OWNER" if staff_kind == "owner" else "RECEPTIONIST"
    )
    assert UUID(accepted["data"]["event_id"])
    after = _effects(clinic, source["visit"], receipt_operation)
    assert after == (
        0,
        0,
        int(operation == "decision"),
        int(operation == "extension"),
        1,
    )

    price_status, price = pricing_request(
        clinic,
        clinic.owner,
        method="PATCH",
        body=_patch(expected_price_revision=3, standard_new_exam_egp="125.00"),
        key=str(uuid4()),
    )
    assert price_status == 200, price
    assert _signed_visit_request(
        clinic, actor, path=path, method=method, body=body, key=key
    ) == (success_status, accepted)
    conflict_status, refused = _signed_visit_request(
        clinic, actor, path=path, method=method, body=changed, key=key
    )
    assert conflict_status == 409, refused
    assert refused["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    assert "data" not in refused
    assert _effects(clinic, source["visit"], receipt_operation) == after

    with clinic.migration.begin() as connection:
        connection.execute(
            text('DELETE FROM public."session" WHERE id=:id'),
            {"id": actor.session_id},
        )
    revoked_status, refused = _signed_visit_request(
        clinic, actor, path=path, method=method, body=body, key=key
    )
    assert revoked_status in (401, 403), refused
    assert "data" not in refused
    assert _effects(clinic, source["visit"], receipt_operation) == after


@pytest.mark.parametrize(
    ("operation", "method", "success_status"),
    [("decision", "PATCH", 200), ("extension", "POST", 201)],
)
def test_signed_followup_retry_waits_for_organization_lock_then_replays(
    followup_clinic, operation, method, success_status
):
    clinic = followup_clinic
    app.state.service_config, app.state.db_engine = clinic.config, clinic.runtime
    source = _source(clinic)
    path = f"/v1/visits/{source['visit']}"
    if operation == "decision":
        command = _decision("OPTED_OUT", reason="Reviewed decision")
    else:
        confirmed = _confirmed(clinic, source)
        command = _extension(source, confirmed["id"])
        path += "/extend-followup"
    body = command.model_dump(mode="json", exclude_unset=True)
    receipt_operation = f"visits.{'followup_decision' if operation == 'decision' else 'extend_followup'}"
    before = _effects(clinic, source["visit"], receipt_operation)
    key = str(uuid4())
    receipt_inserted = Event()
    release_original = Event()
    retry_started = Event()
    original_pid = []
    retry_pid = []

    def hold_original_receipt(connection, _cursor, statement, _params, _context, _many):
        if (
            "INSERT INTO public.idempotency_receipts" in statement
            and not receipt_inserted.is_set()
        ):
            original_pid.append(
                connection.connection.driver_connection.info.backend_pid
            )
            receipt_inserted.set()
            assert release_original.wait(timeout=30)

    def observe_signed_retry(connection, _cursor, statement, _params, _context, _many):
        if receipt_inserted.is_set() and "public.f01_activate()" in statement:
            retry_pid.append(connection.connection.driver_connection.info.backend_pid)
            retry_started.set()

    def signed_request():
        return _signed_visit_request(
            clinic, clinic.owner, path=path, method=method, body=body, key=key
        )

    event.listen(clinic.runtime, "after_cursor_execute", hold_original_receipt)
    event.listen(clinic.runtime, "before_cursor_execute", observe_signed_retry)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            original_future = pool.submit(signed_request)
            try:
                assert receipt_inserted.wait(timeout=15)
                retry_future = pool.submit(signed_request)
                assert retry_started.wait(timeout=15)
                with clinic.migration.connect() as observer:
                    wait_for_postgres_lock(observer, retry_pid[0], original_pid[0])
                assert _effects(clinic, source["visit"], receipt_operation) == before
            finally:
                release_original.set()
            original = original_future.result(timeout=30)
            replay = retry_future.result(timeout=30)
    finally:
        release_original.set()
        event.remove(clinic.runtime, "before_cursor_execute", observe_signed_retry)
        event.remove(clinic.runtime, "after_cursor_execute", hold_original_receipt)

    assert original == replay
    assert original[0] == success_status
    assert original[1]["revision"] == original[1]["data"]["revision"] == 1
    assert _effects(clinic, source["visit"], receipt_operation) == (
        before[0],
        before[1],
        before[2] + int(operation == "decision"),
        before[3] + int(operation == "extension"),
        before[4] + 1,
    )


@pytest.mark.parametrize(
    "revoke_first", [True, False], ids=["revoke-first", "retry-first"]
)
def test_signed_decision_receipt_replay_serializes_with_staff_revocation(
    patient_backend, revoke_first
):
    clinic = patient_backend
    actor = clinic.receptionist
    source = _source(clinic)
    body = _decision("DEFAULT").model_dump(mode="json", exclude_unset=True)
    changed = {**body, "followup_decision": {"kind": "OPTED_OUT", "reason": "changed"}}
    path = f"/v1/visits/{source['visit']}"
    key = str(uuid4())
    accepted = _signed_visit_request(
        clinic, actor, path=path, method="PATCH", body=body, key=key
    )
    assert accepted[0] == 200, accepted
    saved_query = text("""
        SELECT request_digest, result_projection, result_revision,
          (SELECT count(*) FROM public.followup_source_decision_events
           WHERE organization_id=:tenant AND source_visit_id=:visit) AS events
        FROM public.idempotency_receipts
        WHERE organization_id=:tenant AND idempotency_key=:key
          AND operation='visits.followup_decision'
    """)
    saved_params = {"tenant": clinic.tenant, "visit": source["visit"], "key": key}
    with clinic.migration.connect() as connection:
        frozen = connection.execute(saved_query, saved_params).one()
    runtime_pid = Queue(maxsize=1)
    receipt_reached = Event()
    allow_receipt = Event()

    def observe_sql(connection, cursor, statement, parameters, context, executemany):
        marker = (
            "SELECT public.f01_activate()"
            if revoke_first
            else "FROM public.idempotency_receipts AS r"
        )
        if marker in statement and runtime_pid.empty():
            runtime_pid.put(cursor.connection.info.backend_pid)
            if not revoke_first:
                receipt_reached.set()
                assert allow_receipt.wait(timeout=10)

    def retry():
        return _signed_visit_request(
            clinic, actor, path=path, method="PATCH", body=body, key=key
        )

    def revoke():
        with clinic.migration.begin() as connection:
            revoker_pid = connection.scalar(text("SELECT pg_backend_pid()"))
            revocation_started.put(revoker_pid)
            connection.execute(
                text("""
                    UPDATE public.staff_accounts
                    SET enabled=false, security_revision=security_revision+1
                    WHERE organization_id=:tenant AND id=:staff
                """),
                {"tenant": clinic.tenant, "staff": UUID(actor.staff_id)},
            )

    revocation_started = Queue(maxsize=1)
    event.listen(clinic.runtime, "before_cursor_execute", observe_sql)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            if revoke_first:
                with clinic.migration.connect() as holder:
                    tx = holder.begin()
                    try:
                        holder_pid = holder.scalar(text("SELECT pg_backend_pid()"))
                        holder.execute(
                            text("""
                                UPDATE public.staff_accounts
                                SET enabled=false, security_revision=security_revision+1
                                WHERE organization_id=:tenant AND id=:staff
                            """),
                            {
                                "tenant": clinic.tenant,
                                "staff": UUID(actor.staff_id),
                            },
                        )
                        in_flight = pool.submit(retry)
                        waiter_pid = runtime_pid.get(timeout=10)
                        with clinic.migration.connect() as observer:
                            wait_for_postgres_lock(observer, waiter_pid, holder_pid)
                    finally:
                        tx.commit()
                assert in_flight.result(timeout=15)[0] == 403
            else:
                in_flight = pool.submit(retry)
                assert receipt_reached.wait(timeout=10)
                holder_pid = runtime_pid.get(timeout=10)
                revoked = pool.submit(revoke)
                waiter_pid = revocation_started.get(timeout=10)
                with clinic.migration.connect() as observer:
                    wait_for_postgres_lock(observer, waiter_pid, holder_pid)
                allow_receipt.set()
                assert in_flight.result(timeout=15) == accepted
                revoked.result(timeout=15)
    finally:
        allow_receipt.set()
        event.remove(clinic.runtime, "before_cursor_execute", observe_sql)

    denied_codes = []
    for candidate in (body, changed):
        denied = _signed_visit_request(
            clinic, actor, path=path, method="PATCH", body=candidate, key=key
        )
        assert denied[0] == 403, denied
        assert "data" not in denied[1]
        denied_codes.append(denied[1]["error"]["code"])
    assert denied_codes == ["FORBIDDEN", "FORBIDDEN"]
    with clinic.migration.connect() as connection:
        assert connection.execute(saved_query, saved_params).one() == frozen


@pytest.mark.parametrize(
    "bad_body",
    [
        '{"followup_decision":{"kind":"DEFAULT","kind":"OPTED_OUT"},"expected_source_decision_revision":0,"expected_visit_revision":0,"expected_followup_revision":1}',
        '{"followup_decision":{"kind":"DEFAULT"},"expected_source_decision_revision":0,"expected_visit_revision":0}',
        '{"followup_decision":{"kind":"DEFAULT"},"expected_source_decision_revision":0,"expected_visit_revision":0,"expected_followup_revision":1,"medical_notes":"hidden"}',
        '{"followup_decision":{"kind":"DEFAULT"},"expected_source_decision_revision":null,"expected_visit_revision":0,"expected_followup_revision":1}',
    ],
)
def test_signed_partial_duplicate_or_hybrid_v2_request_denies_without_evidence(
    patient_backend, bad_body
):
    clinic = patient_backend
    source = _source(clinic)
    status, refused = _signed_visit_request(
        clinic,
        clinic.owner,
        path=f"/v1/visits/{source['visit']}",
        method="PATCH",
        body=bad_body,
        key=str(uuid4()),
    )
    assert status == 422, refused
    assert "data" not in refused
    assert _effects(clinic, source["visit"], "visits.followup_decision") == (
        0,
        0,
        0,
        0,
        0,
    )


def test_signed_committed_v1_replays_exact_original_digest_including_null_distinction(
    patient_backend,
):
    clinic = patient_backend
    source = _source(clinic)
    visit_id = source["visit"]
    key = str(uuid4())
    command = FollowupDecisionPatch.model_validate(
        {"followup_decision": {"kind": "DEFAULT"}, "expected_visit_revision": 0}
    )
    body = command.model_dump(mode="json", exclude_unset=True)
    historical = {
        "visit_id": str(visit_id),
        "followup_decision": {"kind": "DEFAULT"},
        "revision": 0,
    }
    digest = sha256(visit_id.bytes + normalize_typed_body(command)).hexdigest()
    with transaction(clinic.migration, clinic.tenant) as connection:
        _staff_context(connection, UUID(clinic.owner.staff_id))
        insert_tenant_receipt(
            connection,
            Receipt(
                actor_id=UUID(clinic.owner.staff_id),
                operation="visits.followup_decision",
                idempotency_key=key,
                request_digest=digest,
                result_projection=historical,
                result_revision=0,
                organization_id=clinic.tenant,
                staff_id=UUID(clinic.owner.staff_id),
            ),
        )
    path = f"/v1/visits/{visit_id}"
    assert _signed_visit_request(
        clinic, clinic.owner, path=path, method="PATCH", body=body, key=key
    ) == (200, {"data": historical, "revision": 0})
    with_null = {**body, "followup_decision": {"kind": "DEFAULT", "reason": None}}
    conflict_status, conflict = _signed_visit_request(
        clinic, clinic.owner, path=path, method="PATCH", body=with_null, key=key
    )
    assert conflict_status == 409, conflict
    assert conflict["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    unavailable_status, unavailable = _signed_visit_request(
        clinic, clinic.owner, path=path, method="PATCH", body=body, key=str(uuid4())
    )
    assert unavailable_status == 409, unavailable
    for candidate in (body, with_null):
        hidden_status, hidden = _signed_visit_request(
            clinic,
            clinic.owner,
            path=f"/v1/visits/{uuid4()}",
            method="PATCH",
            body=candidate,
            key=key,
        )
        assert hidden_status == 404, hidden
        assert "data" not in hidden
    with transaction(clinic.migration, clinic.tenant) as connection:
        stored = connection.execute(
            text("""
            SELECT request_digest, result_projection, result_revision
            FROM public.idempotency_receipts WHERE organization_id=:tenant
              AND operation='visits.followup_decision' AND idempotency_key=:key
        """),
            {"tenant": clinic.tenant, "key": key},
        ).one()
    assert stored == (digest, historical, 0)
    assert _effects(clinic, visit_id, "visits.followup_decision") == (0, 0, 0, 0, 1)


def test_f01_signed_pre0029_v1_extension_receipt_survives_upgrade_and_authority_checks(
    patient_backend, admin, empty_database
):
    # Local import avoids the historical migration test's fixture-helper import cycle.
    from test_followup_migration import _historical_extension, _predecessor
    from test_visit_migration import _upgrade

    migration, runtime, tenant, doctor = _predecessor(admin, empty_database)
    try:
        _upgrade(migration, "0024_b06_followup_window")
        session_id = f"synthetic-b10-v1-extension-{uuid4()}"
        with migration.begin() as connection:
            connection.execute(
                text("""
                    INSERT INTO public."session"
                        (id, "userId", token, "expiresAt", "createdAt", "updatedAt",
                         "securityRevision", "absoluteDeadline", "lastActivity")
                    SELECT :session, s.auth_user_id, :token,
                           now() + interval '1 hour', now(), now(), 0,
                           now() + interval '1 hour', now()
                    FROM public.staff_accounts s
                    WHERE s.organization_id=:tenant AND s.id=:doctor
                """),
                {
                    "session": session_id,
                    "token": str(uuid4()),
                    "tenant": tenant,
                    "doctor": doctor,
                },
            )
        with transaction(migration, tenant) as connection:
            assert (
                connection.scalar(text("SELECT session_user")) == "carepulse_migration"
            )
            source = _legacy_source(connection, tenant, doctor)
            claim = _claim(connection, tenant, source)
            key = str(uuid4())
            command, original = _historical_extension(
                connection, tenant, doctor, source, claim, key
            )
        typed_body = command.model_dump(mode="json", exclude_unset=True)
        digest = sha256(
            source["visit"].bytes + normalize_typed_body(command)
        ).hexdigest()
        receipt_sql = text("""
            SELECT request_digest, result_projection, result_revision
            FROM public.idempotency_receipts
            WHERE organization_id=:tenant AND operation='visits.extend_followup'
              AND idempotency_key=:key
        """)
        receipt_args = {"tenant": tenant, "key": key}
        with migration.connect() as connection:
            original_receipt = connection.execute(receipt_sql, receipt_args).one()
        assert original_receipt == (digest, original, 2)
        _upgrade(migration, "0029_b10_followup_writers")
        with migration.connect() as connection:
            assert (
                connection.execute(receipt_sql, receipt_args).one() == original_receipt
            )

        actor = replace(
            patient_backend.owner,
            organization_id=str(tenant),
            staff_id=str(doctor),
            session_id=session_id,
        )
        clinic = SimpleNamespace(
            tenant=tenant,
            runtime=runtime,
            migration=migration,
            owner=actor,
            config=patient_backend.config,
        )
        upgrade_replay_clinic(clinic, patient_backend, admin)
        with clinic.runtime.connect() as connection:
            assert connection.scalar(text("SELECT session_user")) == "carepulse_api"
        with migration.connect() as connection:
            assert (
                connection.execute(receipt_sql, receipt_args).one() == original_receipt
            )
        path = f"/v1/visits/{source['visit']}/extend-followup"
        before = _effects(clinic, source["visit"], "visits.extend_followup")
        assert _signed_visit_request(
            clinic, actor, path=path, method="POST", body=typed_body, key=key
        ) == (201, {"data": original, "revision": 2})
        changed = {**typed_body, "reason": "Different reason"}
        status, conflict = _signed_visit_request(
            clinic, actor, path=path, method="POST", body=changed, key=key
        )
        assert status == 409, conflict
        assert conflict["error"]["code"] == "IDEMPOTENCY_CONFLICT"
        assert (
            _signed_visit_request(
                clinic,
                actor,
                path=path,
                method="POST",
                body=typed_body,
                key=str(uuid4()),
            )[0]
            == 409
        )
        for candidate in (typed_body, changed):
            status, refusal = _signed_visit_request(
                clinic,
                actor,
                path=f"/v1/visits/{uuid4()}/extend-followup",
                method="POST",
                body=candidate,
                key=key,
            )
            assert status == 404, refusal
            assert "data" not in refusal
        status, refusal = _signed_visit_request(
            clinic,
            actor,
            path=path,
            method="POST",
            body=changed,
            key=key,
            purpose="APPOINTMENT_BOOKING",
        )
        assert status == 403, refusal
        assert "data" not in refusal
        with migration.begin() as connection:
            connection.execute(
                text('DELETE FROM public."session" WHERE id=:session'),
                {"session": session_id},
            )
        for candidate in (typed_body, changed):
            status, refusal = _signed_visit_request(
                clinic, actor, path=path, method="POST", body=candidate, key=key
            )
            assert status in (401, 403), refusal
            assert "data" not in refusal
        with migration.connect() as connection:
            assert (
                connection.execute(receipt_sql, receipt_args).one() == original_receipt
            )
            assert (
                connection.scalar(
                    text(
                        "SELECT count(*) FROM public.followup_extensions WHERE claim_id=:claim"
                    ),
                    {"claim": claim["claim"]},
                )
                == 1
            )
        assert _effects(clinic, source["visit"], "visits.extend_followup") == before
    finally:
        app.state.db_engine, app.state.gate_engine = (
            patient_backend.runtime,
            patient_backend.gate,
        )
        if "clinic" in locals() and hasattr(clinic, "gate"):
            clinic.runtime.dispose()
            clinic.gate.dispose()
        runtime.dispose()
        migration.dispose()


@pytest.mark.parametrize(
    "corruption",
    [
        "extra_field",
        "altered_decision",
        "altered_revision",
        "nested_followup_revision",
        "boolean_followup_revision",
        "wrong_followup_revision",
        "nested_reason",
    ],
)
def test_invalid_saved_v2_decision_receipt_denies_before_digest_conflict(
    patient_backend, corruption
):
    clinic = patient_backend
    source = _source(clinic)
    path = f"/v1/visits/{source['visit']}"
    command = _decision("DEFAULT")
    body = command.model_dump(mode="json", exclude_unset=True)
    status, accepted = _signed_visit_request(
        clinic, clinic.owner, path=path, method="PATCH", body=body, key=str(uuid4())
    )
    assert status == 200, accepted
    key = str(uuid4())
    saved_projection = dict(accepted["data"])
    if corruption == "extra_field":
        saved_projection["medical_notes"] = "restricted narrative"
    elif corruption == "altered_decision":
        saved_projection["followup_decision"] = {
            "kind": "OPTED_OUT",
            "reason": "forged",
        }
    elif corruption == "altered_revision":
        saved_projection["source_decision_revision"] += 1
    elif corruption == "nested_followup_revision":
        saved_projection["followup_revision"] = {"clinical_notes": "private"}
    elif corruption == "boolean_followup_revision":
        saved_projection["followup_revision"] = True
    elif corruption == "wrong_followup_revision":
        saved_projection["followup_revision"] += 1
    else:
        saved_projection["followup_decision"] = {
            "kind": "OPTED_OUT",
            "reason": {"clinical_notes": "private"},
        }
    with transaction(clinic.migration, clinic.tenant) as connection:
        _staff_context(connection, UUID(clinic.owner.staff_id))
        insert_tenant_receipt(
            connection,
            Receipt(
                actor_id=UUID(clinic.owner.staff_id),
                operation="visits.followup_decision",
                idempotency_key=key,
                request_digest=sha256(
                    source["visit"].bytes + normalize_typed_body(command)
                ).hexdigest(),
                result_projection=saved_projection,
                result_revision=accepted["revision"],
                organization_id=clinic.tenant,
                staff_id=UUID(clinic.owner.staff_id),
            ),
        )
    with clinic.migration.connect() as connection:
        frozen = connection.execute(
            text("""
            SELECT result_projection, request_digest, result_revision
            FROM public.idempotency_receipts
            WHERE organization_id=:tenant AND operation='visits.followup_decision'
              AND idempotency_key=:key
        """),
            {"tenant": clinic.tenant, "key": key},
        ).one()
    for candidate in (
        body,
        {**body, "followup_decision": {"kind": "OPTED_OUT", "reason": "changed"}},
    ):
        denial_status, denied = _signed_visit_request(
            clinic, clinic.owner, path=path, method="PATCH", body=candidate, key=key
        )
        assert denial_status == 403, denied
        assert "data" not in denied
    with clinic.migration.connect() as connection:
        assert (
            connection.execute(
                text("""
            SELECT result_projection, request_digest, result_revision
            FROM public.idempotency_receipts
            WHERE organization_id=:tenant AND operation='visits.followup_decision'
              AND idempotency_key=:key
        """),
                {"tenant": clinic.tenant, "key": key},
            ).one()
            == frozen
        )
    assert _effects(clinic, source["visit"], "visits.followup_decision") == (
        0,
        0,
        1,
        0,
        2,
    )


@pytest.mark.parametrize(
    "corruption",
    [
        "deadline",
        "nested_followup_revision",
        "boolean_followup_revision",
        "wrong_followup_revision",
        "nested_claim_revision",
    ],
)
def test_saved_v2_extension_receipt_must_match_immutable_authorization_event(
    followup_clinic, corruption
):
    clinic = followup_clinic
    source = _source(clinic)
    confirmed = _confirmed(clinic, source)
    command = _extension(source, confirmed["id"])
    body = command.model_dump(mode="json", exclude_unset=True)
    path = f"/v1/visits/{source['visit']}/extend-followup"
    status, accepted = _signed_visit_request(
        clinic, clinic.owner, path=path, method="POST", body=body, key=str(uuid4())
    )
    assert status == 201, accepted
    altered = dict(accepted["data"])
    if corruption == "deadline":
        altered["extended_deadline"] = (source["day"] + timedelta(days=10)).isoformat()
    elif corruption == "nested_followup_revision":
        altered["followup_revision"] = {"clinical_notes": "private"}
    elif corruption == "boolean_followup_revision":
        altered["followup_revision"] = False
    elif corruption == "wrong_followup_revision":
        altered["followup_revision"] += 1
    else:
        altered["claim_revision"] = ["private clinical details"]
    key = str(uuid4())
    with transaction(clinic.migration, clinic.tenant) as connection:
        _staff_context(connection, UUID(clinic.owner.staff_id))
        insert_tenant_receipt(
            connection,
            Receipt(
                actor_id=UUID(clinic.owner.staff_id),
                operation="visits.extend_followup",
                idempotency_key=key,
                request_digest=sha256(
                    source["visit"].bytes + normalize_typed_body(command)
                ).hexdigest(),
                result_projection=altered,
                result_revision=accepted["revision"],
                organization_id=clinic.tenant,
                staff_id=UUID(clinic.owner.staff_id),
            ),
        )
    for attempted in (body, {**body, "reason": "Different reason"}):
        denied, response = _signed_visit_request(
            clinic,
            clinic.owner,
            path=path,
            method="POST",
            body=attempted,
            key=key,
        )
        assert denied == 403, response
        assert "data" not in response
    assert _effects(clinic, source["visit"], "visits.extend_followup") == (
        0,
        0,
        0,
        1,
        2,
    )


def test_receptionist_cannot_recover_legacy_doctor_reason_from_saved_receipt(
    patient_backend,
):
    clinic = patient_backend
    source = _source(clinic)
    visit_id = source["visit"]
    key = str(uuid4())
    command = FollowupDecisionPatch.model_validate(
        {
            "followup_decision": {
                "kind": "OPTED_OUT",
                "reason": "Protected Doctor narrative",
            },
            "expected_visit_revision": 0,
        }
    )
    payload = command.model_dump(mode="json", exclude_unset=True)
    digest = sha256(visit_id.bytes + normalize_typed_body(command)).hexdigest()
    receptionist = UUID(clinic.receptionist.staff_id)
    with transaction(clinic.migration, clinic.tenant) as connection:
        _staff_context(connection, receptionist)
        insert_tenant_receipt(
            connection,
            Receipt(
                actor_id=receptionist,
                operation="visits.followup_decision",
                idempotency_key=key,
                request_digest=digest,
                result_projection={
                    "visit_id": str(visit_id),
                    "revision": 0,
                    "followup_decision": payload["followup_decision"],
                },
                result_revision=0,
                organization_id=clinic.tenant,
                staff_id=receptionist,
            ),
        )
    for candidate in (payload, {**payload, "expected_visit_revision": 1}):
        status, denied = _signed_visit_request(
            clinic,
            clinic.receptionist,
            path=f"/v1/visits/{visit_id}",
            method="PATCH",
            body=candidate,
            key=key,
        )
        assert status == 403, denied
        assert "data" not in denied
    assert _effects(clinic, visit_id, "visits.followup_decision") == (0, 0, 0, 0, 1)


def test_post_confirmation_doctor_restriction_leaves_original_entitlement_frozen(
    followup_clinic,
):
    clinic = followup_clinic
    source = _source(clinic)
    confirmed = _confirmed(clinic, source)
    command = _decision("OPTED_OUT", reason="Doctor later restriction")
    key = str(uuid4())
    with transaction(clinic.migration, clinic.tenant) as connection:
        frozen = _frozen_claim(connection, confirmed["claim"], clinic.tenant)
    with signed_command_transaction(
        clinic, command, visit=source["visit"], key=key
    ) as (connection, actor, _):
        original = record_followup_decision(
            connection, actor, source["visit"], command, key
        )
        assert original[1] == 1
    with signed_command_transaction(
        clinic, command, visit=source["visit"], key=key
    ) as (connection, actor, _):
        assert (
            record_followup_decision(connection, actor, source["visit"], command, key)
            == original
        )
    changed = _decision("DEFAULT", 1)
    with (
        signed_command_transaction(clinic, changed, visit=source["visit"], key=key) as (
            connection,
            actor,
            _,
        ),
        pytest.raises(ReceiptConflict),
    ):
        record_followup_decision(connection, actor, source["visit"], changed, key)
    with transaction(clinic.migration, clinic.tenant) as connection:
        assert _frozen_claim(connection, confirmed["claim"], clinic.tenant) == frozen


def test_confirmed_extension_appends_authorization_without_clinical_or_price_change(
    followup_clinic,
):
    clinic = followup_clinic
    source = _source(clinic)
    confirmed = _confirmed(clinic, source)
    command = _extension(source, confirmed["id"])
    key = str(uuid4())
    with transaction(clinic.migration, clinic.tenant) as connection:
        frozen = _frozen_claim(connection, confirmed["claim"], clinic.tenant)
    with signed_command_transaction(
        clinic, command, visit=source["visit"], key=key
    ) as (connection, actor, _):
        original = extend_followup(connection, actor, source["visit"], command, key)
        assert original[1] == original[0]["revision"] == 1
        assert (original[0]["claim_revision"], original[0]["visit_revision"]) == (1, 0)
        connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    with transaction(clinic.migration, clinic.tenant) as connection:
        assert _frozen_claim(connection, confirmed["claim"], clinic.tenant) == frozen
        assert connection.execute(
            text(
                "SELECT clinical_revision, followup_decision FROM public.visits WHERE id=:visit"
            ),
            {"visit": source["visit"]},
        ).one() == (0, None)
    with signed_command_transaction(
        clinic, command, visit=source["visit"], key=key
    ) as (connection, actor, _):
        assert (
            extend_followup(connection, actor, source["visit"], command, key)
            == original
        )
    command = _extension(source, confirmed["id"], authorization_revision=1)
    with signed_command_transaction(clinic, command, visit=source["visit"]) as (
        connection,
        actor,
        next_key,
    ):
        repeated = extend_followup(
            connection,
            actor,
            source["visit"],
            command,
            next_key,
        )
        assert repeated[1] == 2
    with clinic.migration.connect() as connection:
        assert _frozen_claim(connection, confirmed["claim"], clinic.tenant) == frozen
        events = connection.execute(
            text("""
            SELECT e.authorization_revision, e.kind, e.prior_deadline,
                   e.new_deadline, e.claim_revision, e.clinical_revision,
                   e.actor_staff_id, e.actor_role, a.before_state, a.after_state
            FROM public.followup_authorization_events e
            JOIN public.sensitive_audit a ON a.id=e.sensitive_audit_id
            WHERE e.organization_id=:tenant AND e.claim_id=:claim
            ORDER BY e.authorization_revision
        """),
            {"tenant": clinic.tenant, "claim": confirmed["claim"]},
        ).all()
    assert len(events) == 2
    assert [event.authorization_revision for event in events] == [1, 2]
    assert [event.kind for event in events] == ["EXTENSION", "EXTENSION"]
    assert [event.prior_deadline for event in events] == [
        source["day"] + timedelta(days=7),
        source["day"] + timedelta(days=9),
    ]
    assert all(
        event.new_deadline == source["day"] + timedelta(days=9) for event in events
    )
    assert all(
        (
            event.claim_revision,
            event.clinical_revision,
            event.actor_staff_id,
            event.actor_role,
        )
        == (1, 0, actor.staff_id, "DOCTOR_OWNER")
        for event in events
    )

    # --- Settlement across Waiting / In Examination / terminal states ---
    # Same test identity: the Booked extension above is now followed on the
    # real signed stack through check-in, admission (extension committed
    # before admission verified afterward, then extended again in
    # examination), and lawful terminal transitions whose signed detail
    # carries the historical-only shape (null legacy/dedicated evidence,
    # retained claim advanced by one, exact terminal history row).
    from test_appointment_persistence import _admit_saved, _seed_waiting_entry

    def detail_of(appointment_id):
        status, reply = booking_request(
            clinic,
            clinic.owner,
            method="GET",
            path=f"/v1/appointments/{appointment_id}",
        )
        assert status == 200, reply
        return reply["data"]

    def extend_from_detail(src, appointment_id, deadline):
        detail = detail_of(appointment_id)
        control = detail["followup_control"]
        command = _extension(
            src,
            appointment_id,
            source_revision=control["source_decision_revision"],
            visit_revision=control["visit_revision"],
            followup_revision=control["followup_revision"],
            claim_revision=control["claim_revision"],
            authorization_revision=control["authorization_revision"],
            appointment_revision=detail["revision"],
            deadline=deadline,
        )
        status, written = _signed_visit_request(
            clinic,
            clinic.receptionist,
            path=f"/v1/visits/{src['visit']}/extend-followup",
            method="POST",
            body=command.model_dump(mode="json", exclude_unset=True),
            key=str(uuid4()),
        )
        assert status == 201, written
        return written["data"], detail_of(appointment_id)

    def frozen_of(claim_id):
        with transaction(clinic.migration, clinic.tenant) as connection:
            return _frozen_claim(connection, claim_id, clinic.tenant)

    def assert_terminal_shape(detail, receipt, frozen):
        control = detail["followup_control"]
        assert control["claim_revision"] == receipt["claim_revision"] + 1
        assert control["approved_deadline"] is None
        assert control["current_extension"] is None
        assert control["extension_evidence"] is None
        assert control["can_extend"] is False
        assert any(
            entry["appointment_revision"] == detail["revision"]
            and entry["new_status"] == detail["status"]
            and entry["new_service_date"] == detail["service_date"]
            for entry in detail["history"]
        ), detail["history"]
        # Frozen terms are indices 2..7 (approved deadline through service
        # date); claim/appointment status and revisions legitimately move.
        assert (
            tuple(frozen_of(detail["followup_control"]["claim_id"]))[2:8]
            == tuple(frozen)[2:8]
        )

    # Waiting: a next-day confirmed claim moved to Waiting with the same
    # genuine history/queue-entry construction _admit_saved uses, then
    # extended through the signed API. (A same-day Follow-up booking is
    # correctly denied by counted uniqueness against the Completed source.)
    source_w = _source(clinic)
    waiting_confirmed = _confirmed(clinic, source_w)
    doctor_id = UUID(clinic.owner.staff_id)
    with transaction(clinic.migration, clinic.tenant) as connection:
        connection.execute(
            text("SELECT set_config('app.staff_id', :actor, true)"),
            {"actor": str(doctor_id)},
        )
        assert (
            connection.scalar(
                text("""
                UPDATE public.appointments
                SET status='Waiting', revision=1
                WHERE organization_id=:tenant AND id=:id
                  AND status='Booked' AND revision=0
                RETURNING id
            """),
                {"tenant": clinic.tenant, "id": waiting_confirmed["id"]},
            )
            is not None
        )
        connection.execute(
            text("""
                INSERT INTO public.appointment_history (
                    id, organization_id, appointment_id, appointment_revision,
                    action, old_status, new_status, old_service_date, new_service_date,
                    old_number, new_number, actor_staff_id, actor_role,
                    reason, price_snapshot_appointment_id)
                SELECT :history, a.organization_id, a.id, 1,
                       'STATUS', 'Booked', 'Waiting', a.service_date, a.service_date,
                       a.current_number, a.current_number, :actor, 'DOCTOR_OWNER',
                       'Synthetic lifecycle', a.id
                FROM public.appointments a
                WHERE a.organization_id=:tenant AND a.id=:id
            """),
            {
                "history": uuid4(),
                "tenant": clinic.tenant,
                "id": waiting_confirmed["id"],
                "actor": doctor_id,
            },
        )
        _seed_waiting_entry(
            connection,
            clinic.tenant,
            doctor_id,
            waiting_confirmed["saved"],
            doctor_id,
        )
    waiting_frozen = frozen_of(waiting_confirmed["claim"])
    waiting_detail = detail_of(waiting_confirmed["id"])
    assert waiting_detail["status"] == "Waiting"
    waiting_deadline = source_w["day"] + timedelta(days=9)
    waiting_receipt, waiting_after = extend_from_detail(
        source_w, waiting_confirmed["id"], waiting_deadline
    )
    waiting_control = waiting_after["followup_control"]
    assert waiting_after["status"] == "Waiting"
    assert waiting_control["approved_deadline"] == waiting_frozen[2].isoformat()
    assert waiting_control["extension_evidence"] == {
        "approved_deadline": waiting_frozen[2].isoformat(),
        "effective_deadline": waiting_deadline.isoformat(),
        "latest_extension": {
            "event_id": waiting_receipt["event_id"],
            "authorization_revision": waiting_control["authorization_revision"],
            "extended_deadline": waiting_deadline.isoformat(),
        },
    }
    assert frozen_of(waiting_confirmed["claim"]) == waiting_frozen

    # In Examination on a separate claim: extend while Booked, admit, then
    # verify the pre-admission extension afterward and extend again.
    source3 = _source(clinic)
    exam_confirmed = _confirmed(clinic, source3)
    exam_frozen = frozen_of(exam_confirmed["claim"])
    booked_deadline = source3["day"] + timedelta(days=9)
    booked_receipt, _ = extend_from_detail(
        source3, exam_confirmed["id"], booked_deadline
    )
    with transaction(clinic.migration, clinic.tenant) as connection:
        _admit_saved(
            connection,
            clinic.tenant,
            doctor_id,
            exam_confirmed["saved"],
            complete=False,
        )
    exam_detail = detail_of(exam_confirmed["id"])
    assert exam_detail["status"] == "In Examination"
    exam_control = exam_detail["followup_control"]
    assert exam_control["approved_deadline"] is None
    assert exam_control["current_extension"] is None
    assert (
        exam_control["extension_evidence"]["latest_extension"]["event_id"]
        == booked_receipt["event_id"]
    )
    assert (
        exam_control["extension_evidence"]["effective_deadline"]
        == booked_deadline.isoformat()
    )
    exam_deadline = booked_deadline + timedelta(days=2)
    exam_receipt, exam_after = extend_from_detail(
        source3, exam_confirmed["id"], exam_deadline
    )
    assert (
        exam_after["followup_control"]["extension_evidence"]["latest_extension"][
            "event_id"
        ]
        == exam_receipt["event_id"]
    )
    assert tuple(frozen_of(exam_confirmed["claim"]))[2:8] == tuple(exam_frozen)[2:8]
    with transaction(clinic.migration, clinic.tenant) as connection:
        assert connection.execute(
            text(
                "SELECT clinical_revision, followup_decision FROM public.visits WHERE id=:visit"
            ),
            {"visit": source3["visit"]},
        ).one() == (0, None)

    terminal_claim(
        clinic, exam_confirmed["saved"], status="Completed", pre_admitted=True
    )
    terminal_detail = detail_of(exam_confirmed["id"])
    assert terminal_detail["status"] == "Completed"
    assert_terminal_shape(terminal_detail, exam_receipt, exam_frozen)

    source2 = _source(clinic)
    confirmed2 = _confirmed(clinic, source2)
    frozen2 = frozen_of(confirmed2["claim"])
    cancel_receipt, _ = extend_from_detail(
        source2, confirmed2["id"], source2["day"] + timedelta(days=9)
    )
    terminal_claim(clinic, confirmed2["saved"], status="Cancelled")
    cancelled_detail = detail_of(confirmed2["id"])
    assert cancelled_detail["status"] == "Cancelled"
    assert_terminal_shape(cancelled_detail, cancel_receipt, frozen2)


@pytest.mark.parametrize(
    ("case", "status", "code"),
    [
        ("wrong_target", 409, None),
        ("stale_source", 409, "STALE_REVISION"),
        ("stale_visit", 409, "STALE_REVISION"),
        ("stale_policy", 409, "STALE_REVISION"),
        ("stale_claim", 409, "STALE_REVISION"),
        ("stale_authorization", 409, "STALE_REVISION"),
        ("stale_appointment", 409, "STALE_REVISION"),
        ("shorten", 422, None),
        ("released", 409, None),
        ("consumed", 409, None),
    ],
)
def test_denied_extension_preserves_claim_and_has_no_new_authorization_evidence(
    followup_clinic, case, status, code
):
    clinic = followup_clinic
    source = _source(clinic)
    confirmed = _confirmed(clinic, source)
    if case in ("released", "consumed"):
        terminal_claim(
            clinic,
            confirmed["saved"],
            status="Cancelled" if case == "released" else "Completed",
        )
        status_code, terminal_detail = booking_request(
            clinic,
            clinic.receptionist,
            method="GET",
            path=f"/v1/appointments/{confirmed['id']}",
        )
        assert status_code == 200, terminal_detail
        assert terminal_detail["data"]["followup_control"]["approved_deadline"] is None
        assert terminal_detail["data"]["followup_control"]["current_extension"] is None
    command = _extension(
        source,
        uuid4() if case == "wrong_target" else confirmed["id"],
        source_revision=int(case == "stale_source"),
        visit_revision=int(case == "stale_visit"),
        followup_revision=2 if case == "stale_policy" else 1,
        claim_revision=0 if case == "stale_claim" else 1,
        authorization_revision=int(case == "stale_authorization"),
        appointment_revision=2 if case == "stale_appointment" else 0,
        deadline=source["day"] + timedelta(days=6) if case == "shorten" else None,
    )
    with transaction(clinic.migration, clinic.tenant) as connection:
        frozen = _frozen_claim(connection, confirmed["claim"], clinic.tenant)
    with (
        pytest.raises(ContractError) as denied,
        signed_command_transaction(clinic, command, visit=source["visit"]) as (
            connection,
            actor,
            key,
        ),
    ):
        extend_followup(
            connection,
            actor,
            source["visit"],
            command,
            key,
        )
    assert (denied.value.status_code, denied.value.code) == (status, code)
    with transaction(clinic.migration, clinic.tenant) as connection:
        assert _frozen_claim(connection, confirmed["claim"], clinic.tenant) == frozen
        assert (
            connection.scalar(
                text("""
            SELECT count(*) FROM public.followup_authorization_events
            WHERE organization_id=:tenant AND claim_id=:claim AND kind='EXTENSION'
        """),
                {"tenant": clinic.tenant, "claim": confirmed["claim"]},
            )
            == 0
        )
        assert (
            connection.scalar(
                text("SELECT clinical_revision FROM public.visits WHERE id=:visit"),
                {"visit": source["visit"]},
            )
            == 0
        )
        assert (
            connection.scalar(
                text("""
            SELECT count(*) FROM public.idempotency_receipts
            WHERE organization_id=:tenant AND operation='visits.extend_followup'
        """),
                {"tenant": clinic.tenant},
            )
            == 0
        )
