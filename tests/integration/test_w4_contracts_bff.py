"""T073: shared wire contract matrix for the remaining F-01 inventory rows."""

import json
from uuid import uuid4

from sqlalchemy import text
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_patients import invited_patients as invited_patients  # noqa: PLC0414
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w4_backend_security import _assert_error, _request, _snapshot
from test_w4_backend_security import b27_security_clinic as b27_security_clinic  # noqa: PLC0414
from test_w4_exports_bff import _create as _create_export
from test_w4_exports_bff import _creation_effects, _export_rows
from test_w4_exports_bff import _grant as _export_grant
from test_w4_files_bff import (
    _denied,
    _digest,
    _download,
    _finalize,
    _grant,
    _init,
    _patient,
    _private,
    _projection,
    _rows,
    _upload,
)


def _remaining_routes():
    """The twelve F-01 inventory rows without a Wave 4 route-level proof."""
    target = str(uuid4())
    attempt = str(uuid4())
    digest = "0" * 64
    bearer = "A" * 43
    generation = {"generation": 1, "expected_revision": 1}
    chunk = {
        **generation,
        "attempt_id": attempt,
        "offset": 0,
        "chunk_length": 1,
        "chunk_digest": digest,
        "total_length": 1,
        "whole_digest": digest,
    }
    logical_key = uuid4().hex
    return (
        (
            "POST",
            f"/v1/attachments/{target}/upload/publish",
            "ATTACHMENT_UPLOAD_PUBLISH",
            "",
            chunk,
            "upload:1:0",
        ),
        (
            "GET",
            f"/v1/attachments/{target}/upload/status",
            "ATTACHMENT_UPLOAD_STATUS",
            "generation=1",
            None,
            "",
        ),
        (
            "POST",
            f"/v1/attachments/{target}/finalize/prepare",
            "ATTACHMENT_FINALIZE_PREPARE",
            "",
            generation,
            logical_key,
        ),
        (
            "POST",
            f"/v1/attachments/{target}/finalize/publish",
            "ATTACHMENT_FINALIZE_PUBLISH",
            "",
            {
                **generation,
                "attempt_id": attempt,
                "source_digest": digest,
                "candidate_digest": digest,
            },
            logical_key,
        ),
        (
            "GET",
            f"/v1/attachments/{target}/finalize/status",
            "ATTACHMENT_FINALIZE_STATUS",
            f"generation=1&request_digest={digest}",
            None,
            logical_key,
        ),
        (
            "POST",
            f"/v1/attachments/{target}/download-grants",
            "ATTACHMENT_GRANT_ISSUE",
            "",
            {},
            "",
        ),
        (
            "POST",
            f"/v1/attachments/{target}/download/preflight",
            "ATTACHMENT_DOWNLOAD_PREFLIGHT",
            "",
            {"bearer": bearer},
            "",
        ),
        (
            "GET",
            f"/v1/attachments/{target}/download/status",
            "ATTACHMENT_DOWNLOAD_STATUS",
            f"attempt_id={attempt}",
            None,
            "",
        ),
        (
            "GET",
            f"/v1/patients/{target}/exports/status",
            "EXPORT_STATUS",
            f"request_digest={digest}",
            None,
            logical_key,
        ),
        (
            "POST",
            f"/v1/exports/{target}/download/preflight",
            "EXPORT_DOWNLOAD_PREFLIGHT",
            "",
            {"artifact": "record", "bearer": bearer},
            "",
        ),
        (
            "GET",
            f"/v1/exports/{target}/download/status",
            "EXPORT_DOWNLOAD_STATUS",
            f"artifact=record&attempt_id={attempt}",
            None,
            "",
        ),
        (
            "POST",
            f"/v1/attachments/{target}/download/redeem",
            "ATTACHMENT_DOWNLOAD_REDEEM",
            "",
            {"bearer": bearer, "attempt_id": attempt},
            "",
        ),
    )


def _invoke(
    clinic, method, path, purpose, query, body, key, *, tampered=False, stale=False
):
    return _request(
        clinic,
        clinic.owner,
        method=method,
        path=path,
        purpose=purpose,
        query=query,
        body=body,
        key=key,
        forged_signature=tampered,
        stale_timestamp=stale,
    )


def test_remaining_inventory_routes_reject_wrong_signed_purpose(b27_security_clinic):
    clinic = b27_security_clinic
    before = _snapshot(clinic)
    for method, path, purpose, query, body, key in _remaining_routes():
        wrong = (
            "ATTACHMENT_UPLOAD" if purpose != "ATTACHMENT_UPLOAD" else "EXPORT_RESERVE"
        )
        _assert_error(
            _invoke(clinic, method, path, wrong, query, body, key),
            403,
            "FORBIDDEN",
            "Operation unavailable",
        )
    assert _snapshot(clinic) == before


def test_remaining_inventory_routes_deny_forged_and_stale_envelopes(
    b27_security_clinic,
):
    clinic = b27_security_clinic
    before = _snapshot(clinic)
    for method, path, purpose, query, body, key in _remaining_routes():
        _assert_error(
            _invoke(clinic, method, path, purpose, query, body, key, tampered=True),
            401,
            "UNAUTHENTICATED",
            "Authentication required",
        )
        _assert_error(
            _invoke(clinic, method, path, purpose, query, body, key, stale=True),
            401,
            "UNAUTHENTICATED",
            "Authentication required",
        )
    assert _snapshot(clinic) == before


def test_remaining_inventory_routes_denied_for_suspended_tenant(b27_security_clinic):
    clinic = b27_security_clinic
    before = _snapshot(clinic)
    with clinic.migration.begin() as connection:
        connection.execute(
            text("UPDATE public.organizations SET state='SUSPENDED' WHERE id=:tenant"),
            {"tenant": clinic.tenant},
        )
    try:
        for method, path, purpose, query, body, key in _remaining_routes():
            _assert_error(
                _invoke(clinic, method, path, purpose, query, body, key),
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


def test_status_and_preflight_routes_require_exact_signed_selectors(
    b27_security_clinic,
):
    clinic = b27_security_clinic
    before = _snapshot(clinic)
    for method, path, purpose, _query, _body, key in _remaining_routes():
        if not path.endswith(("status", "preflight")):
            continue
        _assert_error(
            _invoke(
                clinic, method, path, purpose, "", None if method == "GET" else {}, key
            ),
            422,
            "INVALID_INPUT",
            "Invalid request",
        )
    assert _snapshot(clinic) == before


def test_bff_finalization_status_and_original_redemption_bind_exact_attempt(
    invited_patients,
    monkeypatch,
):
    sessions = invited_patients
    monkeypatch.setenv("CP_POLICY_FILE", "/tmp/b21-policy-control/api.json")
    content = b"Synthetic T073 exact attachment bytes"
    attachment = _init(sessions.owner, _patient(sessions.owner), len(content))
    target = attachment["attachment_id"]
    base = f"/v1/attachments/{target}"
    staged = _projection(_upload(sessions.owner, attachment, content), 200)
    key = str(uuid4())
    clean = _projection(_finalize(sessions.owner, staged, key), 200)
    (finalized,) = [
        row
        for row in _rows("staging_attempts", target)
        if row["phase"] == "ATTACHMENT_FINALIZE_PREPARE"
    ]
    query = {
        "generation": clean["generation"],
        "request_digest": finalized["request_digest"],
    }
    before = _creation_effects(sessions.clinic)
    status_path = base + "/finalize/status"
    assert _projection(
        _private(
            sessions,
            status_path,
            "ATTACHMENT_FINALIZE_STATUS",
            method="GET",
            query=query,
            key=key,
        ),
        200,
    ) == {**clean, "phase": "COMMITTED"}
    _denied(
        _private(
            sessions,
            status_path,
            "ATTACHMENT_FINALIZE_STATUS",
            method="GET",
            query={**query, "generation": query["generation"] + 1},
            key=key,
        ),
        409,
    )
    _denied(
        _private(
            sessions,
            status_path,
            "ATTACHMENT_FINALIZE_STATUS",
            method="GET",
            query=query,
            key=key,
            signed_path=f"/v1/attachments/{uuid4()}/finalize/status",
        ),
        401,
    )
    assert _creation_effects(sessions.clinic) == before

    bearer = _grant(sessions.owner, target)
    preflight_path = base + "/download/preflight"
    command = json.dumps({"bearer": bearer}).encode()
    before = _creation_effects(sessions.clinic)
    _denied(
        _private(
            sessions,
            preflight_path,
            "ATTACHMENT_DOWNLOAD_PREFLIGHT",
            body=command,
            signed_body=b"{}",
        ),
        401,
    )
    _denied(
        _private(sessions, preflight_path, "ATTACHMENT_DOWNLOAD_REDEEM", body=command),
        403,
    )
    assert _creation_effects(sessions.clinic) == before
    attempt = _projection(
        _private(
            sessions, preflight_path, "ATTACHMENT_DOWNLOAD_PREFLIGHT", body=command
        ),
        200,
    )
    query = {"attempt_id": attempt["attempt_id"]}
    status_path = base + "/download/status"
    before = _creation_effects(sessions.clinic)
    assert (
        _projection(
            _private(
                sessions,
                status_path,
                "ATTACHMENT_DOWNLOAD_STATUS",
                method="GET",
                query=query,
            ),
            200,
        )["outcome"]
        == "PENDING"
    )
    _denied(
        _private(
            sessions,
            status_path,
            "ATTACHMENT_DOWNLOAD_STATUS",
            method="GET",
            query={"attempt_id": str(uuid4())},
        ),
        404,
    )
    assert _creation_effects(sessions.clinic) == before
    redeem = json.dumps({"bearer": bearer, **query}).encode()
    result, headers, payload = _private(
        sessions, base + "/download/redeem", "ATTACHMENT_DOWNLOAD_REDEEM", body=redeem
    )
    assert (result, payload) == (200, content)
    assert (
        headers["Cache-Control"] == "no-store"
        and headers["X-Content-Type-Options"] == "nosniff"
    )
    assert headers["Content-Type"].startswith("text/plain") and headers[
        "Content-Disposition"
    ].startswith("attachment;")
    before = _creation_effects(sessions.clinic)
    assert (
        _projection(
            _private(
                sessions,
                status_path,
                "ATTACHMENT_DOWNLOAD_STATUS",
                method="GET",
                query=query,
            ),
            200,
        )["outcome"]
        == "COMMITTED"
    )
    _denied(_download(sessions.owner, target, bearer), 404)
    assert _creation_effects(sessions.clinic) == before


def test_bff_export_status_and_artifact_attempt_cannot_cross_selectors(
    invited_patients,
    monkeypatch,
):
    sessions = invited_patients
    monkeypatch.setenv("CP_POLICY_FILE", "/tmp/b21-policy-control/api.json")
    patient = _patient(sessions.owner)
    key = str(uuid4())
    export = _create_export(sessions.owner, patient, "csv", key)
    (row,) = _export_rows("patient_exports", export)
    status_path = f"/v1/patients/{patient}/exports/status"
    query = {"request_digest": row["request_digest"], "generation": row["generation"]}
    before = _creation_effects(sessions.clinic)
    assert _projection(
        _private(
            sessions, status_path, "EXPORT_STATUS", method="GET", query=query, key=key
        ),
        200,
    ) == {**export, "phase": "COMMITTED"}
    _denied(
        _private(
            sessions,
            status_path,
            "EXPORT_STATUS",
            method="GET",
            query={**query, "generation": row["generation"] + 1},
            key=key,
        ),
        409,
    )
    _denied(
        _private(
            sessions,
            status_path,
            "EXPORT_STATUS",
            method="GET",
            query=query,
            key=key,
            signed_path=f"/v1/patients/{uuid4()}/exports/status",
        ),
        401,
    )
    assert _creation_effects(sessions.clinic) == before
    base = f"/v1/exports/{export['export_id']}"
    grant = _export_grant(sessions.owner, export, "record")
    command = {"artifact": "record", "bearer": grant["bearer"]}
    before = _creation_effects(sessions.clinic)
    _denied(
        _private(
            sessions,
            base + "/download/preflight",
            "EXPORT_DOWNLOAD_PREFLIGHT",
            body=json.dumps({**command, "artifact": "manifest"}).encode(),
        ),
        404,
    )
    assert _creation_effects(sessions.clinic) == before
    attempt = _projection(
        _private(
            sessions,
            base + "/download/preflight",
            "EXPORT_DOWNLOAD_PREFLIGHT",
            body=json.dumps(command).encode(),
        ),
        200,
    )
    query = {"artifact": "record", "attempt_id": attempt["attempt_id"]}
    before = _creation_effects(sessions.clinic)
    status_path = base + "/download/status"
    assert (
        _projection(
            _private(
                sessions,
                status_path,
                "EXPORT_DOWNLOAD_STATUS",
                method="GET",
                query=query,
            ),
            200,
        )["outcome"]
        == "PENDING"
    )
    _denied(
        _private(
            sessions,
            status_path,
            "EXPORT_DOWNLOAD_STATUS",
            method="GET",
            query={**query, "artifact": "manifest"},
        ),
        404,
    )
    _denied(
        _private(
            sessions,
            base + "/download/redeem",
            "EXPORT_DOWNLOAD_REDEEM",
            body=json.dumps({**command, **query, "artifact": "manifest"}).encode(),
        ),
        404,
    )
    assert _creation_effects(sessions.clinic) == before
    response, headers, payload = _private(
        sessions,
        base + "/download/redeem",
        "EXPORT_DOWNLOAD_REDEEM",
        body=json.dumps({**command, **query}).encode(),
    )
    assert response == 200 and payload
    artifact = next(
        row
        for row in _export_rows("export_artifacts", export)
        if row["kind"] == "RECORD"
    )
    assert _digest(payload) == artifact["content_digest"]
    assert (
        headers["Cache-Control"] == "no-store"
        and headers["X-Content-Type-Options"] == "nosniff"
    )
    assert headers["Content-Type"] == "text/csv; charset=utf-8"
    assert headers["Content-Disposition"] == 'attachment; filename="patient-record.csv"'
    before = _creation_effects(sessions.clinic)
    assert (
        _projection(
            _private(
                sessions,
                status_path,
                "EXPORT_DOWNLOAD_STATUS",
                method="GET",
                query=query,
            ),
            200,
        )["outcome"]
        == "COMMITTED"
    )
    _denied(
        _private(
            sessions,
            base + "/download/redeem",
            "EXPORT_DOWNLOAD_REDEEM",
            body=json.dumps({**command, **query}).encode(),
        ),
        404,
    )
    assert _creation_effects(sessions.clinic) == before
