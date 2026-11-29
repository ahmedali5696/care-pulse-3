"""Version 1 full-record CSV dictionary.

UTF-8, RFC 4180 quoting, one row per field of each ordered record. Metadata
repeats on every row; record_index starts at 1 in each section, record_id is
the source primary identity, and an absent collection has no rows. Null and
empty text are distinct. JSON cells use compact JSON; decimal cells retain
the exact database text. text-escaped denotes one added leading apostrophe
which a decoder removes to recover the original text without ambiguity.
The attachment manifest is a separate artifact.
"""

import csv
import io
import json
import re
import unicodedata
from collections.abc import Iterator
from datetime import datetime
from uuid import UUID

from carepulse.files.export_snapshot import SCHEMA_VERSION
from carepulse.identity.contracts import ContractError

CSV_COLUMNS = (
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
RECORD_DICTIONARY = {
    "patient": [
        "id",
        "name_parts",
        "phone_raw",
        "phone_normalized",
        "date_of_birth",
        "declared_age",
        "age_reference_date",
        "preliminary_medical_history",
        "chronic_illnesses",
        "drug_allergies",
        "food_allergies",
        "prior_examination_notes",
        "preliminary_test_information",
        "archived",
        "archived_at",
        "demographic_revision",
        "lifecycle_revision",
        "created_at",
        "updated_at",
    ],
    "appointments": [
        "id",
        "patient_id",
        "doctor_staff_id",
        "service_date",
        "status",
        "service_type",
        "classification",
        "lane",
        "booking_mode",
        "starts_at",
        "ends_at",
        "current_assignment_id",
        "current_number",
        "revision",
        "created_at",
        "updated_at",
    ],
    "appointment_history": [
        "id",
        "appointment_id",
        "appointment_revision",
        "action",
        "old_status",
        "new_status",
        "old_service_date",
        "new_service_date",
        "old_number",
        "new_number",
        "actor_staff_id",
        "actor_role",
        "occurred_at",
        "reason",
        "price_snapshot_appointment_id",
        "replacement_appointment_id",
    ],
    "appointment_price_snapshots": [
        "appointment_id",
        "service_type",
        "classification",
        "base_egp",
        "discount_type",
        "discount_value",
        "discount_percent_text",
        "discount_reason",
        "is_free",
        "net_egp",
        "pricing_kind",
        "pricing_version",
        "creation_standard_base_egp",
        "entitlement_provenance",
        "created_at",
    ],
    "visits": [
        "id",
        "appointment_id",
        "patient_id",
        "doctor_staff_id",
        "service_date",
        "admission_history_revision",
        "admitted_at",
        "clinical_revision",
        "examination",
        "findings",
        "diagnosis",
        "medical_notes",
        "treatment",
        "tests",
        "recommendation",
        "followup_decision",
    ],
    "clinical_revisions": [
        "id",
        "visit_id",
        "revision",
        "change_kind",
        "old_values",
        "new_values",
        "actor_staff_id",
        "actor_role",
        "occurred_at",
        "reason",
    ],
    "completion_attestations": [
        "id",
        "appointment_id",
        "visit_id",
        "completion_history_revision",
        "examination_occurred",
        "actor_staff_id",
        "actor_role",
        "completed_at",
        "sensitive_audit_id",
    ],
    "followup_source_state": [
        "visit_id",
        "appointment_id",
        "patient_id",
        "doctor_staff_id",
        "source_revision",
        "provenance_state",
        "baseline_clinical_revision",
        "baseline_decision",
        "baseline_actor_staff_id",
        "baseline_actor_role",
        "decision",
        "decision_actor_staff_id",
        "decision_actor_role",
    ],
    "followup_source_decision_events": [
        "id",
        "source_visit_id",
        "source_revision",
        "clinical_revision",
        "policy_version",
        "before_decision",
        "before_actor_staff_id",
        "before_actor_role",
        "decision",
        "actor_staff_id",
        "actor_role",
        "reason",
        "occurred_at",
        "sensitive_audit_id",
    ],
}
_METADATA = ("schema_version", "as_of", "patient_id")
_DECIMAL_FIELDS = {
    "patient": {"declared_age"},
    "appointment_price_snapshots": {
        "base_egp",
        "discount_value",
        "net_egp",
        "creation_standard_base_egp",
    },
}
_DECIMAL_TEXT = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")


def _source_id(raw: object) -> str:
    try:
        if isinstance(raw, str) and str(UUID(raw)) == raw:
            return raw
    except ValueError:
        pass
    raise ContractError(503)


def record_metadata(snapshot: dict) -> tuple[str, str, str]:
    if set(snapshot) - {"manifest"} != set(_METADATA) | set(RECORD_DICTIONARY):
        raise ContractError(503)
    metadata = tuple(snapshot[key] for key in _METADATA)
    if not all(isinstance(part, str) and part for part in metadata):
        raise ContractError(503)
    version, as_of, patient_id = metadata
    if version != SCHEMA_VERSION or not isinstance(snapshot["patient"], dict):
        raise ContractError(503)
    if snapshot["patient"].get("id") != patient_id:
        raise ContractError(503)
    _source_id(patient_id)
    try:
        if datetime.fromisoformat(as_of).tzinfo is None:
            raise ContractError(503)
    except ValueError:
        raise ContractError(503) from None
    return version, as_of, patient_id


def record_sections(snapshot: dict) -> Iterator[tuple[str, list[dict]]]:
    for section, fields in RECORD_DICTIONARY.items():
        records = [snapshot[section]] if section == "patient" else snapshot[section]
        if not isinstance(records, list):
            raise ContractError(503)
        for record in records:
            if not isinstance(record, dict) or set(record) != set(fields):
                raise ContractError(503)
            _source_id(record[fields[0]])
            if (
                "patient_id" in record
                and record["patient_id"] != snapshot["patient_id"]
            ):
                raise ContractError(503)
        yield section, records


def field_text(section: str, field: str, raw: object) -> tuple[str, str]:
    if raw is None:
        return "null", ""
    if field in _DECIMAL_FIELDS.get(section, ()):
        if not isinstance(raw, str) or not _DECIMAL_TEXT.fullmatch(raw):
            raise ContractError(503)
        return "decimal", raw
    if isinstance(raw, str):
        return "text", raw
    if isinstance(raw, bool):
        return "boolean", "true" if raw else "false"
    if isinstance(raw, int):
        return "integer", str(raw)
    if isinstance(raw, (dict, list)):
        try:
            return "json", json.dumps(
                raw,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
        except (TypeError, ValueError):
            raise ContractError(503) from None
    raise ContractError(503)


def _formula_risk(text: str) -> bool:
    for char in text:
        if unicodedata.category(char) in {"Cc", "Cf"}:
            return True
        if not char.isspace():
            return unicodedata.normalize("NFKC", char) in {"=", "+", "-", "@"}
    return False


def _csv_field(section: str, field: str, raw: object) -> tuple[str, str]:
    kind, content = field_text(section, field, raw)
    if kind == "text" and _formula_risk(content):
        return "text-escaped", "'" + content
    return kind, content


def render_csv(snapshot: dict) -> bytes:
    metadata = record_metadata(snapshot)
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, quoting=csv.QUOTE_ALL)
    writer.writerow(CSV_COLUMNS)
    for section, records in record_sections(snapshot):
        fields = RECORD_DICTIONARY[section]
        for index, record in enumerate(records, 1):
            for field in fields:
                kind, content = _csv_field(section, field, record[field])
                writer.writerow(
                    (*metadata, section, index, record[fields[0]], field, kind, content)
                )
    return stream.getvalue().encode("utf-8")
