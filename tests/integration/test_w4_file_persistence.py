"""T009: real PostgreSQL file metadata constraints and closed runtime boundary."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from carepulse.db import transaction
from carepulse.files.permissions import (
    can_attach,
    can_export_patient,
    can_read_attachment_metadata,
    can_read_original,
)
from carepulse.identity.receipts import Receipt, insert_tenant_receipt
from carepulse.notifications.evidence import append_sensitive_audit
from runtime_identity_fixture import signed_test_transaction
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, OperationalError
from test_appointment_persistence import _patient, _persist_with_status
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_pricing import _fresh_receptionist_session, _owner_changes_manager
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w3_boundary_security import _foreign_actor_and_patient
from test_w3_visits import effects

TABLES = (
    "attachments",
    "private_objects",
    "staging_attempts",
    "upload_chunks",
    "patient_exports",
    "export_artifacts",
    "download_grants",
)
PROJECTIONS = (
    "f01_d10_attachment_metadata",
    "f01_d10_original_scope",
    "f01_d10_export_scope",
)
CLASSES = (
    "preliminary-report",
    "preliminary-test-image",
    "clinical-report",
    "handwritten-prescription",
)
DIGEST = sha256(b"synthetic").hexdigest()
WHOLE = sha256(b"syntheticsynthetic").hexdigest()


@pytest.fixture
def file_clinic(patient_backend):
    clinic = patient_backend
    foreign_actor, foreign_patient = _foreign_actor_and_patient(clinic)
    patients, visits = {}, {}
    for actor in (clinic.owner, foreign_actor):
        tenant, doctor = UUID(actor.organization_id), UUID(actor.staff_id)
        with transaction(clinic.migration, tenant) as connection:
            local = [
                UUID(foreign_patient)
                if actor == foreign_actor
                else _patient(connection, tenant),
                _patient(connection, tenant),
            ]
            patients[tenant] = local
            visits[tenant] = []
            for index, patient in enumerate(local):
                appointment = _persist_with_status(
                    connection,
                    tenant,
                    patient,
                    doctor,
                    "In Examination",
                    service_date=date(2026, 10, 27 + index),
                )
                visits[tenant].append(
                    connection.scalar(
                        text(
                            "SELECT id FROM public.visits WHERE organization_id=:tenant AND appointment_id=:id"
                        ),
                        {"tenant": tenant, "id": appointment["id"]},
                    )
                )
            assert all(visits[tenant])
    return SimpleNamespace(
        clinic=clinic, foreign=foreign_actor, patients=patients, visits=visits
    )


def _snapshot(fixture):
    clinic = fixture.clinic
    snapshot = {
        str(tenant): effects(clinic, tenant=tenant)
        for tenant in (clinic.tenant, clinic.other)
    }
    with clinic.migration.connect() as connection:
        for table in TABLES:
            snapshot[table] = connection.scalars(
                text(
                    f"SELECT to_jsonb(r) FROM public.{table} r WHERE organization_id IN (:a,:b) ORDER BY to_jsonb(r)::text"
                ),
                {"a": clinic.tenant, "b": clinic.other},
            ).all()
    return snapshot


def _insert(connection, table, fields, returning="id"):
    columns = ",".join(fields)
    parameters = ",".join(f":{name}" for name in fields)
    return connection.scalar(
        text(
            f"INSERT INTO public.{table} ({columns}) VALUES ({parameters}) RETURNING {returning}"
        ),
        fields,
    )


def _denied(fixture, statement, sqlstate="23514"):
    before = _snapshot(fixture)
    with (
        pytest.raises(DBAPIError) as rejected,
        fixture.clinic.migration.begin() as connection,
    ):
        statement(connection)
    assert rejected.value.orig.sqlstate == sqlstate
    assert _snapshot(fixture) == before


def _attachment_fields(fixture, **overrides):
    clinic = fixture.clinic
    return {
        "organization_id": clinic.tenant,
        "patient_id": fixture.patients[clinic.tenant][0],
        "attachment_class": "preliminary-report",
        "uploader_id": UUID(clinic.owner.staff_id),
        "uploader_role": clinic.owner.role,
        "original_filename": "synthetic.pdf",
        "declared_mime": "application/pdf",
        "extension": ".pdf",
        **overrides,
    }


def _attachment(fixture, **overrides):
    with fixture.clinic.migration.begin() as connection:
        return _insert(
            connection, "attachments", _attachment_fields(fixture, **overrides)
        )


def _update(connection, table, identity, fields, *, key="id"):
    assignments = ",".join(f"{name}=:{name}" for name in fields)
    assert (
        connection.execute(
            text(f"UPDATE public.{table} SET {assignments} WHERE {key}=:identity"),
            {**fields, "identity": identity},
        ).rowcount
        == 1
    )


def test_attachment_class_patient_visit_and_attribution_constraints(file_clinic):
    fixture = file_clinic
    clinic = fixture.clinic
    patient, other_patient = fixture.patients[clinic.tenant]
    visit, wrong_visit = fixture.visits[clinic.tenant]
    foreign_visit = fixture.visits[clinic.other][0]
    expected = []
    for category in CLASSES:
        association = None if category.startswith("preliminary-") else visit
        identity = _attachment(fixture, attachment_class=category, visit_id=association)
        expected.append(
            (
                identity,
                patient,
                association,
                category,
                UUID(clinic.owner.staff_id),
                clinic.owner.role,
                "INITIATED",
                0,
                1,
            )
        )
    with clinic.migration.connect() as connection:
        rows = connection.execute(
            text("""
            SELECT id,patient_id,visit_id,attachment_class,uploader_id,uploader_role,state,revision,generation
            FROM public.attachments WHERE organization_id=:tenant
        """),
            {"tenant": clinic.tenant},
        ).all()
        assert set(rows) == set(expected)
    invalid = (
        ({"attachment_class": "clinical-report"}, "23514"),
        ({"attachment_class": "handwritten-prescription"}, "23514"),
        ({"attachment_class": "synthetic-unmapped"}, "23514"),
        ({"visit_id": wrong_visit}, "23503"),
        ({"visit_id": foreign_visit}, "23503"),
        ({"visit_id": uuid4()}, "23503"),
        ({"patient_id": fixture.patients[clinic.other][0]}, "23503"),
        ({"patient_id": uuid4()}, "23503"),
        ({"uploader_id": UUID(fixture.foreign.staff_id)}, "23514"),
        ({"uploader_role": "RECEPTIONIST"}, "23514"),
        ({"state": "CLEAN"}, "23514"),
    )
    for changes, sqlstate in invalid:
        _denied(
            fixture,
            lambda c, changes=changes: _insert(
                c, "attachments", _attachment_fields(fixture, **changes)
            ),
            sqlstate,
        )
    assert _attachment(
        fixture,
        patient_id=other_patient,
        visit_id=wrong_visit,
        attachment_class="clinical-report",
        uploader_id=UUID(clinic.receptionist.staff_id),
        uploader_role="RECEPTIONIST",
    )
    identity = expected[0][0]
    for changes in (
        {"patient_id": other_patient},
        {"attachment_class": "preliminary-test-image"},
        {"uploader_id": UUID(clinic.receptionist.staff_id)},
        {"generation": 2},
        {"state": "CLEAN"},
    ):
        _denied(
            fixture,
            lambda c, changes=changes: _update(
                c, "attachments", identity, {"revision": 1, **changes}
            ),
        )


def _attempt_fields(fixture, attachment, **overrides):
    clinic = fixture.clinic
    return {
        "organization_id": clinic.tenant,
        "patient_id": fixture.patients[clinic.tenant][0],
        "owner_kind": "ATTACHMENT",
        "attachment_id": attachment,
        "operation": "attachments.upload",
        "idempotency_key": uuid4().hex,
        "request_digest": DIGEST,
        "phase": "ATTACHMENT_UPLOAD",
        "actor_id": UUID(clinic.owner.staff_id),
        "session_id": clinic.owner.session_id,
        "security_revision": int(clinic.owner.security_revision),
        "expected_revision": 1,
        "claimant_id": uuid4(),
        "lease_expires_at": datetime.now(UTC) + timedelta(minutes=10),
        "input_digest": DIGEST,
        "chunk_offset": 0,
        "chunk_length": 9,
        "chunk_digest": DIGEST,
        "total_length": 18,
        "whole_digest": WHOLE,
        **overrides,
    }


def _chunk_fields(attempt, fields):
    return {
        **{
            key: fields[key]
            for key in (
                "organization_id",
                "patient_id",
                "attachment_id",
                "chunk_offset",
                "chunk_length",
                "chunk_digest",
                "total_length",
                "whole_digest",
            )
        },
        "attempt_id": attempt,
        "committed_offset": fields["chunk_offset"] + fields["chunk_length"],
        "committed_revision": fields["expected_revision"] + 1,
    }


def _upload_start(fixture):
    attachment = _attachment(fixture)
    with fixture.clinic.migration.begin() as connection:
        _update(
            connection,
            "attachments",
            attachment,
            {
                "state": "UPLOADING",
                "revision": 1,
                "total_length": 18,
                "whole_digest": WHOLE,
            },
        )
    return attachment


def _stage_chunk(connection, fields):
    attempt = _insert(connection, "staging_attempts", fields, returning="attempt_id")
    assert isinstance(attempt, UUID)
    staged = {"state": "STAGED", "candidate_digest": DIGEST}
    if fields["chunk_offset"] == 9:
        staged |= {
            "assembly_length": 18,
            "assembly_digest": WHOLE,
            "assembly_outcome": "VERIFIED",
        }
    _update(connection, "staging_attempts", attempt, staged, key="attempt_id")
    return attempt


def _upload_complete(fixture, attachment):
    with fixture.clinic.migration.begin() as connection:
        for offset, revision in ((0, 1), (9, 2)):
            fields = _attempt_fields(
                fixture, attachment, chunk_offset=offset, expected_revision=revision
            )
            attempt = _stage_chunk(connection, fields)
            _insert(
                connection,
                "upload_chunks",
                _chunk_fields(attempt, fields),
                returning="attempt_id",
            )
        _update(
            connection, "attachments", attachment, {"state": "SCANNING", "revision": 4}
        )


def test_attempt_identity_and_independent_contiguous_chunk_positions(file_clinic):
    fixture = file_clinic
    attachment = _upload_start(fixture)
    fields = _attempt_fields(fixture, attachment)
    for changes, sqlstate in (
        ({"generation": 2}, "23514"),
        ({"expected_revision": 0}, "23514"),
        ({"chunk_offset": 9}, "23514"),
        ({"operation": "exports.create"}, "23514"),
        ({"phase": "ATTACHMENT_FINALIZE_PREPARE"}, "23514"),
        ({"session_id": "synthetic-wrong-session"}, "23514"),
        ({"organization_id": fixture.clinic.other}, "23514"),
        ({"attachment_id": uuid4()}, "P0002"),
    ):
        _denied(
            fixture,
            lambda c, changes=changes: _insert(
                c, "staging_attempts", fields | changes, returning="attempt_id"
            ),
            sqlstate,
        )
    with fixture.clinic.migration.begin() as connection:
        attempt = _stage_chunk(connection, fields)
        duplicate = _stage_chunk(connection, fields | {"idempotency_key": uuid4().hex})
    _denied(
        fixture,
        lambda c: _insert(
            c,
            "staging_attempts",
            fields | {"attempt_id": attempt},
            returning="attempt_id",
        ),
        "23505",
    )
    _denied(
        fixture,
        lambda c: _update(
            c,
            "staging_attempts",
            attempt,
            {"attempt_id": uuid4(), "state": "FAILED"},
            key="attempt_id",
        ),
    )
    _denied(
        fixture,
        lambda c: _insert(
            c,
            "upload_chunks",
            _chunk_fields(attempt, fields) | {"generation": 2},
            returning="attempt_id",
        ),
        "23503",
    )
    _denied(
        fixture,
        lambda c: _insert(
            c,
            "upload_chunks",
            _chunk_fields(attempt, fields) | {"chunk_digest": WHOLE},
            returning="attempt_id",
        ),
        "23503",
    )
    with fixture.clinic.migration.begin() as connection:
        _insert(
            connection,
            "upload_chunks",
            _chunk_fields(attempt, fields),
            returning="attempt_id",
        )
    _denied(
        fixture,
        lambda c: _insert(
            c, "upload_chunks", _chunk_fields(duplicate, fields), returning="attempt_id"
        ),
        "23505",
    )
    with fixture.clinic.migration.begin() as connection:
        last = fields | {
            "chunk_offset": 9,
            "expected_revision": 2,
            "idempotency_key": uuid4().hex,
        }
        final = _stage_chunk(connection, last)
        _insert(
            connection,
            "upload_chunks",
            _chunk_fields(final, last),
            returning="attempt_id",
        )
        assert connection.execute(
            text("""
            SELECT state,revision,generation,committed_offset,assembly_length,assembly_digest
            FROM public.attachments WHERE id=:id
        """),
            {"id": attachment},
        ).one() == ("STAGED", 3, 1, 18, 18, WHOLE)
        assert connection.execute(
            text("""
            SELECT chunk_offset,chunk_digest,attempt_id FROM public.upload_chunks
            WHERE attachment_id=:id ORDER BY chunk_offset
        """),
            {"id": attachment},
        ).all() == [(0, DIGEST, attempt), (9, DIGEST, final)]
        assert connection.execute(
            text("""
            SELECT state,committed_offset,committed_revision FROM public.staging_attempts
            WHERE attempt_id=:id
        """),
            {"id": final},
        ).one() == ("COMMITTED", 18, 3)


def _object_fields(fixture, **owner):
    return {
        "organization_id": fixture.clinic.tenant,
        "patient_id": fixture.patients[fixture.clinic.tenant][0],
        "ciphertext_digest": DIGEST,
        "ciphertext_length": 18,
        "format_version": 1,
        "key_version": "synthetic-v1",
        "nonce": uuid4().bytes[:12],
        "authentication_tag": uuid4().bytes,
        "source_digest": WHOLE,
        "claimant_id": uuid4(),
        "lease_expires_at": datetime.now(UTC) + timedelta(minutes=10),
        **owner,
    }


def _commit_candidate(connection, identity):
    _update(
        connection,
        "private_objects",
        identity,
        {"state": "COMMITTED", "claimant_id": None, "lease_expires_at": None},
    )


def _commit_object(connection, fixture, **owner):
    identity = _insert(connection, "private_objects", _object_fields(fixture, **owner))
    _commit_candidate(connection, identity)
    return identity


def _phase_fields(fixture, **overrides):
    fields = _attempt_fields(fixture, None)
    for key in (
        "attachment_id",
        "chunk_offset",
        "chunk_length",
        "chunk_digest",
        "total_length",
        "whole_digest",
    ):
        del fields[key]
    return fields | overrides


def _finish_attempt(connection, attempt):
    _update(
        connection,
        "staging_attempts",
        attempt,
        {
            "state": "COMMITTED",
            "claimant_id": None,
            "lease_expires_at": None,
        },
        key="attempt_id",
    )


def _publish_attachment(connection, fixture, attachment, *, linkage):
    owner = {
        "owner_kind": "ATTACHMENT",
        "attachment_id": attachment,
        "artifact_kind": "ORIGINAL",
    }
    attempt = None
    claim = {}
    if linkage != "missing":
        fields = _phase_fields(
            fixture,
            attachment_id=attachment,
            operation="attachments.finalize",
            phase="ATTACHMENT_FINALIZE_PREPARE",
            expected_revision=4,
            input_digest=WHOLE,
        )
        attempt = _insert(
            connection, "staging_attempts", fields, returning="attempt_id"
        )
        claim = {key: fields[key] for key in ("claimant_id", "lease_expires_at")}
    identity = _insert(
        connection, "private_objects", _object_fields(fixture, **owner, **claim)
    )
    if attempt:
        _update(
            connection,
            "staging_attempts",
            attempt,
            {
                "state": "STAGED",
                "candidate_digest": DIGEST,
                "candidate_object_id": identity,
            },
            key="attempt_id",
        )
    _commit_candidate(connection, identity)
    _update(
        connection,
        "attachments",
        attachment,
        {
            "state": "CLEAN",
            "revision": 5,
            "private_object_id": identity,
            "finalized_at": datetime.now(UTC),
            "detected_mime": "application/pdf",
            "scan_outcome": "CLEAN",
            "scan_engine": "synthetic",
            "scan_engine_version": "synthetic-v1",
            "scan_source_digest": WHOLE,
        },
    )
    if linkage == "committed":
        _finish_attempt(connection, attempt)
    return identity, attempt


def _preflight(connection, fixture, grant_id, grant, *, expected_revision):
    export = grant["resource_kind"] == "EXPORT"
    resource_key = "export_id" if export else "attachment_id"
    attempt = _insert(
        connection,
        "staging_attempts",
        _phase_fields(
            fixture,
            owner_kind=grant["resource_kind"],
            **{resource_key: grant[resource_key]},
            operation="exports.download" if export else "attachments.download",
            phase="EXPORT_DOWNLOAD_PREFLIGHT"
            if export
            else "ATTACHMENT_DOWNLOAD_PREFLIGHT",
            expected_revision=expected_revision,
            grant_id=grant_id,
            grant_object_id=grant["private_object_id"],
            input_digest=WHOLE,
        ),
        returning="attempt_id",
    )
    _update(
        connection,
        "staging_attempts",
        attempt,
        {
            "state": "STAGED",
            "candidate_digest": DIGEST,
        },
        key="attempt_id",
    )
    return attempt


def _consume_grant(connection, fixture, grant_id, grant, attempt, **audit_changes):
    resource_id = grant.get("attachment_id") or grant["export_id"]
    audit = append_sensitive_audit(
        connection,
        {
            "organization_id": grant["organization_id"],
            "actor_staff_id": grant["actor_id"],
            "actor_role": fixture.clinic.owner.role,
            "action": "DOWNLOAD_GRANT_REDEEMED",
            "correlation_id": uuid4().hex,
            "after_state": {
                "grant_id": str(grant_id),
                "patient_id": str(grant["patient_id"]),
                "attempt_id": str(attempt),
                "resource_id": str(resource_id),
                "private_object_id": str(grant["private_object_id"]),
                **audit_changes,
            },
        },
    )
    _update(
        connection,
        "download_grants",
        grant_id,
        {
            "state": "CONSUMED",
            "consumed_at": datetime.now(UTC),
            "redemption_audit_id": audit,
        },
    )
    return audit


def _grant_fields(fixture, **target):
    actor = fixture.clinic.owner
    now = datetime.now(UTC)
    return {
        "organization_id": fixture.clinic.tenant,
        "patient_id": fixture.patients[fixture.clinic.tenant][0],
        "bearer_digest": sha256(uuid4().bytes).hexdigest(),
        "actor_id": UUID(actor.staff_id),
        "session_id": actor.session_id,
        "security_revision": int(actor.security_revision),
        "issued_at": now,
        "expires_at": now + timedelta(minutes=5),
        **target,
    }


def test_clean_attachment_requires_committed_object_and_grant_evidence(file_clinic):
    fixture = file_clinic
    attachment = _upload_start(fixture)
    _upload_complete(fixture, attachment)
    owner = {
        "owner_kind": "ATTACHMENT",
        "attachment_id": attachment,
        "artifact_kind": "ORIGINAL",
    }
    for changes in (
        {"generation": 2},
        {"attachment_id": uuid4()},
        {"artifact_kind": "RECORD"},
    ):
        _denied(
            fixture,
            lambda c, changes=changes: _insert(
                c, "private_objects", _object_fields(fixture, **(owner | changes))
            ),
        )
    _denied(fixture, lambda c: _commit_object(c, fixture, **owner))
    _denied(
        fixture,
        lambda c: _update(
            c, "attachments", attachment, {"state": "CLEAN", "revision": 5}
        ),
    )
    for linkage in ("missing", "staged"):
        _denied(
            fixture,
            lambda c, linkage=linkage: _publish_attachment(
                c, fixture, attachment, linkage=linkage
            ),
        )
    with fixture.clinic.migration.begin() as connection:
        identity, finalize_attempt = _publish_attachment(
            connection, fixture, attachment, linkage="committed"
        )
        assert connection.execute(
            text("""
            SELECT state,candidate_object_id,input_digest,candidate_digest,claimant_id,lease_expires_at
            FROM public.staging_attempts WHERE attempt_id=:id
        """),
            {"id": finalize_attempt},
        ).one() == ("COMMITTED", identity, WHOLE, DIGEST, None, None)
    other_attachment = _upload_start(fixture)
    _upload_complete(fixture, other_attachment)
    before = _snapshot(fixture)
    with (
        pytest.raises(DBAPIError) as rejected,
        fixture.clinic.migration.begin() as connection,
    ):
        _update(
            connection,
            "attachments",
            other_attachment,
            {
                "state": "CLEAN",
                "revision": 5,
                "private_object_id": identity,
                "finalized_at": datetime.now(UTC),
                "detected_mime": "application/pdf",
                "scan_outcome": "CLEAN",
                "scan_engine": "synthetic",
                "scan_engine_version": "synthetic-v1",
                "scan_source_digest": WHOLE,
            },
        )
    assert rejected.value.orig.sqlstate == "23503"
    assert rejected.value.orig.diag.constraint_name == "attachment_committed_object_fk"
    assert _snapshot(fixture) == before
    grant = _grant_fields(
        fixture,
        resource_kind="ATTACHMENT",
        attachment_id=attachment,
        private_object_id=identity,
    )
    _denied(
        fixture,
        lambda c: _insert(c, "download_grants", grant | {"private_object_id": uuid4()}),
        "23503",
    )
    _denied(
        fixture,
        lambda c: _insert(
            c, "download_grants", grant | {"session_id": "wrong-session"}
        ),
    )
    with fixture.clinic.migration.begin() as connection:
        grant_id = _insert(connection, "download_grants", grant)
    _denied(
        fixture,
        lambda c: _update(c, "download_grants", grant_id, {"state": "CONSUMED"}),
    )
    _denied(
        fixture,
        lambda c: _update(
            c, "attachments", attachment, {"state": "FAILED", "revision": 6}
        ),
    )
    with fixture.clinic.migration.connect() as connection:
        assert connection.execute(
            text("""
            SELECT a.state,a.revision,o.state,g.state,g.bearer_digest
            FROM public.attachments a JOIN public.private_objects o ON o.id=a.private_object_id
            JOIN public.download_grants g ON g.attachment_id=a.id WHERE a.id=:id
        """),
            {"id": attachment},
        ).one() == ("CLEAN", 5, "COMMITTED", "ISSUED", grant["bearer_digest"])
    _denied(fixture, lambda c: _consume_grant(c, fixture, grant_id, grant, uuid4()))
    with fixture.clinic.migration.begin() as connection:
        first = _preflight(connection, fixture, grant_id, grant, expected_revision=5)
        duplicate = _preflight(
            connection, fixture, grant_id, grant, expected_revision=5
        )
    _denied(
        fixture,
        lambda c: _consume_grant(
            c, fixture, grant_id, grant, first, private_object_id=str(uuid4())
        ),
    )
    _denied(fixture, lambda c: _consume_grant(c, fixture, grant_id, grant, first))
    with fixture.clinic.migration.begin() as connection:
        audit = _consume_grant(connection, fixture, grant_id, grant, first)
        _finish_attempt(connection, first)
    _denied(fixture, lambda c: _finish_attempt(c, duplicate))
    _denied(
        fixture, lambda c: _update(c, "download_grants", grant_id, {"state": "ISSUED"})
    )
    with fixture.clinic.migration.connect() as connection:
        assert connection.execute(
            text(
                "SELECT state,redemption_audit_id FROM public.download_grants WHERE id=:id"
            ),
            {"id": grant_id},
        ).one() == ("CONSUMED", audit)
        assert connection.execute(
            text("""
            SELECT attempt_id,state,grant_id,grant_object_id FROM public.staging_attempts
            WHERE grant_id=:id AND state='COMMITTED'
        """),
            {"id": grant_id},
        ).all() == [(first, "COMMITTED", grant_id, identity)]


def _export_fields(fixture):
    clinic = fixture.clinic
    return {
        "organization_id": clinic.tenant,
        "patient_id": fixture.patients[clinic.tenant][0],
        "creator_id": UUID(clinic.owner.staff_id),
        "creator_role": clinic.owner.role,
        "format": "pdf",
        "schema_version": "synthetic-v1",
        "purpose": "synthetic purpose",
        "recipient_reference": "synthetic recipient",
        "verification_method": "synthetic verification",
        "verification_outcome": "VERIFIED",
        "verifier_id": UUID(clinic.owner.staff_id),
        "verified_at": datetime.now(UTC),
        "operation": "exports.create",
        "idempotency_key": uuid4().hex,
        "request_digest": DIGEST,
    }


def _reserve_export_attempt(connection, fixture, export_id, fields):
    attempt_fields = _phase_fields(
        fixture,
        owner_kind="EXPORT",
        export_id=export_id,
        operation=fields["operation"],
        phase="EXPORT_EXTRACT",
        expected_revision=0,
        idempotency_key=fields["idempotency_key"],
        request_digest=fields["request_digest"],
    )
    attempt = _insert(
        connection, "staging_attempts", attempt_fields, returning="attempt_id"
    )
    return attempt, {
        key: attempt_fields[key] for key in ("claimant_id", "lease_expires_at")
    }


def _stage_export(connection, fixture, export_id, fields):
    attempt, claim = _reserve_export_attempt(connection, fixture, export_id, fields)
    _update(
        connection,
        "patient_exports",
        export_id,
        {
            "revision": 1,
            "as_of": datetime.now(UTC),
            "snapshot_digest": DIGEST,
        },
    )
    objects = {
        kind: _insert(
            connection,
            "private_objects",
            _object_fields(
                fixture,
                owner_kind="EXPORT",
                export_id=export_id,
                artifact_kind=kind,
                **claim,
            ),
        )
        for kind in ("RECORD", "MANIFEST")
    }
    _update(
        connection,
        "staging_attempts",
        attempt,
        {
            "state": "STAGED",
            "snapshot_digest": DIGEST,
            "candidate_digest": DIGEST,
            "candidate_object_id": objects["RECORD"],
            "manifest_object_id": objects["MANIFEST"],
        },
        key="attempt_id",
    )
    return attempt, objects


def _publish_export(
    connection, fixture, export_id, fields, kinds, *, linkage="committed"
):
    attempt, objects = _stage_export(connection, fixture, export_id, fields)
    artifacts = []
    for kind in kinds:
        object_id = objects[kind]
        _commit_candidate(connection, object_id)
        artifact = _insert(
            connection,
            "export_artifacts",
            {
                "organization_id": fields["organization_id"],
                "patient_id": fields["patient_id"],
                "export_id": export_id,
                "kind": kind,
                "private_object_id": object_id,
                "content_type": "application/pdf"
                if kind == "RECORD"
                else "application/json",
                "content_digest": WHOLE,
                "byte_length": 18,
            },
        )
        artifacts.append((artifact, object_id))
    audit = append_sensitive_audit(
        connection,
        {
            "organization_id": fields["organization_id"],
            "actor_staff_id": fields["creator_id"],
            "actor_role": fields["creator_role"],
            "action": "PATIENT_EXPORT_READY",
            "correlation_id": uuid4().hex,
            "after_state": {
                "patient_id": str(fields["patient_id"]),
                "export_id": str(export_id),
                **{
                    key: fields[key]
                    for key in (
                        "purpose",
                        "recipient_reference",
                        "verification_method",
                        "verification_outcome",
                    )
                },
            },
        },
    )
    receipt = insert_tenant_receipt(
        connection,
        Receipt(
            actor_id=fields["creator_id"],
            operation=fields["operation"],
            idempotency_key=fields["idempotency_key"],
            request_digest=DIGEST,
            result_projection={"export_id": str(export_id)},
            result_revision=2,
            organization_id=fields["organization_id"],
            staff_id=fields["creator_id"],
        ),
    )
    _update(
        connection,
        "patient_exports",
        export_id,
        {
            "state": "READY",
            "revision": 2,
            "success_audit_id": audit,
            "receipt_id": receipt,
        },
    )
    if linkage == "committed":
        _finish_attempt(connection, attempt)
    return artifacts, audit, receipt, attempt


def _mismatched_artifact(connection, fixture, target, fields):
    other_fields = fields | {"idempotency_key": uuid4().hex}
    owner = _insert(connection, "patient_exports", other_fields)
    _, objects = _stage_export(connection, fixture, owner, other_fields)
    object_id = objects["RECORD"]
    _commit_candidate(connection, object_id)
    _insert(
        connection,
        "export_artifacts",
        {
            "organization_id": fields["organization_id"],
            "patient_id": fields["patient_id"],
            "export_id": target,
            "kind": "RECORD",
            "private_object_id": object_id,
            "content_type": "application/pdf",
            "content_digest": WHOLE,
            "byte_length": 18,
        },
    )


def test_export_atomic_ready_artifacts_handoff_and_immutable_evidence(file_clinic):
    fixture = file_clinic
    fields = _export_fields(fixture)
    with fixture.clinic.migration.begin() as connection:
        export_id = _insert(connection, "patient_exports", fields)
    _denied(fixture, lambda c: _insert(c, "patient_exports", fields), "23505")
    other_fields = fields | {"idempotency_key": uuid4().hex}
    with fixture.clinic.migration.begin() as connection:
        other_export = _insert(connection, "patient_exports", other_fields)
    _denied(
        fixture, lambda c: _publish_export(c, fixture, export_id, fields, ("RECORD",))
    )
    _denied(
        fixture,
        lambda c: _publish_export(
            c, fixture, export_id, fields, ("RECORD", "MANIFEST"), linkage="staged"
        ),
    )
    with fixture.clinic.migration.begin() as connection:
        artifacts, audit, receipt, extraction = _publish_export(
            connection=connection,
            fixture=fixture,
            export_id=export_id,
            fields=fields,
            kinds=("RECORD", "MANIFEST"),
        )
        assert connection.execute(
            text("""
            SELECT state,snapshot_digest,candidate_object_id,manifest_object_id,claimant_id,lease_expires_at
            FROM public.staging_attempts WHERE attempt_id=:id
        """),
            {"id": extraction},
        ).one() == ("COMMITTED", DIGEST, artifacts[0][1], artifacts[1][1], None, None)
    for table, identity in (
        ("sensitive_audit", audit),
        ("idempotency_receipts", receipt),
        ("export_artifacts", artifacts[0][0]),
    ):
        _denied(
            fixture,
            lambda c, table=table, identity=identity: c.execute(
                text(f"DELETE FROM public.{table} WHERE id=:id"), {"id": identity}
            ),
        )
    artifact, object_id = artifacts[0]
    _denied(
        fixture,
        lambda c: _mismatched_artifact(c, fixture, other_export, fields),
        "23503",
    )
    grant = _grant_fields(
        fixture,
        resource_kind="EXPORT",
        export_id=export_id,
        artifact_id=artifact,
        artifact_kind="RECORD",
        private_object_id=object_id,
        handoff_recipient_reference=fields["recipient_reference"],
        handoff_method="synthetic handoff",
        handoff_outcome="VERIFIED",
        handoff_verifier_id=fields["creator_id"],
        handoff_verified_at=datetime.now(UTC),
    )
    grant["issued_at"] = grant["handoff_verified_at"]
    for changes, sqlstate in (
        ({"handoff_recipient_reference": "wrong"}, "23514"),
        ({"artifact_kind": "MANIFEST"}, "23503"),
        ({"private_object_id": artifacts[1][1]}, "23503"),
        ({"handoff_outcome": "FAILED"}, "23514"),
    ):
        _denied(
            fixture,
            lambda c, changes=changes: _insert(c, "download_grants", grant | changes),
            sqlstate,
        )
    with fixture.clinic.migration.begin() as connection:
        grant_id = _insert(connection, "download_grants", grant)
        manifest_grant = _insert(
            connection,
            "download_grants",
            grant
            | {
                "bearer_digest": sha256(uuid4().bytes).hexdigest(),
                "artifact_kind": "MANIFEST",
                "artifact_id": artifacts[1][0],
                "private_object_id": artifacts[1][1],
            },
        )
        assert manifest_grant != grant_id
        assert connection.execute(
            text("""
            SELECT state,revision,success_audit_id,receipt_id FROM public.patient_exports WHERE id=:id
        """),
            {"id": export_id},
        ).one() == ("READY", 2, audit, receipt)
        assert connection.execute(
            text("""
            SELECT state,artifact_id,private_object_id FROM public.download_grants WHERE id=:id
        """),
            {"id": grant_id},
        ).one() == ("ISSUED", artifact, object_id)
    with fixture.clinic.migration.begin() as connection:
        unresolved, _ = _reserve_export_attempt(
            connection, fixture, other_export, other_fields
        )
        _update(
            connection,
            "staging_attempts",
            unresolved,
            {
                "state": "FAILED",
                "claimant_id": None,
                "lease_expires_at": None,
            },
            key="attempt_id",
        )
        _update(
            connection,
            "patient_exports",
            other_export,
            {"state": "FAILED", "revision": 1},
        )
    retry = {"state": "PREPARING", "revision": 2, "generation": 2}
    _denied(fixture, lambda c: _update(c, "patient_exports", other_export, retry))
    with fixture.clinic.migration.begin() as connection:
        _update(
            connection,
            "staging_attempts",
            unresolved,
            {
                "state": "CLEANUP_CLAIMED",
                "claimant_id": uuid4(),
                "lease_expires_at": datetime.now(UTC) + timedelta(minutes=10),
            },
            key="attempt_id",
        )
        _update(
            connection,
            "staging_attempts",
            unresolved,
            {
                "state": "DISPOSED",
                "claimant_id": None,
                "lease_expires_at": None,
            },
            key="attempt_id",
        )
        _update(connection, "patient_exports", other_export, retry)
        assert connection.execute(
            text(
                "SELECT state,revision,generation FROM public.patient_exports WHERE id=:id"
            ),
            {"id": other_export},
        ).one() == ("PREPARING", 2, 2)


def _assert_closed(connection, *, api):
    # B-21 grants raw SQL capabilities only to the API; RLS still denies
    # all file rows under absent or unrelated signed authority.
    table_grants = (
        {
            "attachments": {"SELECT"},
            "private_objects": {"SELECT", "INSERT"},
            "staging_attempts": {"SELECT", "INSERT"},
            "upload_chunks": {"SELECT", "INSERT"},
            "download_grants": {"SELECT", "INSERT"},
            "patient_exports": {"SELECT", "INSERT"},
            "export_artifacts": {"SELECT", "INSERT"},
        }
        if api
        else {}
    )
    column_grants = (
        {
            ("attachments", "INSERT"): {
                "id",
                "organization_id",
                "patient_id",
                "visit_id",
                "attachment_class",
                "uploader_id",
                "uploader_role",
                "original_filename",
                "declared_mime",
                "extension",
                "reserved_bytes",
            },
            ("attachments", "UPDATE"): {
                "state",
                "revision",
                "total_length",
                "whole_digest",
                "committed_offset",
                "assembly_length",
                "assembly_digest",
                "byte_length",
                "source_digest",
                "detected_mime",
                "scan_outcome",
                "scan_engine",
                "scan_engine_version",
                "scan_source_digest",
                "private_object_id",
                "finalized_at",
                "failure_category",
            },
            ("staging_attempts", "UPDATE"): {
                "state",
                "claimant_id",
                "lease_expires_at",
                "candidate_digest",
                "candidate_object_id",
                "committed_offset",
                "committed_revision",
                "assembly_length",
                "assembly_digest",
                "assembly_outcome",
                "snapshot_digest",
                "manifest_object_id",
            },
            ("patient_exports", "UPDATE"): {
                "as_of",
                "snapshot_digest",
                "state",
                "revision",
                "generation",
                "claimant_id",
                "lease_expires_at",
                "success_audit_id",
                "receipt_id",
            },
            ("private_objects", "UPDATE"): {"state", "claimant_id", "lease_expires_at"},
            ("download_grants", "UPDATE"): {
                "state",
                "consumed_at",
                "redemption_audit_id",
            },
        }
        if api
        else {}
    )
    tables = [*TABLES, "b21_cleanup_claims"]
    actual = set(
        connection.execute(
            text("""
            SELECT c.relname,p.privilege FROM pg_class c
            CROSS JOIN (VALUES ('SELECT'),('INSERT'),('UPDATE'),('DELETE'),
                ('TRUNCATE'),('REFERENCES'),('TRIGGER')) p(privilege)
            WHERE c.relnamespace='public'::regnamespace AND c.relname=ANY(:tables)
              AND has_table_privilege(current_user,c.oid,p.privilege)
        """),
            {"tables": tables},
        ).all()
    )
    assert actual == {
        (table, privilege)
        for table, privileges in table_grants.items()
        for privilege in privileges
    }
    for table, column, privilege, granted in connection.execute(
        text("""
            SELECT c.relname,a.attname,p.privilege,
                   has_column_privilege(current_user,c.oid,a.attnum,p.privilege)
            FROM pg_class c JOIN pg_attribute a ON a.attrelid=c.oid
            CROSS JOIN (VALUES ('SELECT'),('INSERT'),('UPDATE'),('REFERENCES')) p(privilege)
            WHERE c.relnamespace='public'::regnamespace AND c.relname=ANY(:tables)
              AND a.attnum>0 AND NOT a.attisdropped
        """),
        {"tables": tables},
    ):
        assert granted == (
            privilege in table_grants.get(table, set())
            or column in column_grants.get((table, privilege), set())
        ), (table, column, privilege)
    for table in tables:
        statement = text(f"SELECT * FROM public.{table}")
        if table in table_grants:
            assert connection.execute(statement).all() == []
        else:
            with pytest.raises(DBAPIError) as denied, connection.begin_nested():
                connection.execute(statement)
            assert denied.value.orig.sqlstate == "42501"
    for table in (
        "attachments",
        "staging_attempts",
        "private_objects",
        "download_grants",
        "patient_exports",
    ):
        statement = text(f"UPDATE public.{table} SET state=state")
        if (table, "UPDATE") in column_grants:
            assert connection.execute(statement).rowcount == 0
        else:
            with pytest.raises(DBAPIError) as denied, connection.begin_nested():
                connection.execute(statement)
            assert denied.value.orig.sqlstate == "42501"
    # No phase may change immutable ownership or delete evidence.
    for statement in (
        "UPDATE public.attachments SET uploader_id=uploader_id",
        "UPDATE public.upload_chunks SET chunk_offset=chunk_offset",
        "DELETE FROM public.attachments",
    ):
        with pytest.raises(DBAPIError) as denied, connection.begin_nested():
            connection.execute(text(statement))
        assert denied.value.orig.sqlstate == "42501"
    worker = connection.scalar(text("SELECT session_user")) == "carepulse_worker"
    for signature in (
        "f01_b21_cleanup_claim(uuid,text,uuid,bigint,uuid,timestamptz,timestamptz)",
        "f01_b21_cleanup_finish(uuid,text,uuid,bigint,uuid)",
        "f01_b21_preflight_cleanup_claim(uuid,uuid,bigint,uuid,uuid,timestamptz)",
        "f01_b21_preflight_cleanup_finish(uuid,uuid,bigint,uuid,uuid)",
        "f01_b22_preflight_cleanup_claim(uuid,uuid,bigint,uuid,uuid,timestamptz)",
        "f01_b22_preflight_cleanup_finish(uuid,uuid,bigint,uuid,uuid)",
    ):
        assert (
            connection.scalar(
                text(
                    "SELECT has_function_privilege(current_user,:signature,'EXECUTE')"
                ),
                {"signature": f"public.{signature}"},
            )
            is worker
        )
    assert not connection.scalar(
        text("""
        SELECT has_function_privilege(current_user,
            'public.b21_lock_cleanup_owner(uuid,text,uuid,bigint)','EXECUTE')
    """)
    )
    for function in PROJECTIONS:
        if api:
            assert (
                connection.execute(text(f"SELECT * FROM public.{function}()")).all()
                == []
            )
        else:
            with pytest.raises(DBAPIError) as denied, connection.begin_nested():
                connection.execute(text(f"SELECT * FROM public.{function}()"))
            assert denied.value.orig.sqlstate == "42501"


def test_actual_roles_and_current_signed_purposes_cannot_reach_file_metadata(
    file_clinic, role_engine
):
    fixture = file_clinic
    clinic = fixture.clinic
    attachment = _attachment(fixture)
    for state in ("FAILED", "REJECTED"):
        nonclean = _attachment(fixture)
        with clinic.migration.begin() as connection:
            _update(
                connection, "attachments", nonclean, {"state": state, "revision": 1}
            )
    quarantined = _upload_start(fixture)
    _upload_complete(fixture, quarantined)
    with clinic.migration.begin() as connection:
        _update(
            connection,
            "attachments",
            quarantined,
            {"state": "QUARANTINED", "revision": 5},
        )
    _attachment(
        fixture,
        organization_id=clinic.other,
        patient_id=fixture.patients[clinic.other][0],
        uploader_id=UUID(fixture.foreign.staff_id),
    )
    before = _snapshot(fixture)
    with clinic.migration.connect() as connection:
        assert (
            connection.scalar(
                text(
                    "SELECT rolcanlogin FROM pg_roles WHERE rolname='carepulse_runtime'"
                )
            )
            is False
        )
    legacy = role_engine("carepulse_runtime")
    try:
        with pytest.raises(OperationalError) as denied, legacy.connect():
            pytest.fail("Retired runtime login unexpectedly succeeded")
        if denied.value.orig.sqlstate is not None:
            assert denied.value.orig.sqlstate == "28000"
        else:
            assert 'role "carepulse_runtime" is not permitted to log in' in str(
                denied.value.orig
            )
    finally:
        legacy.dispose()
    for role in (
        "carepulse_api",
        "carepulse_web",
        "carepulse_worker",
        "carepulse_gate",
        "carepulse_sender",
        "carepulse_operator",
        "carepulse_auth",
    ):
        engine = role_engine(role)
        try:
            with engine.begin() as connection:
                assert connection.scalar(text("SELECT session_user")) == role
                _assert_closed(connection, api=role == "carepulse_api")
                statement = text(
                    "UPDATE public.attachments SET state='FAILED' WHERE id=:id"
                )
                if role == "carepulse_api":
                    assert (
                        connection.execute(statement, {"id": attachment}).rowcount == 0
                    )
                else:
                    with pytest.raises(DBAPIError) as denied, connection.begin_nested():
                        connection.execute(statement, {"id": attachment})
                    assert denied.value.orig.sqlstate == "42501"
        finally:
            engine.dispose()
    with clinic.runtime.connect() as connection:
        pid = connection.scalar(text("SELECT pg_backend_pid()"))
    for actor in (clinic.owner, clinic.receptionist, fixture.foreign):
        with signed_test_transaction(
            clinic,
            actor,
            method="GET",
            path=f"/v1/patients/{attachment}",
            purpose="PATIENT_REGISTRY",
        ) as (connection, authorized):
            assert connection.execute(
                text(
                    "SELECT pg_backend_pid(),session_user,public.f01_org(),public.f01_staff()"
                )
            ).one() == (pid, "carepulse_api", actor.organization_id, actor.staff_id)
            assert str(authorized.staff_id) == actor.staff_id
            assert connection.execute(
                text("SELECT purpose,target_id FROM public.f01_context()")
            ).one() == ("PATIENT_REGISTRY", attachment)
            _assert_closed(connection, api=True)
        with clinic.runtime.begin() as connection:
            assert connection.execute(
                text("SELECT pg_backend_pid(),public.f01_org(),public.f01_staff()")
            ).one() == (pid, None, None)
            connection.execute(
                text(
                    "SELECT set_config('app.organization_id',:tenant,true),set_config('app.staff_id',:staff,true)"
                ),
                {"tenant": actor.organization_id, "staff": actor.staff_id},
            )
            _assert_closed(connection, api=True)
    with signed_test_transaction(
        clinic,
        clinic.owner,
        method="GET",
        path=f"/v1/appointments/{attachment}",
        purpose="APPOINTMENT_BOOKING",
    ) as (connection, _):
        assert connection.execute(
            text("SELECT purpose,target_id FROM public.f01_context()")
        ).one() == ("APPOINTMENT_BOOKING", attachment)
        _assert_closed(connection, api=True)
    assert _snapshot(fixture) == before


def test_class_and_role_helpers_use_actual_signed_staff_and_fixed_semantics(
    file_clinic,
):
    clinic = file_clinic.clinic
    policy = replace(
        clinic.config.policy.file_policy,
        allowed_classes=(*CLASSES, "synthetic-unmapped"),
    )
    visit = file_clinic.visits[clinic.tenant][0]
    with signed_test_transaction(
        clinic,
        clinic.receptionist,
        method="GET",
        path="/v1/patients",
        purpose="PATIENT_REGISTRY",
    ) as (connection, ordinary):
        assert ordinary.role == "RECEPTIONIST" and not ordinary.operational_manager
        _class_matrix(ordinary, policy, visit)
        _assert_closed(connection, api=True)
    _owner_changes_manager(clinic, True, 0)
    manager_envelope = _fresh_receptionist_session(clinic, 1)
    for envelope, expected_manager in ((clinic.owner, False), (manager_envelope, True)):
        with signed_test_transaction(
            clinic,
            envelope,
            method="GET",
            path="/v1/patients",
            purpose="PATIENT_REGISTRY",
        ) as (connection, actor):
            if actor.role == "RECEPTIONIST":
                assert actor.operational_manager is expected_manager
            _class_matrix(actor, policy, visit)
            _assert_closed(connection, api=True)


def _class_matrix(actor, policy, visit):
    doctor = actor.role == "DOCTOR_OWNER"
    assert can_export_patient(actor)
    for category in CLASSES:
        assert can_attach(actor, policy, category, visit)
        assert can_attach(actor, policy, category, None) == category.startswith(
            "preliminary-"
        )
        assert not can_attach(
            actor, replace(policy, allowed_classes=()), category, visit
        )
        assert can_read_original(actor, category, "CLEAN") == (
            doctor or category == "preliminary-report"
        )
        for state in (
            "INITIATED",
            "UPLOADING",
            "STAGED",
            "SCANNING",
            "REJECTED",
            "QUARANTINED",
            "FAILED",
            "CLEANUP_CLAIMED",
            "DISPOSED",
        ):
            assert not can_read_original(actor, category, state)
            assert can_read_attachment_metadata(actor, category, state, actor.staff_id)
            assert (
                can_read_attachment_metadata(actor, category, state, uuid4()) == doctor
            )
    assert not can_attach(actor, policy, "synthetic-unmapped", visit)
    assert not can_read_original(actor, "synthetic-unmapped", "CLEAN")
