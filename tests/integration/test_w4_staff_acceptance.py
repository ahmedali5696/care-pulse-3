"""T071: November staff-variant role/provenance acceptance interactions."""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from carepulse.db import transaction
from sqlalchemy import text
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_booking import booking_request
from test_followup_decisions import (
    _confirmed,
    _decision,
    _extension,
    _frozen_claim,
    _signed_visit_request,
    _source,
)
from test_followups import (
    claim_record,
    completed_source,
    doctor_decision,
    followup_body,
)
from test_followups import followup_clinic as followup_clinic  # noqa: PLC0414
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_pricing import _fresh_receptionist_session, _owner_changes_manager
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w3_visits import effects


def _manager_variant(clinic):
    """The November Manager-designated ordinary Receptionist staff variant."""
    _owner_changes_manager(clinic, True, 0)
    return _fresh_receptionist_session(clinic, 1)


@pytest.mark.parametrize("reason", [None, "Manager-declared operational reason"])
def test_manager_variant_new_date_exception_records_actual_provenance(
    followup_clinic, reason
):
    clinic = followup_clinic
    source = completed_source(clinic)
    actor = _manager_variant(clinic)
    beyond = followup_body(source, offset=8)
    before = effects(clinic)
    denied, refused = booking_request(clinic, actor, body=beyond, key=str(uuid4()))
    assert denied == 409, refused
    assert effects(clinic) == before
    declaration = {"selected_service_date": beyond["service_date"]}
    if reason is not None:
        declaration["reason"] = reason
    status, response = booking_request(
        clinic,
        actor,
        body={**beyond, "new_booking_date_exception": declaration},
        key=str(uuid4()),
    )
    assert status == 201, response
    assert response["data"]["service_type"] == "FOLLOW_UP"
    claim = claim_record(clinic, response["data"]["id"])
    assert claim["state"] == "ACTIVE"
    assert claim["approved_deadline"] == source["day"] + timedelta(days=7)
    assert claim["policy_snapshot"]["new_booking_date_exception"] == declaration
    with clinic.migration.connect() as connection:
        event = connection.execute(
            text("""
                SELECT e.id, e.actor_staff_id, e.actor_role, e.reason,
                       e.prior_deadline, e.new_deadline, e.selected_date,
                       a.correlation_id, a.after_state
                FROM public.followup_authorization_events e
                JOIN public.followup_claims c ON (c.organization_id,c.id)
                    = (e.organization_id,e.claim_id)
                JOIN public.sensitive_audit a ON (a.organization_id,a.id)
                    = (e.organization_id,e.sensitive_audit_id)
                WHERE c.organization_id=:tenant AND c.appointment_id=:appointment
                  AND e.kind='NEW_DATE'
            """),
            {"tenant": clinic.tenant, "appointment": UUID(response["data"]["id"])},
        ).one()
    assert (event.actor_staff_id, event.actor_role, event.reason) == (
        UUID(actor.staff_id),
        "RECEPTIONIST",
        reason,
    )
    assert (event.prior_deadline, event.new_deadline, event.selected_date) == (
        source["day"] + timedelta(days=7),
        source["day"] + timedelta(days=8),
        source["day"] + timedelta(days=8),
    )
    assert claim["policy_snapshot"]["new_date_event_id"] == str(event.id)
    assert event.correlation_id == event.after_state["id"] == str(event.id)


def test_manager_variant_confirmed_extension_requires_reason_and_later_date(
    followup_clinic,
):
    clinic = followup_clinic
    actor = _manager_variant(clinic)
    source = _source(clinic)
    confirmed = _confirmed(clinic, source)
    endpoint = f"/v1/visits/{source['visit']}/extend-followup"
    with transaction(clinic.migration, clinic.tenant) as connection:
        frozen = _frozen_claim(connection, confirmed["claim"], clinic.tenant)
    before = effects(clinic)

    def attempt(command, *, drop_reason=False):
        body = command.model_dump(mode="json", exclude_unset=True)
        if drop_reason:
            body.pop("reason")
        return _signed_visit_request(
            clinic,
            actor,
            path=endpoint,
            method="POST",
            body=body,
            key=str(uuid4()),
        )

    # A confirmed extension always requires an explicit reason and a later date.
    unreasoned, refused = attempt(
        _extension(source, confirmed["id"], deadline=source["day"] + timedelta(days=9)),
        drop_reason=True,
    )
    assert unreasoned == 422, refused
    shortened, refused_shorten = attempt(
        _extension(source, confirmed["id"], deadline=source["day"] + timedelta(days=6))
    )
    assert shortened == 422, refused_shorten
    assert effects(clinic) == before

    status, written = attempt(
        _extension(source, confirmed["id"], deadline=source["day"] + timedelta(days=9))
    )
    assert status == 201, written
    assert (
        written["data"]["extended_deadline"]
        == (source["day"] + timedelta(days=9)).isoformat()
    )
    with transaction(clinic.migration, clinic.tenant) as connection:
        after = _frozen_claim(connection, confirmed["claim"], clinic.tenant)
        event = connection.execute(
            text("""
                SELECT e.id, e.actor_staff_id, e.actor_role, e.reason,
                       e.prior_deadline, e.new_deadline, a.correlation_id
                FROM public.followup_authorization_events e
                JOIN public.sensitive_audit a ON (a.organization_id,a.id)
                    = (e.organization_id,e.sensitive_audit_id)
                WHERE e.organization_id=:tenant AND e.claim_id=:claim
                  AND e.kind='EXTENSION'
            """),
            {"tenant": clinic.tenant, "claim": confirmed["claim"]},
        ).one()
    assert (event.actor_staff_id, event.actor_role, event.reason) == (
        UUID(actor.staff_id),
        "RECEPTIONIST",
        "Synthetic confirmed extension",
    )
    assert (event.prior_deadline, event.new_deadline) == (
        frozen.approved_deadline,
        source["day"] + timedelta(days=9),
    )
    assert written["data"]["event_id"] == event.correlation_id == str(event.id)
    # An extension appends authority; it never rewrites the frozen claim or price.
    assert after == frozen


@pytest.mark.parametrize("restriction", ["OPTED_OUT", "DEADLINE"])
def test_genuine_doctor_precedence_gates_manager_variant_source_and_new_date(
    followup_clinic,
    restriction,
):
    clinic = followup_clinic
    actor = _manager_variant(clinic)
    source = completed_source(clinic)
    decision = {"kind": restriction, "reason": "Doctor-specific follow-up limit"}
    if restriction == "DEADLINE":
        decision["deadline_date"] = (source["day"] + timedelta(days=3)).isoformat()
    doctor_decision(clinic, source["visit"], decision)

    # The Doctor restriction gates the variant's source revision...
    revision = _decision("DEFAULT", 1)
    before = effects(clinic)
    status, denied = _signed_visit_request(
        clinic,
        actor,
        path=f"/v1/visits/{source['visit']}",
        method="PATCH",
        body=revision.model_dump(mode="json", exclude_unset=True),
        key=str(uuid4()),
    )
    assert status == 403, denied
    assert effects(clinic) == before
    # ...and its NEW-date exception path, without any booking effect.
    intended = source["day"] + timedelta(days=8)
    beyond = followup_body(
        source,
        offset=8,
        source_revision=1,
        new_booking_date_exception={
            "selected_service_date": intended.isoformat(),
            "reason": "Manager attempted later date",
        },
    )
    status, refused = booking_request(clinic, actor, body=beyond, key=str(uuid4()))
    assert status == 409, refused
    assert effects(clinic) == before
    with clinic.migration.connect() as connection:
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM public.followup_source_decision_events"
                    " WHERE organization_id=:tenant AND source_visit_id=:visit"
                ),
                {"tenant": clinic.tenant, "visit": source["visit"]},
            )
            == 1
        )

    # Only a genuine Doctor revision releases the restricted variant paths.
    doctor_decision(clinic, source["visit"], {"kind": "DEFAULT"})
    released = _decision(
        "DEADLINE",
        2,
        deadline=source["day"] + timedelta(days=4),
        reason="Manager operational follow-up deadline",
    )
    command = released.model_dump(mode="json", exclude_unset=True)
    missing_reason = {
        **command,
        "followup_decision": {
            name: value
            for name, value in command["followup_decision"].items()
            if name != "reason"
        },
    }
    before = effects(clinic)
    status, denied = _signed_visit_request(
        clinic,
        actor,
        path=f"/v1/visits/{source['visit']}",
        method="PATCH",
        body=missing_reason,
        key=str(uuid4()),
    )
    assert status == 422, denied
    assert effects(clinic) == before
    status, accepted = _signed_visit_request(
        clinic,
        actor,
        path=f"/v1/visits/{source['visit']}",
        method="PATCH",
        body=command,
        key=str(uuid4()),
    )
    assert status == 200, accepted
    reset = _decision("DEFAULT", 3)
    status, accepted = _signed_visit_request(
        clinic,
        actor,
        path=f"/v1/visits/{source['visit']}",
        method="PATCH",
        body=reset.model_dump(mode="json", exclude_unset=True),
        key=str(uuid4()),
    )
    assert status == 200, accepted
    with clinic.migration.connect() as connection:
        events = connection.execute(
            text("""
                SELECT source_revision, actor_staff_id, actor_role, decision, reason
                FROM public.followup_source_decision_events
                WHERE organization_id=:tenant AND source_visit_id=:visit
                ORDER BY source_revision
            """),
            {"tenant": clinic.tenant, "visit": source["visit"]},
        ).all()
    assert [
        (row.source_revision, row.actor_staff_id, row.actor_role) for row in events
    ] == [
        (1, UUID(clinic.owner.staff_id), "DOCTOR_OWNER"),
        (2, UUID(clinic.owner.staff_id), "DOCTOR_OWNER"),
        (3, UUID(actor.staff_id), "RECEPTIONIST"),
        (4, UUID(actor.staff_id), "RECEPTIONIST"),
    ]
    assert events[2].decision == command["followup_decision"]
    assert events[2].reason == command["followup_decision"]["reason"]
    assert events[3].decision == {"kind": "DEFAULT"}
    assert events[3].reason is None
    status, accepted = booking_request(
        clinic,
        actor,
        body={**beyond, "expected_source_decision_revision": 4},
        key=str(uuid4()),
    )
    assert status == 201, accepted


@pytest.mark.parametrize("restriction", ["OPTED_OUT", "DEADLINE"])
def test_genuine_doctor_precedence_gates_manager_confirmed_extension(
    followup_clinic,
    restriction,
):
    clinic = followup_clinic
    actor = _manager_variant(clinic)
    source = _source(clinic)
    confirmed = _confirmed(clinic, source)
    decision = {"kind": restriction, "reason": "Doctor-specific follow-up limit"}
    if restriction == "DEADLINE":
        decision["deadline_date"] = (source["day"] + timedelta(days=3)).isoformat()
    doctor_decision(clinic, source["visit"], decision)
    endpoint = f"/v1/visits/{source['visit']}/extend-followup"
    before = effects(clinic)
    command = _extension(source, confirmed["id"], source_revision=1)
    status, denied = _signed_visit_request(
        clinic,
        actor,
        path=endpoint,
        method="POST",
        body=command.model_dump(mode="json", exclude_unset=True),
        key=str(uuid4()),
    )
    assert status == 409, denied
    assert effects(clinic) == before

    doctor_decision(clinic, source["visit"], {"kind": "DEFAULT"})
    command = _extension(source, confirmed["id"], source_revision=2)
    status, accepted = _signed_visit_request(
        clinic,
        actor,
        path=endpoint,
        method="POST",
        body=command.model_dump(mode="json", exclude_unset=True),
        key=str(uuid4()),
    )
    assert status == 201, accepted
    with transaction(clinic.migration, clinic.tenant) as connection:
        event = connection.execute(
            text("""
                SELECT id, actor_staff_id, actor_role, reason, new_deadline
                FROM public.followup_authorization_events
                WHERE organization_id=:tenant AND claim_id=:claim AND kind='EXTENSION'
            """),
            {"tenant": clinic.tenant, "claim": confirmed["claim"]},
        ).one()
    assert (
        event.actor_staff_id,
        event.actor_role,
        event.reason,
        event.new_deadline,
    ) == (
        UUID(actor.staff_id),
        "RECEPTIONIST",
        command.reason,
        command.extended_deadline,
    )
    assert accepted["data"]["event_id"] == str(event.id)
