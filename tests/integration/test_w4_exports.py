"""T030 full-record export authority through real signed database phases."""

import csv
import io
import json
from dataclasses import replace
from datetime import datetime
from hashlib import sha256
from uuid import UUID, uuid4

import pytest
from carepulse.config import Endpoint, FileRuntimeSettings
from carepulse.files import export_downloads
from carepulse.files.contracts import MAX_CHUNK, InitiateAttachment
from carepulse.files.downloads import issue_grant
from carepulse.files.export_contracts import (
    ExportGrant,
    ExportStatus,
    ExtractExport,
    PublishExport,
    ReserveExport,
)
from carepulse.files.export_downloads import (
    export_download_status,
    issue_export_grant,
    preflight_export_download,
    redeem_export_download,
)
from carepulse.files.exports import (
    export_status,
    extract_export,
    publish_export,
    reserve_export,
)
from carepulse.files.lifecycle import initiate_attachment
from carepulse.files.scanner import ScanEvidence
from carepulse.identity.contracts import ContractError
from carepulse.identity.runtime_identity import current_request
from runtime_identity_fixture import signed_test_transaction
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_patients import create_patient, private_request
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_pricing import _fresh_receptionist_session, _owner_changes_manager
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w3_boundary_security import _foreign_actor_and_patient
from test_w3_visits import (
    CLINICAL,
    admitted,
    detail,
    effects,
    terminal_body,
    visit_request,
)
from test_w4_file_races import (
    _finalize,
    _observe_unlocked_digest,
    _phase,
    _prepare,
    _stage,
)
from test_w4_file_races import (
    _publish as _upload_publish,
)

RECIPIENT = "Synthetic recipient"
ORIGINAL = b"synthetic original not in export"
PURPOSE = "Synthetic full record handoff"


@pytest.fixture
def exports(booking_clinic, tmp_path, monkeypatch):
    clinic = booking_clinic
    policy = replace(
        clinic.config.policy.file_policy,
        allowed_classes=("preliminary-report", "clinical-report"),
        max_file_bytes=2 * MAX_CHUNK,
        max_files_per_record=8,
        max_total_storage_bytes_per_record=16 * MAX_CHUNK,
        scanner_required=True,
    )
    clinic.config = replace(
        clinic.config,
        policy=replace(
            clinic.config.policy, file_policy=policy, download_grant_expiry_seconds=120
        ),
        scan_enabled=True,
        scan=Endpoint("scan", 3310),
        file_encryption_key="synthetic-v1=" + "ab" * 32,
    )
    clinic.file_settings = FileRuntimeSettings(tmp_path, 120, 10, True)

    def scanned(config, attachment, content, timeout):
        assert (
            config.scan_enabled
            and attachment.declared_mime == "text/plain"
            and timeout == 10
        )
        return ScanEvidence(
            "CLEAN",
            "ClamAV",
            "synthetic-protocol",
            sha256(content).hexdigest(),
            "text/plain",
        )

    monkeypatch.setattr("carepulse.files.lifecycle.scan_attachment", scanned)
    return clinic


def _command(format="csv", **overrides):
    return {
        "format": format,
        "purpose": PURPOSE,
        "recipient": RECIPIENT,
        "verification": {"method": "preparatory check", "outcome": "VERIFIED"},
    } | overrides


def _reserve(clinic, actor, patient, key, command=None, *, timestamp=None):
    body = _command() if command is None else command
    return _phase(
        clinic,
        actor,
        "EXPORT_RESERVE",
        f"/v1/patients/{patient}/exports/reserve",
        lambda ctx: reserve_export(
            ctx, UUID(str(patient)), ReserveExport.model_validate(body)
        ),
        body=body,
        key=key,
        timestamp=timestamp,
    )


def _extract(clinic, actor, reservation, key, *, timestamp=None, **overrides):
    body = {k: reservation[k] for k in ("patient_id", "generation", "request_digest")}
    body |= {"expected_revision": reservation["revision"]} | overrides
    export_id = UUID(reservation["export_id"])
    return _phase(
        clinic,
        actor,
        "EXPORT_EXTRACT",
        f"/v1/exports/{export_id}/extract",
        lambda ctx: extract_export(ctx, export_id, ExtractExport.model_validate(body)),
        body=body,
        key=key,
        timestamp=timestamp,
    )


def _publish(clinic, actor, prepared, key, *, timestamp=None, **overrides):
    body = {
        k: prepared[k]
        for k in (
            "patient_id",
            "generation",
            "request_digest",
            "attempt_id",
            "snapshot_digest",
            "record_object_id",
            "manifest_object_id",
            "record_digest",
            "manifest_digest",
        )
    }
    body |= {"expected_revision": prepared["revision"]} | overrides
    export_id = UUID(prepared["export_id"])
    return _phase(
        clinic,
        actor,
        "EXPORT_PUBLISH",
        f"/v1/exports/{export_id}/publish",
        lambda ctx: publish_export(ctx, export_id, PublishExport.model_validate(body)),
        body=body,
        key=key,
        timestamp=timestamp,
    )


def _status(clinic, actor, patient, key, digest, generation=None):
    body = {"request_digest": digest}
    if generation is not None:
        body["generation"] = generation
    return _phase(
        clinic,
        actor,
        "EXPORT_STATUS",
        f"/v1/patients/{patient}/exports/status",
        lambda ctx: export_status(
            ctx, UUID(str(patient)), ExportStatus.model_validate(body)
        ),
        method="GET",
        query=body,
        key=key,
    )


def _create(clinic, actor, patient, command=None, key=None):
    key = key or str(uuid4())
    reserved = _reserve(clinic, actor, patient, key, command)
    prepared = _extract(clinic, actor, reserved, key)
    return _publish(clinic, actor, prepared, key), reserved, prepared, key


def _issue(clinic, actor, export_id, artifact="record", **overrides):
    body = {
        "artifact": artifact,
        "recipient": RECIPIENT,
        "verification": {"method": "actual handoff check", "outcome": "VERIFIED"},
    } | overrides
    return _phase(
        clinic,
        actor,
        "EXPORT_GRANT_ISSUE",
        f"/v1/exports/{export_id}/download-grants",
        lambda ctx: issue_export_grant(
            ctx, UUID(str(export_id)), ExportGrant.model_validate(body)
        ),
        body=body,
    )


def _preflight(clinic, actor, export_id, artifact, bearer):
    return _phase(
        clinic,
        actor,
        "EXPORT_DOWNLOAD_PREFLIGHT",
        f"/v1/exports/{export_id}/download/preflight",
        lambda ctx: preflight_export_download(
            ctx, UUID(str(export_id)), artifact, bearer
        ),
        body={"artifact": artifact, "bearer": bearer},
    )


def _redeem(clinic, actor, export_id, artifact, bearer, attempt_id, *, timestamp=None):
    return _phase(
        clinic,
        actor,
        "EXPORT_DOWNLOAD_REDEEM",
        f"/v1/exports/{export_id}/download/redeem",
        lambda ctx: redeem_export_download(
            ctx, UUID(str(export_id)), artifact, bearer, UUID(str(attempt_id))
        ),
        body={"artifact": artifact, "bearer": bearer, "attempt_id": str(attempt_id)},
        timestamp=timestamp,
    )


def _download_status(clinic, actor, export_id, artifact, attempt_id):
    return _phase(
        clinic,
        actor,
        "EXPORT_DOWNLOAD_STATUS",
        f"/v1/exports/{export_id}/download/status",
        lambda ctx: export_download_status(
            ctx, UUID(str(export_id)), artifact, UUID(str(attempt_id))
        ),
        method="GET",
        query={"artifact": artifact, "attempt_id": str(attempt_id)},
    )


def _effects(clinic):
    result = effects(clinic)
    with clinic.migration.connect() as conn:
        for table in (
            "patients",
            "patient_exports",
            "export_artifacts",
            "private_objects",
            "staging_attempts",
            "download_grants",
            "attachments",
            "upload_chunks",
            "b21_cleanup_claims",
        ):
            result[table] = list(
                conn.scalars(
                    text(
                        f"SELECT to_jsonb(r) FROM public.{table} r WHERE organization_id=:t ORDER BY to_jsonb(r)::text"
                    ),
                    {"t": clinic.tenant},
                )
            )
    return result


def _history(clinic, archived=False):
    visit = admitted(clinic)
    patient = UUID(detail(clinic, visit)["patient_id"])
    assert (
        private_request(
            clinic,
            clinic.owner,
            f"/v1/patients/{patient}",
            method="PATCH",
            body={
                "expected_demographic_revision": 0,
                "preliminary_medical_history": "Synthetic intake",
            },
            key=str(uuid4()),
        )[0]
        == 200
    )
    assert (
        visit_request(
            clinic,
            clinic.owner,
            visit,
            "clinical",
            {
                "expected_visit_revision": 0,
                "diagnosis": "Synthetic diagnosis",
                "medical_notes": "Synthetic narrative",
                "recommendation": "Synthetic recommendation",
            },
        )[0]
        == 200
    )
    body = {
        "patient_id": str(patient),
        "visit_id": str(visit),
        "class": "clinical-report",
        "filename": "synthetic.txt",
        "declared_mime": "text/plain",
        "size_bytes": len(ORIGINAL),
    }
    attachment = UUID(
        _phase(
            clinic,
            clinic.owner,
            "ATTACHMENT_INITIATE",
            "/v1/attachments/initiate",
            lambda ctx: initiate_attachment(
                ctx, InitiateAttachment.model_validate(body)
            ),
            body=body,
            key=str(uuid4()),
        )["attachment_id"]
    )
    staged = _stage(
        clinic,
        clinic.owner,
        attachment,
        ORIGINAL,
        offset=0,
        total=len(ORIGINAL),
        whole=sha256(ORIGINAL).hexdigest(),
        revision=0,
    )
    uploaded = _upload_publish(clinic, clinic.owner, attachment, staged)
    key = str(uuid4())
    assert (
        _finalize(
            clinic,
            clinic.owner,
            attachment,
            _prepare(clinic, clinic.owner, attachment, uploaded["revision"], key),
            key,
        )["state"]
        == "CLEAN"
    )
    assert (
        visit_request(
            clinic,
            clinic.owner,
            visit,
            "complete",
            terminal_body(detail(clinic, visit)),
        )[0]
        == 200
    )
    assert (
        visit_request(
            clinic,
            clinic.owner,
            visit,
            "clinical",
            {
                "expected_visit_revision": 1,
                "diagnosis": "Corrected synthetic diagnosis",
            },
        )[0]
        == 200
    )
    if archived:
        assert (
            private_request(
                clinic,
                clinic.owner,
                f"/v1/patients/{patient}/archive",
                method="POST",
                body={"reason": "Synthetic archive", "expected_lifecycle_revision": 0},
                key=str(uuid4()),
            )[0]
            == 200
        )
    return patient, visit, attachment


def _deny(clinic, call, statuses=(403, 404, 409, 422)):
    before = _effects(clinic)
    with pytest.raises(ContractError) as caught:
        call()
    assert caught.value.status_code in statuses
    assert _effects(clinic) == before


def _storage_snapshot(clinic):
    return {
        path.relative_to(clinic.file_settings.root): (
            sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        )
        for path in clinic.file_settings.root.rglob("*")
    }


def _assert_invalid_reserve_scope(clinic, actor, patient):
    command = _command()
    before, physical = _effects(clinic), _storage_snapshot(clinic)

    def activate(ctx):
        request = current_request.get()
        assert request is not None
        with clinic.migration.begin() as observer:
            observer.execute(text("SET LOCAL ROLE carepulse_identity_owner"))
            assert (
                observer.scalar(
                    text(
                        "SELECT body_scope_valid FROM f01_private.requests WHERE id=:id"
                    ),
                    {"id": request.request_id},
                )
                is False
            )
        with ctx.transaction():
            pytest.fail("Invalid signed reserve reached protected authority")

    for field in ("purpose", "verification"):
        raw = json.dumps({k: v for k, v in command.items() if k != field}).encode()
        with pytest.raises(ContractError) as denied:
            _phase(
                clinic,
                actor,
                "EXPORT_RESERVE",
                f"/v1/patients/{patient}/exports/reserve",
                activate,
                body=raw,
                key=str(uuid4()),
            )
        assert denied.value.status_code == 403
        assert isinstance(denied.value.__cause__, DBAPIError)
        assert denied.value.__cause__.orig.sqlstate == "42501"
        if _effects(clinic) != before:
            pytest.fail(
                "Invalid signed reserve changed database effects", pytrace=False
            )
        if _storage_snapshot(clinic) != physical:
            pytest.fail("Invalid signed reserve changed private storage", pytrace=False)


@pytest.mark.parametrize("role", ["owner", "manager", "receptionist"])
@pytest.mark.parametrize("archived", [False, True])
@pytest.mark.parametrize("format", ["csv", "pdf"])
def test_all_staff_full_history_and_independent_verified_handoff(
    exports, role, archived, format
):
    clinic = exports
    patient, visit, attachment = _history(clinic, archived)
    actor = getattr(clinic, role, None)
    if role == "manager":
        _owner_changes_manager(clinic, True, 0)
        actor = _fresh_receptionist_session(clinic, 1)
    clinical = effects(clinic)
    with clinic.migration.connect() as observer:
        verification_lower = observer.scalar(text("SELECT clock_timestamp()"))
    key = str(uuid4())
    reserved = _reserve(clinic, actor, patient, key, _command(format))
    with clinic.migration.connect() as observer:
        verification_upper = observer.scalar(text("SELECT clock_timestamp()"))
    prepared = _extract(clinic, actor, reserved, key)
    ready = _publish(clinic, actor, prepared, key)
    assert ready["state"] == "READY" and ready["phase"] == "COMMITTED"
    export_id = ready["export_id"]
    before = _effects(clinic)
    row = next(r for r in before["patient_exports"] if r["id"] == export_id)
    assert row["creator_id"] == row["verifier_id"] == actor.staff_id
    assert row["creator_role"] == actor.role and row["purpose"] == PURPOSE
    assert (
        row["recipient_reference"] == RECIPIENT
        and row["verification_outcome"] == "VERIFIED"
    )
    assert row["verification_method"] == "preparatory check"
    verified_at = datetime.fromisoformat(row["verified_at"])
    assert verification_lower <= verified_at <= verification_upper
    assert verified_at == datetime.fromisoformat(row["created_at"])
    assert verified_at <= datetime.fromisoformat(row["as_of"])
    artifacts = {
        r["kind"]: r for r in before["export_artifacts"] if r["export_id"] == export_id
    }
    assert set(artifacts) == {"RECORD", "MANIFEST"}
    assert {r["id"] for r in artifacts.values()} == {
        ready["record_artifact_id"],
        ready["manifest_artifact_id"],
    }
    (ready_audit,) = [
        audit
        for audit in before["sensitive_audit"]
        if audit["action"] == "PATIENT_EXPORT_READY"
        and audit["after_state"]["export_id"] == export_id
    ]
    assert ready_audit["id"] == row["success_audit_id"]
    assert ready_audit["actor_staff_id"] == actor.staff_id
    assert ready_audit["actor_role"] == actor.role
    assert ready_audit["after_state"]["purpose"] == PURPOSE
    assert ready_audit["after_state"]["verification_method"] == "preparatory check"
    assert ready_audit["after_state"]["verifier_id"] == row["verifier_id"]
    assert ready_audit["after_state"]["verification_outcome"] == "VERIFIED"
    assert (
        datetime.fromisoformat(ready_audit["after_state"]["verified_at"]) == verified_at
    )
    (receipt,) = [
        receipt
        for receipt in before["idempotency_receipts"]
        if receipt["operation"] == "exports.create"
        and receipt["result_projection"]["export_id"] == export_id
    ]
    assert receipt["id"] == row["receipt_id"]
    assert receipt["result_projection"] == {
        k: v for k, v in ready.items() if k != "phase"
    }
    objects = [
        obj for obj in before["private_objects"] if obj.get("export_id") == export_id
    ]
    assert len(objects) == 2 and all(obj["state"] == "COMMITTED" for obj in objects)
    assert {obj["id"] for obj in objects} == {
        a["private_object_id"] for a in artifacts.values()
    }
    assert not [r for r in before["download_grants"] if r.get("export_id") == export_id]
    assert _reserve(clinic, actor, patient, key, _command(format)) == ready
    assert _status(clinic, actor, patient, key, prepared["request_digest"]) == ready
    assert _effects(clinic) == before
    _deny(clinic, lambda: _issue(clinic, actor, export_id, recipient="other recipient"))
    record = _issue(clinic, actor, export_id)
    manifest = _issue(clinic, actor, export_id, "manifest")
    _deny(
        clinic,
        lambda: _preflight(clinic, actor, export_id, "manifest", record["bearer"]),
    )
    contents = {}
    for kind, grant in (("record", record), ("manifest", manifest)):
        attempt = _preflight(clinic, actor, export_id, kind, grant["bearer"])
        with _observe_unlocked_digest(
            clinic, patient, export_downloads, artifacts[kind.upper()]["content_digest"]
        ):
            result = _redeem(
                clinic, actor, export_id, kind, grant["bearer"], attempt["attempt_id"]
            )
        contents[kind] = result.content
        assert (
            sha256(result.content).hexdigest()
            == artifacts[kind.upper()]["content_digest"]
        )
        assert (
            _download_status(clinic, actor, export_id, kind, attempt["attempt_id"])[
                "outcome"
            ]
            == "COMMITTED"
        )
        _deny(
            clinic,
            lambda kind=kind, grant=grant, attempt=attempt: _redeem(
                clinic, actor, export_id, kind, grant["bearer"], attempt["attempt_id"]
            ),
        )
    manifest_data = json.loads(contents["manifest"])
    assert manifest_data["patient_id"] == str(patient)
    assert datetime.fromisoformat(manifest_data["as_of"]) == datetime.fromisoformat(
        ready["as_of"]
    )
    assert [
        (a["attachment_id"], a["class"], a["visit_id"])
        for a in manifest_data["attachments"]
    ] == [(str(attachment), "clinical-report", str(visit))]
    assert ORIGINAL not in contents["record"] and ORIGINAL not in contents["manifest"]
    if format == "csv":
        rows = list(csv.DictReader(io.StringIO(contents["record"].decode())))
        assert {r["patient_id"] for r in rows} == {str(patient)}
        assert {datetime.fromisoformat(r["as_of"]) for r in rows} == {
            datetime.fromisoformat(ready["as_of"])
        }
        assert {
            "patient",
            "appointments",
            "appointment_history",
            "appointment_price_snapshots",
            "visits",
            "clinical_revisions",
            "completion_attestations",
        } <= {r["section"] for r in rows}
        values = {(r["section"], r["field"], r["value"]) for r in rows}
        assert ("patient", "preliminary_medical_history", "Synthetic intake") in values
        assert ("visits", "diagnosis", "Corrected synthetic diagnosis") in values
        assert ("visits", "medical_notes", "Synthetic narrative") in values
        assert ("appointments", "status", "Completed") in values
        assert str(visit) in {r["record_id"] for r in rows}
        assert str(attachment) not in {r["record_id"] for r in rows}
    else:
        import pypdfium2

        with pypdfium2.PdfDocument(contents["record"]) as document:
            chunks = []
            for page in document:
                try:
                    tp = page.get_textpage()
                    try:
                        chunks.append(tp.get_text_range())
                    finally:
                        tp.close()
                finally:
                    page.close()
            rendered = " ".join(" ".join(chunks).split())
        for marker in (
            "Synthetic intake",
            "Corrected synthetic diagnosis",
            "Synthetic narrative",
            "Completed",
            str(visit),
        ):
            assert marker in rendered
    after = _effects(clinic)
    grants = [r for r in after["download_grants"] if r.get("export_id") == export_id]
    assert len(grants) == 2 and {r["state"] for r in grants} == {"CONSUMED"}
    assert {r["artifact_id"] for r in grants} == {r["id"] for r in artifacts.values()}
    for grant in grants:
        assert grant["actor_id"] == grant["handoff_verifier_id"] == actor.staff_id
        assert grant["handoff_recipient_reference"] == RECIPIENT
        assert grant["handoff_method"] == "actual handoff check"
        assert datetime.fromisoformat(row["as_of"]) <= datetime.fromisoformat(
            grant["handoff_verified_at"]
        )
        for action in ("PATIENT_EXPORT_GRANT_ISSUED", "DOWNLOAD_GRANT_REDEEMED"):
            (audit,) = [
                audit
                for audit in after["sensitive_audit"]
                if audit["action"] == action
                and audit["after_state"].get("grant_id") == grant["id"]
            ]
            assert audit["actor_staff_id"] == actor.staff_id
            assert audit["actor_role"] == actor.role
            evidence = audit["after_state"]
            assert evidence["export_id"] == export_id
            assert evidence["artifact_id"] == grant["artifact_id"]
            assert evidence["purpose"] == PURPOSE
            assert evidence["recipient_reference"] == RECIPIENT
            assert evidence["verifier_id"] == actor.staff_id
            assert evidence["verification_outcome"] == "VERIFIED"
            assert datetime.fromisoformat(
                evidence["verified_at"]
            ) == datetime.fromisoformat(grant["handoff_verified_at"])
    for table in clinical:
        if table not in {"sensitive_audit", "idempotency_receipts"}:
            assert clinical[table] == effects(clinic)[table]
    again, _, _, _ = _create(clinic, actor, patient, _command(format))
    assert (
        again["export_id"] != export_id
        and again["record_artifact_id"] != ready["record_artifact_id"]
    )
    assert _reserve(clinic, actor, patient, key, _command(format)) == ready
    if role != "owner":
        status, projection = visit_request(clinic, actor, visit, "read")
        assert status in (200, 404)
        if status == 200:
            assert not CLINICAL & projection["data"].keys()
        assert visit_request(
            clinic,
            actor,
            visit,
            "clinical",
            {"expected_visit_revision": 2, "diagnosis": "Denied"},
        )[0] in (403, 404)
        _deny(
            clinic,
            lambda: _phase(
                clinic,
                actor,
                "ATTACHMENT_GRANT_ISSUE",
                f"/v1/attachments/{attachment}/download-grants",
                lambda ctx: issue_grant(ctx, attachment),
            ),
        )


def test_export_scope_conflicts_and_manager_designation(exports):
    clinic = exports
    patient, _, _ = _history(clinic)
    other = UUID(create_patient(clinic, clinic.owner)["id"])
    foreign, foreign_patient = _foreign_actor_and_patient(clinic)
    _owner_changes_manager(clinic, True, 0)
    manager = _fresh_receptionist_session(clinic, 1)
    _assert_invalid_reserve_scope(clinic, manager, patient)
    ready, reserved, _, key = _create(clinic, manager, patient)
    before = _effects(clinic)
    assert _extract(clinic, manager, reserved, key) == ready
    assert _effects(clinic) == before
    with clinic.runtime.connect() as connection:
        assert connection.scalar(text("SELECT public.f01_b22_snapshot()")) is None
        assert (
            connection.scalar(text("SELECT count(*) FROM public.patient_exports")) == 0
        )
        assert (
            connection.scalar(text("SELECT count(*) FROM public.export_artifacts")) == 0
        )
    with signed_test_transaction(
        clinic,
        manager,
        method="GET",
        path=f"/v1/patients/{patient}",
        purpose="PATIENT_REGISTRY",
    ) as (connection, _):
        assert connection.scalar(text("SELECT public.f01_b22_snapshot()")) is None
        assert (
            connection.scalar(text("SELECT count(*) FROM public.patient_exports")) == 0
        )
        assert (
            connection.scalar(text("SELECT count(*) FROM public.export_artifacts")) == 0
        )
    assert _effects(clinic) == before
    _deny(
        clinic,
        lambda: _extract(clinic, manager, reserved, key, expected_revision=2147483647),
        statuses=(409,),
    )
    _deny(
        clinic,
        lambda: _reserve(
            clinic, manager, patient, key, _command(purpose="Different purpose")
        ),
    )
    _deny(clinic, lambda: _reserve(clinic, manager, other, key))
    _deny(clinic, lambda: _reserve(clinic, manager, foreign_patient, str(uuid4())))
    _deny(clinic, lambda: _reserve(clinic, foreign, patient, str(uuid4())))
    _deny(clinic, lambda: _issue(clinic, foreign, ready["export_id"]))
    _deny(clinic, lambda: _issue(clinic, manager, uuid4()))
    _owner_changes_manager(clinic, False, 1)
    ordinary = _fresh_receptionist_session(clinic, 2)
    grant = _issue(clinic, ordinary, ready["export_id"])
    attempt = _preflight(
        clinic, ordinary, ready["export_id"], "record", grant["bearer"]
    )
    assert _redeem(
        clinic,
        ordinary,
        ready["export_id"],
        "record",
        grant["bearer"],
        attempt["attempt_id"],
    ).content
