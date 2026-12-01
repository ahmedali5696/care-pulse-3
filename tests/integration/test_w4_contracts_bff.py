"""T073: shared wire contract matrix for the remaining F-01 inventory rows."""

from uuid import uuid4

from sqlalchemy import text
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w4_backend_security import _assert_error, _request, _snapshot


def _remaining_routes():
    """The twelve F-01 inventory rows without a Wave 4 route-level proof."""
    target = str(uuid4())
    return (
        (
            "POST",
            f"/v1/attachments/{target}/upload/publish",
            "ATTACHMENT_UPLOAD_PUBLISH",
            "",
        ),
        (
            "GET",
            f"/v1/attachments/{target}/upload/status",
            "ATTACHMENT_UPLOAD_STATUS",
            "generation=1",
        ),
        (
            "POST",
            f"/v1/attachments/{target}/finalize/prepare",
            "ATTACHMENT_FINALIZE_PREPARE",
            "",
        ),
        (
            "POST",
            f"/v1/attachments/{target}/finalize/publish",
            "ATTACHMENT_FINALIZE_PUBLISH",
            "",
        ),
        (
            "GET",
            f"/v1/attachments/{target}/finalize/status",
            "ATTACHMENT_FINALIZE_STATUS",
            "generation=1",
        ),
        (
            "POST",
            f"/v1/attachments/{target}/download-grants",
            "ATTACHMENT_GRANT_ISSUE",
            "",
        ),
        (
            "POST",
            f"/v1/attachments/{target}/download/preflight",
            "ATTACHMENT_DOWNLOAD_PREFLIGHT",
            "",
        ),
        (
            "GET",
            f"/v1/attachments/{target}/download/status",
            "ATTACHMENT_DOWNLOAD_STATUS",
            "attempt_id=" + str(uuid4()),
        ),
        (
            "GET",
            f"/v1/patients/{target}/exports/status",
            "EXPORT_STATUS",
            "request_digest=" + "0" * 64,
        ),
        (
            "POST",
            f"/v1/exports/{target}/download/preflight",
            "EXPORT_DOWNLOAD_PREFLIGHT",
            "",
        ),
        (
            "GET",
            f"/v1/exports/{target}/download/status",
            "EXPORT_DOWNLOAD_STATUS",
            "artifact=record&attempt_id=" + str(uuid4()),
        ),
        (
            "POST",
            f"/v1/attachments/{target}/download/redeem",
            "ATTACHMENT_DOWNLOAD_REDEEM",
            "",
        ),
    )


def _invoke(clinic, method, path, purpose, query, *, tampered=False, stale=False):
    return _request(
        clinic,
        clinic.owner,
        method=method,
        path=path,
        purpose=purpose,
        query=query,
        body=None if method == "GET" else {},
        key="" if method == "GET" else uuid4().hex,
        forged_signature=tampered,
        stale_timestamp=stale,
    )


def test_remaining_inventory_routes_reject_wrong_signed_purpose(booking_clinic):
    clinic = booking_clinic
    before = _snapshot(clinic)
    for method, path, purpose, query in _remaining_routes():
        wrong = (
            "ATTACHMENT_UPLOAD" if purpose != "ATTACHMENT_UPLOAD" else "EXPORT_RESERVE"
        )
        _assert_error(
            _invoke(clinic, method, path, wrong, query),
            403,
            "FORBIDDEN",
            "Operation unavailable",
        )
    assert _snapshot(clinic) == before


def test_remaining_inventory_routes_deny_forged_and_stale_envelopes(booking_clinic):
    clinic = booking_clinic
    before = _snapshot(clinic)
    for method, path, purpose, query in _remaining_routes():
        _assert_error(
            _invoke(clinic, method, path, purpose, query, tampered=True),
            401,
            "UNAUTHENTICATED",
            "Authentication required",
        )
        _assert_error(
            _invoke(clinic, method, path, purpose, query, stale=True),
            401,
            "UNAUTHENTICATED",
            "Authentication required",
        )
    assert _snapshot(clinic) == before


def test_remaining_inventory_routes_denied_for_suspended_tenant(booking_clinic):
    clinic = booking_clinic
    before = _snapshot(clinic)
    with clinic.migration.begin() as connection:
        connection.execute(
            text("UPDATE public.organizations SET state='SUSPENDED' WHERE id=:tenant"),
            {"tenant": clinic.tenant},
        )
    try:
        for method, path, purpose, query in _remaining_routes():
            _assert_error(
                _invoke(clinic, method, path, purpose, query),
                403,
                "FORBIDDEN",
                "Operation unavailable",
            )
        assert _snapshot(clinic) == before
    finally:
        with clinic.migration.begin() as connection:
            connection.execute(
                text("UPDATE public.organizations SET state='ACTIVE' WHERE id=:tenant"),
                {"tenant": clinic.tenant},
            )
    assert (
        _request(
            clinic,
            clinic.owner,
            method="GET",
            path="/v1/metrics/dictionary",
            purpose="METRIC_DICTIONARY_READ",
        )[0]
        == 200
    )


def test_status_and_preflight_routes_require_exact_signed_selectors(booking_clinic):
    clinic = booking_clinic
    before = _snapshot(clinic)
    for method, path, purpose, _query in _remaining_routes():
        if not path.endswith(("status", "preflight")):
            continue
        _assert_error(
            _invoke(clinic, method, path, purpose, ""),
            422,
            "INVALID_INPUT",
            "Invalid request",
        )
    assert _snapshot(clinic) == before
