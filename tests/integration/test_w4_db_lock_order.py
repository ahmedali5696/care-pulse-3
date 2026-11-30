"""T054: ordered DB-owned metadata and outbox fences under real withdrawal."""

from dataclasses import replace
from uuid import UUID, uuid4

import pytest
from carepulse.appointments.book import book_appointment
from carepulse.appointments.booking_contracts import BookAppointment
from carepulse.config import file_policy_digest
from carepulse.identity.authorization import protected_transaction
from carepulse.identity.contracts import ContractError
from carepulse.identity.runtime_identity import bound_transaction
from carepulse.identity.staff import change_receptionist, change_receptionist_manager
from carepulse.identity.staff_contracts import SetReceptionistGrant, StaffCommand
from carepulse.provisioning.operators import authenticate_operator
from carepulse.provisioning.service import change_clinic_state
from runtime_identity_fixture import registered_test_request, signed_test_transaction
from sqlalchemy import text
from test_booking import booking_body, new_patient
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_pricing import _fresh_receptionist_session, _owner_changes_manager
from test_provisioning import operator_identity as operator_identity  # noqa: PLC0414
from test_request_boundary import _signed
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w3_visits import effects
from test_w4_file_persistence import _attachment, _snapshot
from test_w4_file_persistence import file_clinic as file_clinic  # noqa: PLC0414
from test_w4_file_races import _ordered


def _session_exists(connection, session):
    return connection.scalar(
        text('SELECT EXISTS(SELECT 1 FROM public."session" WHERE id=:id)'),
        {"id": session},
    )


def _withdraw_staff(clinic, actor, withdrawal):
    target = UUID(actor.staff_id)
    revision = int(actor.security_revision)
    if withdrawal == "disable":
        path = f"/v1/staff/receptionists/{target}/disable"
        command = StaffCommand(
            reason="Synthetic D12 disable",
            expected_revision=revision,
            expected_security_revision=revision,
        )
    else:
        path = f"/v1/staff/receptionists/{target}/permissions"
        command = SetReceptionistGrant(
            reason="Synthetic D12 grant withdrawal",
            expected_revision=revision,
            expected_security_revision=revision,
            operational_manager=False,
        )
    identity, body, _ = _signed(
        clinic, path=path, purpose="STAFF_MANAGEMENT", command=command.model_dump()
    )
    if withdrawal == "manager":
        identity = replace(identity, method="PATCH")
    with registered_test_request(clinic, identity, body):
        with protected_transaction(
            clinic.runtime, identity, clinic.config.policy.session_idle_minutes
        ) as (connection, owner):
            if withdrawal == "disable":
                _, _, native_user = change_receptionist(
                    connection, owner, target, command, "disable"
                )
            else:
                _, _, native_user = change_receptionist_manager(
                    connection, owner, target, command
                )
        assert native_user
        with bound_transaction(
            clinic.runtime, identity, stage="SESSION_CLEANUP"
        ) as connection:
            assert (
                connection.scalar(
                    text("SELECT public.delete_staff_sessions(:tenant,:user)"),
                    {"tenant": clinic.tenant, "user": native_user},
                )
                >= 1
            )


def _withdrawal(clinic, withdrawal, request):
    actor = clinic.receptionist
    if withdrawal == "manager":
        _owner_changes_manager(clinic, True, 0)
        actor = _fresh_receptionist_session(clinic, 1)
    if withdrawal == "suspension":
        _, engine, operator_id, secret = request.getfixturevalue("operator_identity")
        verified = authenticate_operator(
            engine, operator_id, secret, clinic.config.policy
        )
        with clinic.migration.connect() as connection:
            revision = connection.scalar(
                text(
                    "SELECT lifecycle_revision FROM public.organizations WHERE id=:id"
                ),
                {"id": clinic.tenant},
            )
        execute = lambda: change_clinic_state(
            engine,
            verified,
            clinic.tenant,
            revision,
            "SUSPENDED",
            "Synthetic D12 suspension",
        )
        sql = "SELECT public.operator_change_clinic_state("
        return actor, execute, engine, sql, sql, 403
    sql = (
        "UPDATE public.staff_accounts"
        if withdrawal == "disable"
        else "SELECT public.set_receptionist_operational_manager("
    )
    return (
        actor,
        lambda: _withdraw_staff(clinic, actor, withdrawal),
        clinic.runtime,
        sql,
        "SELECT public.f01_activate()",
        403 if withdrawal == "disable" else 401,
    )


def _assert_native_withdrawal(clinic, actor, withdrawal):
    with clinic.migration.connect() as connection:
        if withdrawal == "suspension":
            assert (
                connection.scalar(
                    text("SELECT state FROM public.organizations WHERE id=:id"),
                    {"id": clinic.tenant},
                )
                == "SUSPENDED"
            )
        else:
            assert not _session_exists(connection, actor.session_id)
            assert _session_exists(connection, clinic.owner.session_id)
            assert connection.execute(
                text(
                    "SELECT enabled,operational_manager,security_revision FROM public.staff_accounts WHERE id=:id"
                ),
                {"id": UUID(actor.staff_id)},
            ).one() == (
                withdrawal == "manager",
                False,
                int(actor.security_revision) + 1,
            )


def _race(clinic, execute, authority, operation_first, sql, snapshot, before):
    actor, withdraw, engine, withdrawal_sql, waiter_sql, denial = authority

    def checkpoint(observer):
        assert _session_exists(observer, actor.session_id)
        assert snapshot() == before

    if operation_first:
        accepted, revoked = _ordered(
            clinic,
            execute,
            withdraw,
            sql,
            checkpoint,
            waiter_engine=engine,
            waiter_sql=waiter_sql,
        )
        revoked.result()
        return accepted
    _, rejected = _ordered(
        clinic, withdraw, execute, withdrawal_sql, checkpoint, holder_engine=engine
    )
    with pytest.raises(ContractError) as denied:
        rejected.result()
    assert denied.value.status_code == denial
    return None


def _assert_audit_delta(before, after, withdrawal, *, booked=False):
    assert all(row in after for row in before)
    action = {
        "disable": "RECEPTIONIST_DISABLE",
        "manager": "RECEPTIONIST_PERMISSIONS",
        "suspension": "CLINIC_SUSPENDED",
    }[withdrawal]
    assert sorted(row["action"] for row in after if row not in before) == sorted(
        [action] + (["appointments.book"] if booked else [])
    )


@pytest.mark.parametrize("operation_first", [True, False])
@pytest.mark.parametrize("withdrawal", ["disable", "manager", "suspension"])
def test_booking_outbox_and_native_authority_withdrawal_serialize(
    booking_clinic, operation_first, withdrawal, request
):
    clinic = booking_clinic
    authority = _withdrawal(clinic, withdrawal, request)
    actor = authority[0]
    body, key = booking_body(new_patient(clinic)), str(uuid4())
    before = effects(clinic)

    def book(acting=actor):
        with signed_test_transaction(
            clinic,
            acting,
            method="POST",
            path="/v1/appointments",
            purpose="APPOINTMENT_BOOKING",
            body=body,
            key=key,
        ) as (connection, authorized):
            return book_appointment(
                connection, authorized, BookAppointment.model_validate(body), key
            )

    accepted = _race(
        clinic,
        book,
        authority,
        operation_first,
        "INSERT INTO public.idempotency_receipts",
        lambda: effects(clinic),
        before,
    )
    _assert_native_withdrawal(clinic, actor, withdrawal)
    after = effects(clinic)
    _assert_audit_delta(
        before["sensitive_audit"],
        after["sensitive_audit"],
        withdrawal,
        booked=operation_first,
    )
    for table in (
        "appointments",
        "appointment_history",
        "appointment_number_assignments",
        "appointment_price_snapshots",
        "idempotency_receipts",
        "outbox_events",
    ):
        assert len(after[table]) == len(before[table]) + operation_first
        assert all(row in after[table] for row in before[table])
    if operation_first:
        (event,) = [
            row for row in after["outbox_events"] if row not in before["outbox_events"]
        ]
        assert (event["event_type"], event["aggregate_id"], event["payload"]) == (
            "APPOINTMENT_BOOKED",
            accepted["id"],
            {"appointment_id": accepted["id"]},
        )
        (audit,) = [
            row
            for row in after["sensitive_audit"]
            if row not in before["sensitive_audit"]
            and row["action"] == "appointments.book"
        ]
        assert audit["actor_staff_id"] == actor.staff_id
    else:
        assert [
            row
            for row in after["sensitive_audit"]
            if row["action"] == "appointments.book"
        ] == [
            row
            for row in before["sensitive_audit"]
            if row["action"] == "appointments.book"
        ]
    for table in before.keys() - {
        "appointments",
        "appointment_history",
        "appointment_number_assignments",
        "appointment_price_snapshots",
        "appointment_day_counters",
        "idempotency_receipts",
        "outbox_events",
        "sensitive_audit",
    }:
        assert after[table] == before[table]
    if not operation_first:
        assert after["appointment_day_counters"] == before["appointment_day_counters"]
    with pytest.raises(ContractError) as denied:
        book()
    assert denied.value.status_code == authority[-1]
    assert effects(clinic) == after
    if withdrawal == "manager":
        fresh = _fresh_receptionist_session(clinic, 2)
        recovered = book(fresh)
        if operation_first:
            assert recovered == accepted
            assert effects(clinic) == after


@pytest.mark.parametrize("operation_first", [True, False])
@pytest.mark.parametrize("withdrawal", ["disable", "manager", "suspension"])
def test_d10_metadata_projection_and_authority_withdrawal_serialize(
    file_clinic, operation_first, withdrawal, request
):
    fixture = file_clinic
    clinic = fixture.clinic
    authority = _withdrawal(clinic, withdrawal, request)
    actor = authority[0]
    attachment = _attachment(
        fixture, uploader_id=UUID(actor.staff_id), uploader_role=actor.role
    )
    before = _snapshot(fixture)

    def metadata(acting=actor):
        with signed_test_transaction(
            clinic,
            acting,
            method="GET",
            path=f"/v1/attachments/{attachment}",
            purpose="ATTACHMENT_READ",
            query=f"policy_digest={file_policy_digest(clinic.config.policy)}",
        ) as (connection, _):
            connection.execute(text("SELECT public.f01_b21_lock_patient()"))
            projection = (
                connection.execute(
                    text("SELECT * FROM public.f01_d10_attachment_metadata()")
                )
                .mappings()
                .one()
            )
            assert projection["id"] == attachment
            assert projection["patient_id"] == fixture.patients[clinic.tenant][0]
            connection.execute(text("SELECT public.f01_b21_assert_live()"))
            return dict(projection)

    accepted = _race(
        clinic,
        metadata,
        authority,
        operation_first,
        "SELECT * FROM public.f01_d10_attachment_metadata()",
        lambda: _snapshot(fixture),
        before,
    )
    if operation_first:
        assert accepted["id"] == attachment
    _assert_native_withdrawal(clinic, actor, withdrawal)
    after = _snapshot(fixture)
    _assert_audit_delta(
        before[str(clinic.tenant)]["sensitive_audit"],
        after[str(clinic.tenant)]["sensitive_audit"],
        withdrawal,
    )
    assert after[str(clinic.other)] == before[str(clinic.other)]
    for table in before.keys() - {str(clinic.tenant), str(clinic.other)}:
        assert after[table] == before[table]
    for table in before[str(clinic.tenant)].keys() - {"sensitive_audit"}:
        assert after[str(clinic.tenant)][table] == before[str(clinic.tenant)][table]
    with pytest.raises(ContractError) as denied:
        metadata()
    assert denied.value.status_code == authority[-1]
    assert _snapshot(fixture) == after
    if withdrawal == "manager":
        fresh = _fresh_receptionist_session(clinic, 2)
        assert metadata(fresh)["id"] == attachment
        assert _snapshot(fixture) == after
