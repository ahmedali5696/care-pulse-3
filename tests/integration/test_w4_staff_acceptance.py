"""T071: November staff-variant role/provenance acceptance interactions."""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from carepulse.db import transaction
from sqlalchemy import text
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_booking import booking_effects, booking_request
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
    before = booking_effects(clinic)
    denied, refused = booking_request(clinic, actor, body=beyond, key=str(uuid4()))
    assert denied == 409, refused
    assert booking_effects(clinic) == before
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
                SELECT e.actor_staff_id, e.actor_role, e.reason
                FROM public.followup_authorization_events e
                JOIN public.followup_claims c ON (c.organization_id,c.id)
                    = (e.organization_id,e.claim_id)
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
    before = booking_effects(clinic)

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
    assert booking_effects(clinic) == before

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
                SELECT e.actor_staff_id, e.actor_role, e.reason
                FROM public.followup_authorization_events e
                WHERE e.organization_id=:tenant AND e.claim_id=:claim
                  AND e.kind='EXTENSION'
            """),
            {"tenant": clinic.tenant, "claim": confirmed["claim"]},
        ).one()
    assert (event.actor_staff_id, event.actor_role) == (
        UUID(actor.staff_id),
        "RECEPTIONIST",
    )
    # The frozen entitlement and price survive the authorized extension.
    assert after.state == frozen.state
    assert after.approved_deadline == source["day"] + timedelta(days=9)
    assert (
        after.entitlement_provenance,
        after.base_egp,
        after.net_egp,
        after.service_date,
    ) == (
        frozen.entitlement_provenance,
        frozen.base_egp,
        frozen.net_egp,
        frozen.service_date,
    )


def test_genuine_doctor_precedence_gates_manager_variant_source_and_new_date(
    followup_clinic,
):
    clinic = followup_clinic
    actor = _manager_variant(clinic)
    source = completed_source(clinic)
    doctor_decision(
        clinic,
        source["visit"],
        {
            "kind": "DEADLINE",
            "deadline_date": (source["day"] + timedelta(days=3)).isoformat(),
            "reason": "Doctor-specific follow-up limit",
        },
    )

    # The Doctor restriction gates the variant's source revision...
    revision = _decision("DEFAULT", 1)
    before = booking_effects(clinic)
    status, denied = _signed_visit_request(
        clinic,
        actor,
        path=f"/v1/visits/{source['visit']}",
        method="PATCH",
        body=revision.model_dump(mode="json", exclude_unset=True),
        key=str(uuid4()),
    )
    assert status == 403, denied
    # ...and its NEW-date exception path, without any booking effect.
    intended = source["day"] + timedelta(days=5)
    beyond = followup_body(
        source,
        offset=5,
        source_revision=1,
        new_booking_date_exception={
            "selected_service_date": intended.isoformat(),
            "reason": "Manager attempted later date",
        },
    )
    status, refused = booking_request(clinic, actor, body=beyond, key=str(uuid4()))
    assert status == 409, refused
    assert booking_effects(clinic) == before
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
    released = _decision("DEFAULT", 2)
    status, accepted = _signed_visit_request(
        clinic,
        actor,
        path=f"/v1/visits/{source['visit']}",
        method="PATCH",
        body=released.model_dump(mode="json", exclude_unset=True),
        key=str(uuid4()),
    )
    assert status == 200, accepted
    with clinic.migration.connect() as connection:
        events = connection.execute(
            text("""
                SELECT source_revision, actor_staff_id, actor_role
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
    ]
