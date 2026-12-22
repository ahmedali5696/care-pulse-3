"""Unit tests for the U-05 Doctor-only confirmation discovery boundary."""

from uuid import uuid4

import pytest
from carepulse.identity.authorization import AuthorizedStaff
from carepulse.identity.contracts import ContractError
from carepulse.identity.runtime_identity import RegisteredRequest, current_request
from carepulse.identity.signing import CanonicalEnvelope, canonical_query
from carepulse.queue.admission_contracts import RevocableConfirmationQuery
from carepulse.queue.admission_control import (
    _discovery_projection,
    _matches_discovery_query,
    get_revocable_confirmation,
)
from pydantic import ValidationError

DATE = "2026-12-21"


def _query(**changes: object) -> RevocableConfirmationQuery:
    values = {"appointment_id": str(uuid4()), "date": DATE, "lane": "MAIN"}
    values.update(changes)
    return RevocableConfirmationQuery.model_validate(values)


def _identity(query: RevocableConfirmationQuery) -> CanonicalEnvelope:
    pairs = [
        ("appointment_id", str(query.appointment_id)),
        ("date", query.date.isoformat()),
        ("lane", query.lane),
        ("limit", str(query.limit)),
        ("offset", str(query.offset)),
    ]
    raw = "&".join(f"{name}={value}" for name, value in pairs)
    return CanonicalEnvelope(
        protocol_version="carepulse-request-v1",
        key_id="key",
        service="web",
        method="GET",
        path="/v1/queue/admission-confirmations/revocable",
        query=canonical_query(raw),
        body_sha256="0" * 64,
        organization_id=str(uuid4()),
        staff_id=str(uuid4()),
        session_id="session",
        role="DOCTOR_OWNER",
        security_revision="1",
        timestamp="1",
        nonce="n" * 22,
        purpose="QUEUE_CONFIRMATION_DISCOVERY",
        idempotency_key="",
    )


def _projection(**changes: object) -> dict:
    projection = {
        "appointment_id": str(uuid4()),
        "date": DATE,
        "lane": "MAIN",
        "control_revision": 3,
        "limit": 50,
        "offset": 0,
        "total": 1,
        "items": [
            {
                "id": str(uuid4()),
                "issued_at": "2026-12-21T10:00:00+00:00",
                "expires_at": "2026-12-21T10:30:00+00:00",
            }
        ],
    }
    projection.update(changes)
    return {"projection": projection, "revision": 4}


def test_query_defaults_bounds_and_canonical_decimals() -> None:
    assert (_query().limit, _query().offset) == (50, 0)
    assert (_query(limit="1").limit, _query(limit="100").limit) == (1, 100)
    assert _query(limit="100", offset="2147483647").limit == 100
    for change in (
        {"limit": "101"},
        {"limit": "050"},
        {"limit": "0"},
        {"offset": "2147483648"},
        {"offset": "-1"},
        {"offset": "1.0"},
        {"date": "2026-1-1"},
        {"lane": "main"},
        {"extra": "1"},
    ):
        with pytest.raises(ValidationError):
            _query(**change)


def test_signed_query_multiset_binds_every_field() -> None:
    query = _query()
    assert _matches_discovery_query(_identity(query), query)
    for change in (
        {"appointment_id": str(uuid4())},
        {"date": "2026-12-22"},
        {"lane": "EMERGENCY"},
        {"limit": 1},
        {"offset": 1},
    ):
        assert not _matches_discovery_query(_identity(query), _query(**change))


def test_projection_is_strict() -> None:
    envelope = _projection()
    assert _discovery_projection(envelope) == (envelope["projection"], 4)
    for change in (
        {"date": "2026-1-1"},
        {"lane": "main"},
        {"control_revision": -1},
        {"limit": 0},
        {"offset": 2147483648},
        {"total": -1},
        {"items": {}},
        {
            "items": [
                {
                    "id": str(uuid4()),
                    "issued_at": "2026-12-21T10:00:00",
                    "expires_at": "2026-12-21T10:30:00+00:00",
                }
            ]
        },
        {
            "items": [
                {
                    "id": "not-a-uuid",
                    "issued_at": "2026-12-21T10:00:00+00:00",
                    "expires_at": "2026-12-21T10:30:00+00:00",
                }
            ]
        },
    ):
        with pytest.raises(ContractError):
            _discovery_projection(_projection(**change))
    with pytest.raises(ContractError):
        _discovery_projection(
            {"projection": _projection()["projection"], "revision": True}
        )


def _actor(role: str, manager: bool = False) -> AuthorizedStaff:
    return AuthorizedStaff(uuid4(), uuid4(), role, False, 0, 0, 0, manager)


def test_live_roles_split_into_403_denial_and_404_target_mismatch() -> None:
    query = _query()
    token = current_request.set(RegisteredRequest(None, 1, _identity(query)))
    try:
        for manager in (False, True):
            with pytest.raises(ContractError) as denied:
                get_revocable_confirmation(None, _actor("RECEPTIONIST", manager), query)
            assert denied.value.status_code == 403
        with pytest.raises(ContractError) as denied:
            get_revocable_confirmation(None, _actor("DOCTOR_OWNER"), _query(offset=1))
        assert denied.value.status_code == 404
    finally:
        current_request.reset(token)
