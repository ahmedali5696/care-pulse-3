"""Direct carepulse_api authorization for the U-05 Doctor-only discovery read."""

from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

import pytest
from carepulse.identity.contracts import ContractError
from carepulse.identity.runtime_identity import bound_transaction
from carepulse.identity.signing import canonical_query
from runtime_identity_fixture import registered_test_request, signed_test_transaction
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w3_admission import waiting_case

PATH = "/v1/queue/admission-confirmations/revocable"
PURPOSE = "QUEUE_CONFIRMATION_DISCOVERY"


def discovery_query(
    appointment_id: str, day: str, lane: str, limit=None, offset=None
) -> str:
    pairs = [("appointment_id", appointment_id), ("date", day), ("lane", lane)]
    if limit is not None:
        pairs.append(("limit", str(limit)))
    if offset is not None:
        pairs.append(("offset", str(offset)))
    return canonical_query("&".join(f"{name}={value}" for name, value in pairs))


def test_database_discovery_requires_exact_signed_authorization(booking_clinic):
    clinic = booking_clinic
    waiting = waiting_case(clinic)
    appointment = waiting["appointment_id"]
    day, lane = waiting["service_date"], waiting["lane"]
    query = discovery_query(appointment, day, lane)

    # Effective privilege: the API login alone may execute the discovery read.
    with clinic.migration.connect() as connection:
        assert connection.scalar(
            text(
                """
                SELECT has_function_privilege('carepulse_api','public.f01_b14_revocable()','EXECUTE')
                    AND NOT has_function_privilege('public','public.f01_b14_revocable()','EXECUTE')
                    AND NOT EXISTS (
                        SELECT 1 FROM unnest(ARRAY['carepulse_runtime','carepulse_web','carepulse_worker',
                            'carepulse_sender','carepulse_gate','carepulse_operator']) AS role_name
                        WHERE has_function_privilege(role_name,'public.f01_b14_revocable()','EXECUTE'))
                """
            )
        )

    # A valid signed PRIMARY Doctor context returns the exact bounded projection.
    with signed_test_transaction(
        clinic,
        clinic.owner,
        method="GET",
        path=PATH,
        purpose=PURPOSE,
        query=query,
    ) as (connection, _):
        assert connection.scalar(text("SELECT session_user")) == "carepulse_api"
        envelope = connection.scalar(text("SELECT public.f01_b14_revocable()"))
    projection = envelope["projection"]
    assert envelope["revision"] >= 0
    assert projection["appointment_id"] == appointment
    assert (projection["date"], projection["lane"]) == (day, lane)
    assert type(projection["control_revision"]) is int
    assert (projection["limit"], projection["offset"], projection["total"]) == (
        50,
        0,
        0,
    )
    assert projection["items"] == []

    # The F-01 activation boundary denies an out-of-contract pagination bound.
    with (
        pytest.raises(ContractError) as denied,
        signed_test_transaction(
            clinic,
            clinic.owner,
            method="GET",
            path=PATH,
            purpose=PURPOSE,
            query=discovery_query(appointment, day, lane, limit=101),
        ),
    ):
        pass
    assert denied.value.status_code == 403
    assert isinstance(denied.value.__cause__, DBAPIError)
    assert denied.value.__cause__.orig.sqlstate == "42501"

    # No registered proof: the API login gets no projection.
    with clinic.runtime.connect() as connection:
        assert connection.scalar(text("SELECT session_user")) == "carepulse_api"
        with pytest.raises(DBAPIError) as denied, connection.begin_nested():
            connection.scalar(text("SELECT public.f01_b14_revocable()"))
        assert denied.value.orig.sqlstate == "42501"

    # A different signed purpose cannot reach the discovery read.
    usable = canonical_query(f"appointment_id={appointment}&date={day}&lane={lane}")
    with signed_test_transaction(
        clinic,
        clinic.owner,
        method="GET",
        path="/v1/queue/admission-confirmations/usable",
        purpose="QUEUE_CONFIRMATION_USABLE",
        query=usable,
    ) as (connection, _):
        with pytest.raises(DBAPIError) as denied, connection.begin_nested():
            connection.scalar(text("SELECT public.f01_b14_revocable()"))
        assert denied.value.orig.sqlstate == "42501"

    # Both Receptionist variants are denied even with a correctly signed query.
    with signed_test_transaction(
        clinic,
        clinic.receptionist,
        method="GET",
        path=PATH,
        purpose=PURPOSE,
        query=query,
    ) as (connection, _):
        with pytest.raises(DBAPIError) as denied, connection.begin_nested():
            connection.scalar(text("SELECT public.f01_b14_revocable()"))
        assert denied.value.orig.sqlstate == "42501"

    # A signed target from another lane is not an existence oracle.
    other = waiting_case(clinic, lane="EMERGENCY")
    mismatched = discovery_query(appointment, other["service_date"], other["lane"])
    with signed_test_transaction(
        clinic,
        clinic.owner,
        method="GET",
        path=PATH,
        purpose=PURPOSE,
        query=mismatched,
    ) as (connection, _):
        with pytest.raises(DBAPIError) as denied, connection.begin_nested():
            connection.scalar(text("SELECT public.f01_b14_revocable()"))
        assert denied.value.orig.sqlstate == "P0002"


def test_database_discovery_denies_non_primary_without_fabricated_context(
    booking_clinic,
):
    clinic = booking_clinic
    waiting = waiting_case(clinic)
    query = discovery_query(
        waiting["appointment_id"], waiting["service_date"], waiting["lane"]
    )
    identity = replace(
        clinic.owner,
        method="GET",
        path=PATH,
        purpose=PURPOSE,
        query=query,
        body_sha256=sha256(b"").hexdigest(),
        timestamp=str(int(datetime.now(UTC).timestamp() * 1000)),
        nonce=f"synthetic_{uuid4().hex}",
        idempotency_key="",
    )
    denied = False
    with registered_test_request(clinic, identity, b""):
        try:
            with bound_transaction(
                clinic.runtime, identity, stage="RECEIPT_RECOVERY"
            ) as connection:
                with (
                    pytest.raises(DBAPIError) as read_denied,
                    connection.begin_nested(),
                ):
                    connection.scalar(text("SELECT public.f01_b14_revocable()"))
                assert read_denied.value.orig.sqlstate == "42501"
                denied = True
        except ContractError as error:
            assert error.status_code == 403
            denied = True
    assert denied
