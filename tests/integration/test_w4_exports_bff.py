"""T032 real signed browser export, private ciphertext and in-memory document QA."""

import csv
import io
import json
import secrets
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import pytest
from carepulse.config import _load_policy, file_policy_digest
from carepulse.files.crypto import (
    ObjectIdentity,
    decrypt_object,
    open_stage,
    unpack_encrypted,
)
from carepulse.provisioning.operators import authenticate_operator
from psycopg.rows import dict_row
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_patients import PATIENT, browser_request
from test_patients import invited_patients as invited_patients  # noqa: PLC0414
from test_sessions import _database
from test_w3_visit_bff import _admitted_visit
from test_w4_files_bff import (
    MAX_FILE,
    ROOT,
    _denied,
    _digest,
    _finalize,
    _http,
    _init,
    _json_public,
    _keyring,
    _private,
    _private_bytes,
    _projection,
    _public,
    _temporary_policy,
    _upload,
)

_RECIPIENT = "Synthetic recipient"
_VERIFIED = {"method": "synthetic identity and authority check", "outcome": "VERIFIED"}
_CREATE = {
    "purpose": "Synthetic full record handoff",
    "recipient": _RECIPIENT,
    "verification": _VERIFIED,
}
_COLUMNS = (
    "schema_version",
    "as_of",
    "patient_id",
    "section",
    "record_index",
    "record_id",
    "field",
    "value_type",
    "value",
)
_FORMULAS = {
    "preliminary_medical_history": '\u200b \t=HYPERLINK("synthetic","x")',
    "chronic_illnesses": "\u00a0+1",
    "drug_allergies": "\u2007\r\n-1",
    "food_allergies": "\u202f\uff1d1+1",
    "prior_examination_notes": "\ufeff@synthetic",
}
_MULTILINE = 'Synthetic Arabic: ألم, "quoted"\r\nsecond line\nthird'
_LONG = "\n".join(
    f"ENTRY {number:03} | المريض يعاني من الصداع (BP 120/80) والدواء 123.45 في 2026-11-29. END {number:03}"
    for number in range(1, 81)
)
_ORIGINAL = b"synthetic clinical original must never be in export artifacts"
_DECIMAL_COLUMNS = {
    "declared_age",
    "base_egp",
    "discount_value",
    "net_egp",
    "creation_standard_base_egp",
}

# Independent SQL oracle: explicit source columns, parent scope and stable ordering.
# Do not import the production renderer dictionary or call the snapshot function.
_SOURCE = {
    "patient": (
        "patients",
        "id name_parts phone_raw phone_normalized date_of_birth declared_age age_reference_date preliminary_medical_history chronic_illnesses drug_allergies food_allergies prior_examination_notes preliminary_test_information archived archived_at demographic_revision lifecycle_revision created_at updated_at",
        "id",
        "id",
    ),
    "appointments": (
        "appointments",
        "id patient_id doctor_staff_id service_date status service_type classification lane booking_mode starts_at ends_at current_assignment_id current_number revision created_at updated_at",
        "patient_id",
        "service_date,id",
    ),
    "appointment_history": (
        "appointment_history",
        "id appointment_id appointment_revision action old_status new_status old_service_date new_service_date old_number new_number actor_staff_id actor_role occurred_at reason price_snapshot_appointment_id replacement_appointment_id",
        "appointment_id",
        "appointment_id,appointment_revision,id",
    ),
    "appointment_price_snapshots": (
        "appointment_price_snapshots",
        "appointment_id service_type classification base_egp discount_type discount_value discount_percent_text discount_reason is_free net_egp pricing_kind pricing_version creation_standard_base_egp entitlement_provenance created_at",
        "appointment_id",
        "appointment_id",
    ),
    "visits": (
        "visits",
        "id appointment_id patient_id doctor_staff_id service_date admission_history_revision admitted_at clinical_revision examination findings diagnosis medical_notes treatment tests recommendation followup_decision",
        "patient_id",
        "service_date,id",
    ),
    "clinical_revisions": (
        "clinical_revisions",
        "id visit_id revision change_kind old_values new_values actor_staff_id actor_role occurred_at reason",
        "visit_id",
        "visit_id,revision,id",
    ),
    "completion_attestations": (
        "completion_attestations",
        "id appointment_id visit_id completion_history_revision examination_occurred actor_staff_id actor_role completed_at sensitive_audit_id",
        "visit_id",
        "appointment_id,id",
    ),
    "followup_source_state": (
        "followup_source_state",
        "visit_id appointment_id patient_id doctor_staff_id source_revision provenance_state baseline_clinical_revision baseline_decision baseline_actor_staff_id baseline_actor_role decision decision_actor_staff_id decision_actor_role",
        "patient_id",
        "visit_id",
    ),
    "followup_source_decision_events": (
        "followup_source_decision_events",
        "id source_visit_id source_revision clinical_revision policy_version before_decision before_actor_staff_id before_actor_role decision actor_staff_id actor_role reason occurred_at sensitive_audit_id",
        "source_visit_id",
        "source_visit_id,source_revision,id",
    ),
}


def _source_records(tenant, patient):
    records = {}
    with _database(bootstrap=True) as connection:
        connection.execute("SET LOCAL timezone='UTC'")
        for section, (table, fields, scope, order) in _SOURCE.items():
            columns = ", ".join(
                f"{field}::text AS {field}" if field in _DECIMAL_COLUMNS else field
                for field in fields.split()
            )
            predicate = f"{scope}=%s"
            if scope not in {"id", "patient_id"}:
                parent = "appointments" if scope == "appointment_id" else "visits"
                predicate = f"{scope} IN (SELECT id FROM public.{parent} WHERE organization_id=%s AND patient_id=%s)"
            parameters = (
                (tenant, patient)
                if scope in {"id", "patient_id"}
                else (tenant, tenant, patient)
            )
            records[section] = [
                row[0]
                for row in connection.execute(
                    f"SELECT to_jsonb(projected) FROM (SELECT {columns} FROM public.{table} "
                    f"WHERE organization_id=%s AND {predicate} ORDER BY {order}) projected",
                    parameters,
                ).fetchall()
            ]
    return records


def _create(cookie, patient, format_name, key=None):
    reply = _projection(
        _json_public(
            cookie,
            f"/api/patients/{patient}/exports",
            {**_CREATE, "format": format_name},
            key,
        ),
        201,
    )
    assert set(reply) == {
        "export_id",
        "patient_id",
        "generation",
        "revision",
        "as_of",
        "state",
        "record_artifact_id",
        "manifest_artifact_id",
    }
    assert reply["patient_id"] == str(patient) and reply["state"] == "READY"
    assert reply["record_artifact_id"] != reply["manifest_artifact_id"]
    assert datetime.fromisoformat(reply["as_of"]).tzinfo is not None
    return reply


def _grant(cookie, export, artifact, **overrides):
    return _projection(
        _json_public(
            cookie,
            f"/api/exports/{export['export_id']}/download-grants",
            {
                "artifact": artifact,
                "recipient": _RECIPIENT,
                "verification": _VERIFIED,
                **overrides,
            },
        ),
        201,
    )


def _download(cookie, export, artifact, bearer, **headers):
    return _public(
        cookie,
        f"/api/exports/{export['export_id']}/download?artifact={artifact}",
        headers={"X-Download-Grant": bearer, **headers},
    )


def _export_rows(table, export):
    column = "id" if table == "patient_exports" else "export_id"
    order = "attempt_id" if table == "staging_attempts" else "id"
    with (
        _database(bootstrap=True) as connection,
        connection.cursor(row_factory=dict_row) as cursor,
    ):
        cursor.execute(
            f"SELECT * FROM public.{table} WHERE {column}=%s ORDER BY {order}",
            (export["export_id"],),
        )
        return cursor.fetchall()


def _export_effects(export):
    return {
        table: _export_rows(table, export)
        for table in (
            "patient_exports",
            "export_artifacts",
            "private_objects",
            "download_grants",
            "staging_attempts",
        )
    }


def _creation_effects(tenant):
    # Compare complete rows and file contents without printing private values on failure.
    with _database(bootstrap=True) as connection:
        snapshot = {
            table: _digest(
                connection.execute(
                    f"SELECT coalesce(jsonb_agg(to_jsonb(r) ORDER BY to_jsonb(r)::text), '[]'::jsonb)::text "
                    f"FROM public.{table} r WHERE organization_id=%s",
                    (tenant,),
                )
                .fetchone()[0]
                .encode()
            )
            for table in (
                "patients",
                "appointments",
                "appointment_history",
                "appointment_price_snapshots",
                "visits",
                "clinical_revisions",
                "clinical_audit",
                "completion_attestations",
                "followup_source_state",
                "followup_source_decision_events",
                "attachments",
                "upload_chunks",
                "patient_exports",
                "export_artifacts",
                "private_objects",
                "staging_attempts",
                "b21_cleanup_claims",
                "download_grants",
                "sensitive_audit",
                "idempotency_receipts",
                "outbox_events",
            )
        }
    snapshot["storage"] = _digest(
        json.dumps(
            sorted(
                (
                    str(path.relative_to(ROOT)),
                    "symlink"
                    if path.is_symlink()
                    else _digest(path.read_bytes())
                    if path.is_file()
                    else "directory",
                )
                for path in ROOT.rglob("*")
            )
        ).encode()
    )
    return snapshot


def _assert_creation_signatures(export, key, role):
    (record,) = _export_rows("patient_exports", export)
    with _database(bootstrap=True) as connection:
        rows = connection.execute(
            """SELECT purpose,staff_id,session_id,role,nonce FROM f01_private.requests
               WHERE organization_id=%s AND idempotency_key=%s ORDER BY id""",
            (record["organization_id"], key),
        ).fetchall()
    assert [row[0] for row in rows] == [
        "EXPORT_RESERVE",
        "EXPORT_EXTRACT",
        "EXPORT_PUBLISH",
    ]
    assert {row[1] for row in rows} == {record["creator_id"]}
    assert len({row[2] for row in rows}) == 1
    assert {row[3] for row in rows} == {role}
    assert len({row[4] for row in rows}) == 3


def _assert_private(export, kind, payload):
    (record,) = _export_rows("patient_exports", export)
    assert (
        record["state"] == "READY"
        and record["receipt_id"]
        and record["success_audit_id"]
    )
    artifacts = _export_rows("export_artifacts", export)
    objects = _export_rows("private_objects", export)
    assert len(artifacts) == len(objects) == 2
    artifact = next(row for row in artifacts if row["kind"] == kind.upper())
    obj = next(row for row in objects if row["id"] == artifact["private_object_id"])
    assert str(artifact["id"]) == export[f"{kind}_artifact_id"]
    assert artifact["byte_length"] == obj["ciphertext_length"] == len(payload)
    assert artifact["content_digest"] == obj["source_digest"] == _digest(payload)
    assert obj["state"] == "COMMITTED" and obj["relative_locator"] == str(obj["id"])
    blob = _private_bytes(obj["relative_locator"])
    assert payload not in blob
    size = int.from_bytes(blob[:4], "big")
    encrypted = unpack_encrypted(blob[4 + size :], MAX_FILE)
    assert json.loads(open_stage(_keyring(), obj["id"], blob[4 : 4 + size], 256)) == [
        record["snapshot_digest"],
        obj["ciphertext_digest"],
    ]
    assert encrypted.ciphertext_digest == obj["ciphertext_digest"]
    assert encrypted.nonce == bytes(obj["nonce"])
    assert encrypted.authentication_tag == bytes(obj["authentication_tag"])
    identity = ObjectIdentity(
        obj["organization_id"],
        obj["patient_id"],
        obj["id"],
        "EXPORT",
        obj["export_id"],
        obj["artifact_kind"],
        obj["generation"],
        obj["format_version"],
    )
    assert decrypt_object(_keyring(), identity, encrypted) == payload


def _redeem(cookie, export, kind, grant, mime, filename):
    assert (
        grant["artifact"] == kind
        and grant["artifact_id"] == export[f"{kind}_artifact_id"]
    )
    status, headers, payload = _download(cookie, export, kind, grant["bearer"])
    assert status == 200 and payload
    assert headers["Content-Type"] == mime
    assert headers["Content-Disposition"] == f'attachment; filename="{filename}"'
    assert headers["Cache-Control"] == "no-store"
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert int(headers["Content-Length"]) == len(payload)
    _assert_private(export, kind, payload)
    row = next(
        row
        for row in _export_rows("download_grants", export)
        if row["bearer_digest"] == _digest(grant["bearer"].encode("ascii"))
    )
    assert row["state"] == "CONSUMED" and row["redemption_audit_id"]
    assert row["handoff_verifier_id"] == row["actor_id"]
    assert (
        row["handoff_outcome"] == "VERIFIED"
        and row["handoff_recipient_reference"] == _RECIPIENT
    )
    before = _export_effects(export)
    _denied(_download(cookie, export, kind, grant["bearer"]), 404)
    assert _export_effects(export) == before
    return payload


def _decoded_cell(row):
    kind, value = row["value_type"], row["value"]
    if kind == "null":
        assert value == ""
        return None
    if kind == "text-escaped":
        assert value.startswith("'")
        return value[1:]
    if kind in {"json", "boolean", "integer"}:
        return json.loads(value)
    assert kind in {"decimal", "text"}
    return value


def _assert_csv(payload, export, source):
    reader = csv.DictReader(io.StringIO(payload.decode("utf-8"), newline=""))
    assert tuple(reader.fieldnames) == _COLUMNS
    expected = []
    for section, records in source.items():
        fields = _SOURCE[section][1].split()
        for index, record in enumerate(records, 1):
            expected.extend(
                (section, str(index), record[fields[0]], field, record[field])
                for field in fields
            )
    rows = list(reader)
    assert len(rows) == len(expected)
    for row, (section, index, record_id, field, value) in zip(
        rows, expected, strict=True
    ):
        assert row["schema_version"] == "1"
        assert row["patient_id"] == export["patient_id"]
        assert datetime.fromisoformat(row["as_of"]) == datetime.fromisoformat(
            export["as_of"]
        )
        assert (
            row["section"],
            row["record_index"],
            row["record_id"],
            row["field"],
        ) == (section, index, record_id, field)
        assert _decoded_cell(row) == value
        if field in _DECIMAL_COLUMNS and value is not None:
            assert row["value_type"] == "decimal" and row["value"] == value
        elif value is None:
            assert row["value_type"] == "null"
        elif type(value) is bool:
            assert row["value_type"] == "boolean"
        elif type(value) is int:
            assert row["value_type"] == "integer"
        elif isinstance(value, (dict, list)):
            assert row["value_type"] == "json"
        else:
            assert row["value_type"] in {"text", "text-escaped"}
        if section == "patient" and field in _FORMULAS:
            assert value == _FORMULAS[field] and row["value_type"] == "text-escaped"
            assert row["value"] == "'" + value
    assert _ORIGINAL not in payload and b"MANIFEST" not in payload


def _clinical_source(sessions):
    admitted = _admitted_visit(sessions)
    visit = admitted["visit_id"]
    with _database() as connection:
        (patient,) = connection.execute(
            "SELECT patient_id FROM public.visits WHERE id=%s", (visit,)
        ).fetchone()
    patient = str(patient)
    path = f"/api/patients/{patient}"
    status, current = browser_request(sessions.receptionist, path)
    assert status == 200
    status, _ = browser_request(
        sessions.receptionist,
        path,
        method="PATCH",
        key=str(uuid4()),
        body={
            "expected_demographic_revision": current["revision"],
            "name_parts": ["أحمد", "Synthetic", "Patient"],
            "date_of_birth": None,
            "declared_age": "26.500",
            "age_reference_date": "2020-11-29",
            "phone_raw": "+201234567890",
            **_FORMULAS,
            "preliminary_test_information": _MULTILINE,
        },
    )
    assert status == 200
    path = f"/api/visits/{visit}"
    status, initial = browser_request(sessions.owner, path)
    assert status == 200
    status, first = browser_request(
        sessions.owner,
        path,
        method="PATCH",
        key=str(uuid4()),
        body={
            "expected_visit_revision": initial["revision"],
            "diagnosis": "Synthetic initial diagnosis",
            "medical_notes": _LONG,
            "recommendation": "",
        },
    )
    assert status == 200
    status, corrected = browser_request(
        sessions.owner,
        path,
        method="PATCH",
        key=str(uuid4()),
        body={
            "expected_visit_revision": first["revision"],
            "diagnosis": "Synthetic corrected diagnosis — تشخيص تجريبي",
            "findings": _MULTILINE,
            "treatment": "Medication 123.45 mg",
            "tests": '<img src="https://invalid.example/never-fetch"> & END-OF-PDF-RECORD',
        },
    )
    assert status == 200
    attachment = _init(
        sessions.owner,
        patient,
        len(_ORIGINAL),
        **{"class": "clinical-report", "visit_id": visit},
    )
    staged = _projection(_upload(sessions.owner, attachment, _ORIGINAL), 200)
    _projection(_finalize(sessions.owner, staged), 200)
    status, ordinary = browser_request(sessions.receptionist, path)
    assert (
        status == 200
        and "diagnosis" not in ordinary["data"]
        and "medical_notes" not in ordinary["data"]
    )
    status, completed = browser_request(
        sessions.receptionist,
        path + "/complete",
        method="POST",
        key=str(uuid4()),
        body={
            "examination_occurred": True,
            "expected_appointment_revision": ordinary["data"]["appointment_revision"],
            "expected_visit_revision": ordinary["revision"],
        },
    )
    assert status == 200 and completed["data"]["status"] == "Completed"
    status, pricing = browser_request(sessions.owner, "/api/settings/pricing")
    assert status == 200
    status, _ = browser_request(
        sessions.receptionist,
        path,
        method="PATCH",
        key=str(uuid4()),
        body={
            "followup_decision": {
                "kind": "OPTED_OUT",
                "reason": "Synthetic operational reason",
            },
            "expected_visit_revision": corrected["revision"],
            "expected_source_decision_revision": 0,
            "expected_followup_revision": pricing["data"]["followup_revision"],
        },
    )
    assert status == 200
    return patient, attachment["attachment_id"]


def _manifest_source(tenant, patient, export):
    with _database(bootstrap=True) as connection:
        connection.execute("SET LOCAL timezone='UTC'")
        (attachments,) = connection.execute(
            """SELECT coalesce(jsonb_agg(jsonb_build_object(
                'attachment_id',id,'class',attachment_class,'visit_id',visit_id,
                'created_at',created_at,'state',state,'scan_outcome',scan_outcome,
                'scan_available',state='CLEAN','independent_access_required',true,
                'original_read_scope',CASE WHEN attachment_class='preliminary-report'
                   THEN 'DOCTOR_OR_RECEPTIONIST' ELSE 'DOCTOR_ONLY' END
            ) ORDER BY created_at,id),'[]'::jsonb) FROM public.attachments
            WHERE organization_id=%s AND patient_id=%s""",
            (tenant, patient),
        ).fetchone()
    return {
        "schema_version": "1",
        "patient_id": str(patient),
        "as_of": export["as_of"],
        "attachments": attachments,
    }


def _assert_manifest(payload, expected):
    document = json.loads(payload)
    assert datetime.fromisoformat(document["as_of"]) == datetime.fromisoformat(
        expected["as_of"]
    )
    assert {**document, "as_of": expected["as_of"]} == expected
    assert _ORIGINAL not in payload


def test_receptionist_csv_exact_source_and_independent_manifest(invited_patients):
    sessions = invited_patients
    patient, attachment = _clinical_source(sessions)
    source = _source_records(sessions.clinic, patient)
    assert all(source.values())
    assert len(source["clinical_revisions"]) >= 2
    assert source["visits"][0]["medical_notes"] == _LONG
    assert source["patient"][0]["declared_age"] == "26.500"
    assert source["appointment_price_snapshots"][0]["base_egp"] == "100.00"
    visit = source["visits"][0]["id"]
    visit_path = f"/api/visits/{visit}"
    search_path = "/api/patients?phone=%2B201234567890"
    ordinary_before = browser_request(sessions.receptionist, visit_path)
    search_before = browser_request(sessions.receptionist, search_path)
    assert ordinary_before[0] == search_before[0] == 200
    assert patient in {item["id"] for item in search_before[1]["data"]["items"]}
    key = str(uuid4())
    export = _create(sessions.receptionist, patient, "csv", key)
    _assert_creation_signatures(export, key, "RECEPTIONIST")
    assert _create(sessions.receptionist, patient, "csv", key) == export
    record_grant = _grant(sessions.receptionist, export, "record")
    manifest_grant = _grant(sessions.receptionist, export, "manifest")
    assert record_grant["bearer"] != manifest_grant["bearer"]
    before = _export_effects(export)
    _denied(
        _download(sessions.receptionist, export, "manifest", record_grant["bearer"]),
        404,
    )
    _denied(_download(sessions.owner, export, "record", record_grant["bearer"]), 404)
    _denied(_download(sessions.other, export, "record", record_grant["bearer"]), 404)
    _denied(
        _download(
            sessions.receptionist,
            export,
            "record",
            record_grant["bearer"],
            Range="bytes=0-1",
        ),
        422,
    )
    assert _export_effects(export) == before
    csv_bytes = _redeem(
        sessions.receptionist,
        export,
        "record",
        record_grant,
        "text/csv; charset=utf-8",
        "patient-record.csv",
    )
    _assert_csv(csv_bytes, export, source)
    manifest_bytes = _redeem(
        sessions.receptionist,
        export,
        "manifest",
        manifest_grant,
        "application/json; charset=utf-8",
        "attachment-manifest.json",
    )
    expected = _manifest_source(sessions.clinic, patient, export)
    assert (
        len(expected["attachments"]) == 1
        and expected["attachments"][0]["attachment_id"] == attachment
    )
    _assert_manifest(manifest_bytes, expected)
    ordinary_after = browser_request(sessions.receptionist, visit_path)
    search_after = browser_request(sessions.receptionist, search_path)
    assert ordinary_after == ordinary_before
    assert search_after == search_before
    assert (
        not {
            "examination",
            "findings",
            "diagnosis",
            "medical_notes",
            "treatment",
            "tests",
            "recommendation",
        }
        & ordinary_after[1]["data"].keys()
    )
    assert ordinary_after[1]["data"]["visit_id"] == visit
    for response in (ordinary_after, search_after):
        serialized = json.dumps(response[1], ensure_ascii=False)
        assert "Synthetic corrected diagnosis" not in serialized
        assert "ENTRY 001" not in serialized
        assert "END-OF-PDF-RECORD" not in serialized
    _denied(
        _json_public(
            sessions.receptionist, f"/api/attachments/{attachment}/download-grants", {}
        ),
        403,
    )
    assert _source_records(sessions.clinic, patient) == source


def _assert_pdf_pages(payload, patient, source):
    import pypdfium2 as pdfium
    from PIL import ImageChops

    assert payload.startswith(b"%PDF-") and b"/FontFile2" in payload
    with pdfium.PdfDocument(payload) as document:
        assert len(document) >= 3
        page_texts = []
        for page in document:
            textpage = page.get_textpage()
            page_text = textpage.get_text_range()
            page_texts.append(page_text)
            assert patient in page_text
            bitmap = page.render(scale=1.5)
            try:
                image = bitmap.to_pil().convert("L")
                ink = ImageChops.invert(image).point(
                    lambda shade: 255 if shade > 40 else 0
                )
                left, top, right, bottom = ink.getbbox()
                assert left >= 20 and top >= 20
                assert right <= image.width - 20 and bottom <= image.height - 20
            finally:
                bitmap.close()
                textpage.close()
                page.close()
        full = "\n".join(page_texts)
        assert len([text for text in page_texts if "ENTRY " in text]) >= 2
        narrative = full.split("medical_notes:", 1)[1].split("treatment:", 1)[0]
        assert all(
            narrative.count(f"ENTRY {number:03}")
            == narrative.count(f"END {number:03}")
            == 1
            for number in range(1, 81)
        )
        assert narrative.count("123.45") == narrative.count("120/80") == 80
        assert narrative.count("2026-11-29") >= 80
        assert "29-11-2026" not in full
        assert sum("\ue000" <= char <= "\uf8ff" for char in narrative) >= 80
        for section, records in source.items():
            assert section.replace("_", " ").title() in full
            identity_field = _SOURCE[section][1].split()[0]
            assert all(record[identity_field] in full for record in records)
        assert "Synthetic initial diagnosis" in full
        assert "Synthetic corrected diagnosis" in full
        assert "Synthetic operational reason" in full
        assert "END-OF-PDF-RECORD" in full and "<img src=" in full
        assert _ORIGINAL.decode() not in full


def test_owner_archived_pdf_pages_and_manifest_from_actual_download(invited_patients):
    sessions = invited_patients
    patient, attachment = _clinical_source(sessions)
    status, archived = browser_request(
        sessions.owner,
        f"/api/patients/{patient}/archive",
        method="POST",
        key=str(uuid4()),
        body={
            "expected_lifecycle_revision": 0,
            "reason": "Synthetic archive",
        },
    )
    assert status == 200 and archived["data"]["archived"]
    source = _source_records(sessions.clinic, patient)
    assert all(source.values())
    assert source["patient"][0]["archived"] is True
    key = str(uuid4())
    export = _create(sessions.owner, patient, "pdf", key)
    _assert_creation_signatures(export, key, "DOCTOR_OWNER")
    pdf_bytes = _redeem(
        sessions.owner,
        export,
        "record",
        _grant(sessions.owner, export, "record"),
        "application/pdf",
        "patient-record.pdf",
    )
    _assert_pdf_pages(pdf_bytes, patient, source)
    manifest_bytes = _redeem(
        sessions.owner,
        export,
        "manifest",
        _grant(sessions.owner, export, "manifest"),
        "application/json; charset=utf-8",
        "attachment-manifest.json",
    )
    expected = _manifest_source(sessions.clinic, patient, export)
    assert len(expected["attachments"]) == 1
    assert expected["attachments"][0]["attachment_id"] == attachment
    _assert_manifest(manifest_bytes, expected)
    assert _source_records(sessions.clinic, patient) == source


def _assert_direct_database_denials(role_engine, export):
    # Operator tooling has no HTTP staff session. Authenticate the actual CLI
    # identity, then probe the actual restricted database login.
    operator_id, secret = uuid4(), secrets.token_hex(32)
    with _database() as connection:
        connection.execute(
            """INSERT INTO public.operator_identities
                (id,credential_digest,issued_by_reference,issued_at)
                VALUES (%s,%s,'synthetic-b22',clock_timestamp())""",
            (operator_id, _digest(secret.encode("ascii"))),
        )
    operator = role_engine("carepulse_operator")
    api = role_engine("carepulse_api")
    try:
        assert (
            authenticate_operator(operator, operator_id, secret, _load_policy()).id
            == operator_id
        )
        with operator.connect() as connection:
            assert (
                connection.scalar(text("SELECT session_user")) == "carepulse_operator"
            )
        for statement in (
            "SELECT id FROM public.patient_exports WHERE id=:id",
            "SELECT id FROM public.export_artifacts WHERE export_id=:id",
            "SELECT id FROM public.download_grants WHERE export_id=:id",
            "SELECT public.f01_b22_snapshot()",
        ):
            with pytest.raises(DBAPIError) as denied, operator.begin() as connection:
                connection.execute(text(statement), {"id": export["export_id"]})
            assert denied.value.orig.sqlstate == "42501"
        with api.begin() as connection:
            assert connection.scalar(text("SELECT session_user")) == "carepulse_api"
            assert connection.scalar(text("SELECT public.f01_b22_snapshot()")) is None
            for table, column in (
                ("patient_exports", "id"),
                ("export_artifacts", "export_id"),
                ("private_objects", "export_id"),
                ("download_grants", "export_id"),
                ("staging_attempts", "export_id"),
            ):
                assert (
                    connection.scalar(
                        text(f"SELECT count(*) FROM public.{table} WHERE {column}=:id"),
                        {"id": export["export_id"]},
                    )
                    == 0
                )
        with pytest.raises(DBAPIError) as denied, api.begin() as connection:
            connection.execute(text("SELECT public.f01_b22_lock_patient()"))
        assert denied.value.orig.sqlstate == "42501"
    finally:
        operator.dispose()
        api.dispose()


def test_export_creation_and_handoff_denials_do_not_publish_or_disclose(
    invited_patients,
    role_engine,
    monkeypatch,
):
    sessions = invited_patients
    status, patient = browser_request(
        sessions.owner, method="POST", key=str(uuid4()), body=PATIENT
    )
    assert status == 201
    patient = patient["data"]["id"]
    path = f"/api/patients/{patient}/exports"
    command = {**_CREATE, "format": "csv"}
    before_creation = _creation_effects(sessions.clinic)
    omitted = tuple(
        {k: v for k, v in command.items() if k != field}
        for field in ("purpose", "verification")
    )
    for invalid in (
        *omitted,
        {**command, "purpose": ""},
        {**command, "verification": {"method": "synthetic", "outcome": "FAILED"}},
        {**command, "patients": [patient]},
    ):
        _denied(_json_public(sessions.owner, path, invalid), 422)
        assert _creation_effects(sessions.clinic) == before_creation
    with monkeypatch.context() as patch:
        patch.setenv("CP_POLICY_FILE", "/tmp/b21-policy-control/api.json")
        policy = {"policy_digest": file_policy_digest(_load_policy())}
        for invalid in omitted:
            _denied(
                _private(
                    sessions,
                    f"/v1/patients/{patient}/exports/reserve",
                    "EXPORT_RESERVE",
                    body=json.dumps(invalid).encode(),
                    query=policy,
                    key=str(uuid4()),
                ),
                422,
            )
            assert _creation_effects(sessions.clinic) == before_creation
    _denied(_json_public(sessions.other, path, command), 404)
    _denied(
        _private(
            sessions,
            f"/v1/patients/{patient}/exports/reserve",
            "EXPORT_RESERVE",
            body=json.dumps(command, separators=(",", ":")).encode(),
            query={"policy_digest": "0" * 64},
            key=str(uuid4()),
        ),
        503,
    )
    with _database(bootstrap=True) as connection:
        assert connection.execute(
            "SELECT count(*) FROM public.patient_exports WHERE patient_id=%s",
            (patient,),
        ).fetchone() == (0,)
    export = _create(sessions.owner, patient, "csv")
    before = _export_effects(export)
    _assert_direct_database_denials(role_engine, export)
    grant_path = f"/api/exports/{export['export_id']}/download-grants"
    handoff = {"artifact": "record", "recipient": _RECIPIENT, "verification": _VERIFIED}
    for invalid in (
        {**handoff, "verification": {"method": "synthetic", "outcome": "FAILED"}},
        {k: v for k, v in handoff.items() if k != "verification"},
    ):
        _denied(_json_public(sessions.owner, grant_path, invalid), 422)
    _denied(
        _json_public(
            sessions.owner, grant_path, {**handoff, "recipient": "Other recipient"}
        ),
        403,
    )
    _denied(_json_public(sessions.other, grant_path, handoff), 404)
    with monkeypatch.context() as patch:
        patch.setenv("CP_POLICY_FILE", "/tmp/b21-policy-control/api.json")
        policy = {"policy_digest": file_policy_digest(_load_policy())}
        for invalid in (
            {**handoff, "verification": {"method": "synthetic", "outcome": "FAILED"}},
            {k: v for k, v in handoff.items() if k != "verification"},
            {**handoff, "artifact": "original"},
        ):
            _denied(
                _private(
                    sessions,
                    f"/v1/exports/{export['export_id']}/download-grants",
                    "EXPORT_GRANT_ISSUE",
                    body=json.dumps(invalid).encode(),
                    query=policy,
                ),
                422,
            )
        _denied(
            _private(
                sessions,
                f"/v1/exports/{export['export_id']}/download-grants",
                "EXPORT_GRANT_ISSUE",
                body=json.dumps({**handoff, "recipient": "Other recipient"}).encode(),
                query=policy,
            ),
            403,
        )
        _denied(
            _private(
                sessions,
                f"/v1/exports/{export['export_id']}/download-grants",
                "EXPORT_DOWNLOAD_PREFLIGHT",
                body=json.dumps(handoff).encode(),
                query=policy,
            ),
            403,
        )
    _denied(
        _public(
            sessions.owner,
            f"/api/exports/{export['export_id']}/download?artifact=record",
        ),
        422,
    )
    _denied(
        _http(
            f"http://api:8000/v1/exports/{export['export_id']}/download/preflight",
            "POST",
            {"Content-Type": "application/json"},
            b"{}",
        ),
        401,
    )
    _denied(
        _public(
            sessions.owner,
            f"/api/backend/v1/exports/{export['export_id']}/download/redeem",
            method="POST",
            body=b"{}",
            headers={"Content-Type": "application/json"},
        ),
        403,
    )
    assert not _export_rows("download_grants", export)
    assert _export_effects(export) == before
    # Use only the controller's disposable policy copies, restored even on failure.
    control = Path("/tmp/b21-policy-control")
    web_policy, api_policy = control / "web.json", control / "api.json"
    original = web_policy.read_bytes()
    assert api_policy.read_bytes() == original
    shortened = json.loads(original)
    shortened["download_grant_expiry_seconds"] = 1
    replacement = json.dumps(shortened).encode()
    with (
        _temporary_policy(web_policy, replacement),
        _temporary_policy(api_policy, replacement),
    ):
        expired = _grant(sessions.owner, export, "record")
        (issued,) = _export_rows("download_grants", export)
        assert (issued["expires_at"] - issued["issued_at"]).total_seconds() == 1
        with _database() as connection:
            connection.execute(
                "SELECT pg_sleep(GREATEST(0, EXTRACT(EPOCH FROM (%s::timestamptz - clock_timestamp()))) + 0.01)",
                (issued["expires_at"],),
            )
        before_expiry = _export_effects(export)
        _denied(_download(sessions.owner, export, "record", expired["bearer"]), 404)
        assert _export_effects(export) == before_expiry
    assert web_policy.read_bytes() == api_policy.read_bytes() == original
    grant = _grant(sessions.owner, export, "record")
    _redeem(
        sessions.owner,
        export,
        "record",
        grant,
        "text/csv; charset=utf-8",
        "patient-record.csv",
    )
