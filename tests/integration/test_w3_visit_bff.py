"""B-16 real browser sessions, BFF signing and disjoint Visit authority."""

import json
from datetime import date, timedelta
from hashlib import sha256
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID, uuid4

from carepulse.db import transaction
from carepulse.identity.contracts import normalize_typed_body
from carepulse.identity.receipts import Receipt, insert_tenant_receipt
from carepulse.visits.eligibility_contracts import FollowupDecisionPatch
from sqlalchemy import create_engine, text
from test_patients import PATIENT, browser_request
from test_patients import invited_patients as invited_patients  # noqa: PLC0414
from test_pricing import _patch as pricing_patch
from test_schedule import _config
from test_schedule import _patch as schedule_patch
from test_sessions import (
    _WEB,
    EXPECTED_SESSION,
    _database,
    _login,
    _mutation_headers,
    discover_session_marker,
)
from test_w3_bff import _denied


def _raw_visit(cookie, path, body, key, *, method="PATCH", marker=None):
    headers = {
        **_mutation_headers(),
        "Cookie": cookie,
        "Content-Type": "application/json",
        "Idempotency-Key": key,
        # U-06 R02: every Visit write pair is session-bound.
        EXPECTED_SESSION: marker
        if marker is not None
        else discover_session_marker(cookie),
    }
    try:
        response = urlopen(
            Request(_WEB + path, data=body, headers=headers, method=method),
            timeout=6,
        )
    except HTTPError as denied:
        response = denied
    with response:
        return response.status, json.loads(response.read(8192))


def _raw_patch(cookie, path, body, key, *, claimed_purpose=None, marker=None):
    if claimed_purpose:
        # Purpose is derived by the BFF classifier; a claimed header must not
        # widen authority, so it is sent only to prove it is ignored.
        headers = {
            **_mutation_headers(),
            "Cookie": cookie,
            "Content-Type": "application/json",
            "Idempotency-Key": key,
            EXPECTED_SESSION: marker
            if marker is not None
            else discover_session_marker(cookie),
            "X-CarePulse-Purpose": claimed_purpose,
        }
        try:
            response = urlopen(
                Request(_WEB + path, data=body, headers=headers, method="PATCH"),
                timeout=6,
            )
        except HTTPError as denied:
            response = denied
        with response:
            return response.status, json.loads(response.read(8192))
    return _raw_visit(cookie, path, body, key, marker=marker)


def _proofs(tenant, key):
    with _database(bootstrap=True) as connection:
        return connection.execute(
            "SELECT purpose,body_sha256 FROM f01_private.requests WHERE organization_id=%s AND idempotency_key=%s ORDER BY id",
            (tenant, key),
        ).fetchall()


def _effects(tenant):
    with _database() as connection:
        return {
            table: connection.execute(
                f"SELECT to_jsonb(r) FROM public.{table} r WHERE organization_id=%s ORDER BY to_jsonb(r)::text",
                (tenant,),
            ).fetchall()
            for table in (
                "appointments",
                "visits",
                "clinical_revisions",
                "completion_attestations",
                "appointment_history",
                "followup_source_decision_events",
                "followup_claims",
                "followup_authorization_events",
                "idempotency_receipts",
                "sensitive_audit",
                "outbox_events",
            )
        }


def _admitted_visit(sessions, *, patch_pricing=True):
    owner, staff = sessions.owner, sessions.receptionist
    if patch_pricing:
        status, pricing = browser_request(
            owner,
            "/api/settings/pricing",
            method="PATCH",
            body={
                **pricing_patch(standard_new_exam_egp="100.00"),
                "preferential_followup_egp": "40.00",
            },
            key=str(uuid4()),
        )
        assert status == 200, pricing
    else:
        status, pricing = browser_request(owner, "/api/settings/pricing")
        assert status == 200, pricing
    status, patient = browser_request(
        staff, method="POST", body=PATIENT, key=str(uuid4())
    )
    assert status == 201, patient
    status, intake = browser_request(
        staff,
        "/api/intake/emergency",
        method="POST",
        body={
            "patient_id": patient["data"]["id"],
            "physical_presence_confirmed": True,
            "discount": {
                "discount_type": "NONE",
                "discount_value": "0",
                "discount_reason": None,
            },
            "expected_base_egp": "100.00",
            "expected_net_egp": "100.00",
            "expected_price_revision": pricing["revision"],
        },
        key=str(uuid4()),
    )
    assert status == 201, intake
    appointment = intake["data"]
    day = appointment["service_date"]
    status, queue = browser_request(owner, f"/api/queue?date={day}&lane=EMERGENCY")
    assert status == 200, queue
    status, mode = browser_request(owner, "/api/settings/admission")
    assert status == 200, mode
    (selected,) = queue["data"]["entries"]
    command = {
        "appointment_id": appointment["id"],
        "patient_id": patient["data"]["id"],
        "date": day,
        "lane": "EMERGENCY",
        "expected_appointment_revision": selected["appointment_revision"],
        "expected_queue_day_revision": queue["revision"],
        "expected_control_revision": queue["data"]["control_revision"],
        "expected_capacity_revision": queue["data"]["capacity_policy_version"],
        "expected_admission_revision": mode["revision"],
        "expected_queue_entry_revision": selected["queue_entry_revision"],
        "expected_head_appointment_id": selected["appointment_id"],
        "physical_presence_confirmed": True,
    }
    status, admitted = browser_request(
        owner, "/api/queue/admit", method="POST", body=command, key=str(uuid4())
    )
    assert status == 200, admitted
    assert admitted["data"]["status"] == "In Examination"
    return admitted["data"]


def _seed_legacy_receipt(tenant, actor, visit, key, body):
    command = FollowupDecisionPatch.model_validate(body)
    projection = {
        "visit_id": str(visit),
        "followup_decision": {"kind": "DEFAULT"},
        "revision": 0,
    }

    def migration_connection():
        connection = _database()
        connection.commit()
        return connection

    engine = create_engine("postgresql+psycopg://", creator=migration_connection)
    try:
        with transaction(engine, tenant) as connection:
            connection.execute(
                text("SELECT set_config('app.staff_id', :actor, true)"),
                {"actor": str(actor)},
            )
            insert_tenant_receipt(
                connection,
                Receipt(
                    actor_id=actor,
                    organization_id=tenant,
                    staff_id=actor,
                    operation="visits.followup_decision",
                    idempotency_key=key,
                    request_digest=sha256(
                        visit.bytes + normalize_typed_body(command)
                    ).hexdigest(),
                    result_projection=projection,
                    result_revision=0,
                ),
            )
    finally:
        engine.dispose()
    return {"data": projection, "revision": 0}


def _ensure_followup_pricing(owner):
    status, pricing = browser_request(owner, "/api/settings/pricing")
    assert status == 200, pricing
    current = pricing["data"]
    if (
        current["standard_new_exam_egp"] == "100.00"
        and current["preferential_followup_egp"] == "40.00"
    ):
        return
    status, updated = browser_request(
        owner,
        "/api/settings/pricing",
        method="PATCH",
        body={
            **pricing_patch(
                standard_new_exam_egp="100.00",
                preferential_followup_egp="40.00",
            ),
            "expected_price_revision": current["price_revision"],
        },
        key=str(uuid4()),
    )
    assert status == 200, updated


def _open_slots(owner, actor, day):
    status, slots = browser_request(actor, f"/api/slots?service_date={day}")
    assert status == 200, slots
    if slots["data"]["open_eligible"]:
        return slots["data"]
    # The seeded OPEN calendar has no working weekdays, so every date is
    # ineligible until an owner publishes one (BFF _configure pattern).
    config = _config(
        mode="OPEN",
        working_weekdays=list(range(1, 8)),
        weekly_work_periods=[
            {"weekday": weekday, "starts_at": "00:00", "ends_at": "23:59"}
            for weekday in range(1, 8)
        ],
    )
    status, preview = browser_request(
        owner,
        "/api/settings/schedule/preview",
        method="POST",
        body=schedule_patch(
            config, revision=slots["data"]["schedule_revision"]
        ).model_dump(mode="json"),
        key=str(uuid4()),
    )
    assert status == 200, preview
    plan = preview["data"]
    status, published = browser_request(
        owner,
        "/api/settings/schedule/activate",
        method="POST",
        body={
            "preview_id": plan["preview_id"],
            "expected_schedule_revision": plan["revisions"]["schedule"],
            "expected_capacity_revision": plan["revisions"]["capacity"],
            "reason": "Synthetic Follow-up calendar",
        },
        key=str(uuid4()),
    )
    assert status == 200, published
    status, slots = browser_request(actor, f"/api/slots?service_date={day}")
    assert status == 200, slots
    assert slots["data"]["booking_mode"] == "OPEN" and slots["data"]["open_eligible"], (
        slots
    )
    return slots["data"]


def _confirmed_followup_target(sessions, actor):
    """Complete a new examination and book its confirmed Follow-up claim."""
    _ensure_followup_pricing(sessions.owner)
    admitted = _admitted_visit(sessions, patch_pricing=False)
    visit = admitted["visit_id"]
    status, detail = browser_request(actor, f"/api/visits/{visit}")
    assert status == 200, detail
    status, appointment = browser_request(
        actor, f"/api/appointments/{admitted['appointment_id']}"
    )
    assert status == 200, appointment
    status, completed = browser_request(
        actor,
        f"/api/visits/{visit}/complete",
        method="POST",
        body={
            "examination_occurred": True,
            "expected_visit_revision": detail["revision"],
            "expected_appointment_revision": appointment["revision"],
        },
        key=str(uuid4()),
    )
    assert status == 200, completed
    day = (
        date.fromisoformat(appointment["data"]["service_date"]) + timedelta(days=2)
    ).isoformat()
    status, qualified = browser_request(
        actor,
        f"/api/appointments/{appointment['data']['id']}?intended_service_date={day}",
    )
    assert status == 200, qualified
    qualification = qualified["data"]["followup_qualification"]
    assert qualification["preferential_available"] is True, qualified
    quote = qualification["price_quote"]
    assert quote is not None, qualified
    slots = _open_slots(sessions.owner, actor, day)
    status, target = browser_request(
        actor,
        "/api/appointments",
        method="POST",
        body={
            "patient_id": appointment["data"]["patient_id"],
            "service_date": day,
            "requested_service_type": "FOLLOW_UP",
            "discount": {
                "discount_type": "NONE",
                "discount_value": "0",
                "discount_reason": None,
            },
            "expected_base_egp": quote["base_egp"],
            "expected_net_egp": quote["net_egp"],
            "expected_price_revision": quote["price_revision"],
            "expected_schedule_revision": slots["schedule_revision"],
            "expected_followup_revision": quote["followup_revision"],
            "source_visit_id": qualification["source_visit_id"],
            "expected_source_decision_revision": qualification[
                "source_decision_revision"
            ],
            "expected_visit_revision": qualification["visit_revision"],
        },
        key=str(uuid4()),
    )
    assert status == 201, target
    status, target_detail = browser_request(
        actor, f"/api/appointments/{target['data']['id']}"
    )
    assert status == 200, target_detail
    control = target_detail["data"]["followup_control"]
    assert control is not None and control["approved_deadline"] is not None
    assert control["can_extend"] is True and control["extension_evidence"] is not None
    return visit, target["data"]["id"], control, target_detail["revision"]


def test_browser_visit_patch_families_sign_original_bytes_and_preserve_source_replay(
    invited_patients,
):
    sessions = invited_patients
    owner, staff, foreign = sessions.owner, sessions.receptionist, sessions.other
    status, owner_identity = browser_request(owner, "/api/session")
    assert status == 200, owner_identity
    status, staff_identity = browser_request(staff, "/api/session")
    assert status == 200, staff_identity
    admitted = _admitted_visit(sessions)
    visit = UUID(admitted["visit_id"])
    path = f"/api/visits/{visit}"
    status, initial = browser_request(owner, path)
    assert status == 200, initial
    assert initial["data"]["status"] == "In Examination"
    clinical = {
        "expected_visit_revision": initial["revision"],
        "diagnosis": "Synthetic private diagnosis — تشخيص تجريبي",
        "recommendation": "Synthetic private recommendation",
    }
    raw = json.dumps(clinical, ensure_ascii=False, indent=2).encode()
    key = str(uuid4())
    before = _effects(sessions.clinic)
    for invalid in (
        b'{"expected_visit_revision":0,"diagnosis":"x","diagno\\u0073is":"y"}',
        b'{"expected_visit_revision":0,"followup_decision":{"kind":"DEFAULT","kind":"DEFAULT"}}',
        json.dumps({**clinical, "followup_decision": {"kind": "DEFAULT"}}).encode(),
        json.dumps({**clinical, "purpose": "VISIT_FOLLOWUP"}).encode(),
        b'{"expected_visit_revision":0.0,"diagnosis":"x"}',
        b'{"expected_visit_revision":0,"followup_decision":{"kind":"DEADLINE","deadline_date":"2026-02-30","reason":"Synthetic"}}',
    ):
        _denied(_raw_patch(owner, path, invalid, key), 422, "INVALID_INPUT")
        assert _proofs(sessions.clinic, key) == []
    _denied(
        _raw_patch(staff, path, raw, key, claimed_purpose="VISIT_FOLLOWUP"),
        403,
        "FORBIDDEN",
    )
    assert _proofs(sessions.clinic, key) == [
        ("VISIT_CLINICAL", sha256(raw).hexdigest())
    ]
    _denied(browser_request(foreign, path), 404, "NOT_FOUND")
    assert _effects(sessions.clinic) == before

    clinical_key = str(uuid4())
    status, written = _raw_patch(
        owner, path, raw, clinical_key, claimed_purpose="VISIT_FOLLOWUP"
    )
    assert status == 200, written
    assert written["revision"] == initial["revision"] + 1
    assert _proofs(sessions.clinic, clinical_key) == [
        ("VISIT_CLINICAL", sha256(raw).hexdigest())
    ]
    status, doctor_view = browser_request(owner, path)
    assert status == 200, doctor_view
    assert doctor_view["data"]["diagnosis"] == clinical["diagnosis"]
    assert doctor_view["data"]["recommendation"] == clinical["recommendation"]
    status, operational = browser_request(staff, path)
    assert status == 200, operational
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
        & operational["data"].keys()
    )
    assert clinical["diagnosis"] not in json.dumps(operational, ensure_ascii=False)
    assert operational["data"]["visit_id"] == str(visit)

    terminal = {
        "examination_occurred": True,
        "expected_appointment_revision": operational["data"]["appointment_revision"],
        "expected_visit_revision": operational["revision"],
    }
    terminal_key = str(uuid4())
    _denied(
        browser_request(
            staff,
            path + "/complete",
            method="POST",
            body={**terminal, "examination_occurred": False},
            key=terminal_key,
        ),
        422,
        "INVALID_INPUT",
    )
    status, completed = browser_request(
        staff, path + "/complete", method="POST", body=terminal, key=terminal_key
    )
    assert status == 200, completed
    assert completed["data"]["status"] == "Completed"
    assert (
        completed["data"]["completion_attestation"]["actor_staff_id"]
        == staff_identity["data"]["id"]
    )
    assert completed["data"]["completion_attestation"]["actor_role"] == "RECEPTIONIST"

    # Legacy B-10 receipts are historical fixtures; all replay and new writes go through the BFF.
    legacy = {"followup_decision": {"kind": "DEFAULT"}, "expected_visit_revision": 0}
    legacy_key = str(uuid4())
    expected = _seed_legacy_receipt(
        sessions.clinic, UUID(owner_identity["data"]["id"]), visit, legacy_key, legacy
    )
    assert browser_request(
        owner, path, method="PATCH", body=legacy, key=legacy_key
    ) == (200, expected)
    _denied(
        browser_request(
            owner,
            path,
            method="PATCH",
            body={**legacy, "followup_decision": {"kind": "DEFAULT", "reason": None}},
            key=legacy_key,
        ),
        409,
        "IDEMPOTENCY_CONFLICT",
    )
    status, pricing = browser_request(owner, "/api/settings/pricing")
    assert status == 200, pricing
    source = {
        "followup_decision": {
            "kind": "OPTED_OUT",
            "reason": "Synthetic operational reason",
        },
        "expected_visit_revision": written["revision"],
        "expected_source_decision_revision": 0,
        "expected_followup_revision": pricing["data"]["followup_revision"],
    }
    source_raw = json.dumps(source, indent=2).encode()
    source_key = str(uuid4())
    status, decided = _raw_patch(
        staff, path, source_raw, source_key, claimed_purpose="VISIT_CLINICAL"
    )
    assert status == 200, decided
    assert decided["data"]["actor_role"] == "RECEPTIONIST"
    assert _proofs(sessions.clinic, source_key) == [
        ("VISIT_FOLLOWUP", sha256(source_raw).hexdigest())
    ]
    committed = _effects(sessions.clinic)
    assert _raw_patch(staff, path, source_raw, source_key) == (200, decided)
    assert _raw_patch(owner, path, raw, clinical_key) == (200, written)
    assert _effects(sessions.clinic) == committed


def test_visit_writes_reject_replaced_session_before_dispatch_and_at_replay(
    invited_patients,
):
    """U-06 R02: a marker from a replaced session never forwards a Visit write.

    The same owner holds two live sessions. Commands captured under the first
    session's marker but presented with the second session's cookie must fail
    closed with a sanitized 401 before forwarding (zero private proofs, zero
    effects), both on first dispatch and on exact replay. The current
    session's marker succeeds and replays identically.
    """
    sessions = invited_patients
    owner = sessions.owner
    replaced_marker = discover_session_marker(owner)
    current = _login(
        SimpleNamespace(email=sessions.owner_email, password=sessions.owner_password)
    )
    current_marker = discover_session_marker(current)
    markers_distinct = current_marker != replaced_marker
    assert markers_distinct, "distinct session markers"

    admitted = _admitted_visit(sessions)
    visit = UUID(admitted["visit_id"])
    path = f"/api/visits/{visit}"
    status, initial = browser_request(current, path)
    assert status == 200, initial

    def exercise(method, target, payload, expected_status):
        raw = json.dumps(payload).encode()
        key = str(uuid4())
        before = _effects(sessions.clinic)
        # Session replacement before dispatch: captured marker, new cookie.
        _denied(
            _raw_visit(
                current, target, raw, key, method=method, marker=replaced_marker
            ),
            401,
            "UNAUTHENTICATED",
        )
        assert _proofs(sessions.clinic, key) == []
        assert _effects(sessions.clinic) == before
        # A different staff member's live cookie cannot adopt the marker either.
        _denied(
            _raw_visit(
                sessions.receptionist,
                target,
                raw,
                key,
                method=method,
                marker=current_marker,
            ),
            401,
            "UNAUTHENTICATED",
        )
        assert _proofs(sessions.clinic, key) == []
        assert _effects(sessions.clinic) == before
        # The live session dispatches the identical captured command.
        status, receipt = _raw_visit(
            current, target, raw, key, method=method, marker=current_marker
        )
        assert status == expected_status, receipt
        committed = _effects(sessions.clinic)
        proofs = _proofs(sessions.clinic, key)
        assert len(proofs) == 1
        # Session replacement at replay cannot adopt the original command.
        _denied(
            _raw_visit(
                current, target, raw, key, method=method, marker=replaced_marker
            ),
            401,
            "UNAUTHENTICATED",
        )
        assert _proofs(sessions.clinic, key) == proofs
        assert _effects(sessions.clinic) == committed
        # Exact replay under the original (current) session is identical.
        assert _raw_visit(
            current, target, raw, key, method=method, marker=current_marker
        ) == (expected_status, receipt)
        assert _effects(sessions.clinic) == committed
        return receipt

    # Clinical PATCH family.
    written = exercise(
        "PATCH",
        path,
        {
            "expected_visit_revision": initial["revision"],
            "diagnosis": "Synthetic R02 diagnosis",
        },
        200,
    )
    # Completion POST pair.
    status, operational = browser_request(current, path)
    assert status == 200, operational
    completed = exercise(
        "POST",
        path + "/complete",
        {
            "examination_occurred": True,
            "expected_appointment_revision": operational["data"][
                "appointment_revision"
            ],
            "expected_visit_revision": operational["revision"],
        },
        200,
    )
    assert completed["data"]["status"] == "Completed"
    # Follow-up decision PATCH family after completion.
    status, pricing = browser_request(current, "/api/settings/pricing")
    assert status == 200, pricing
    decided = exercise(
        "PATCH",
        path,
        {
            "followup_decision": {
                "kind": "OPTED_OUT",
                "reason": "Synthetic R02 decision",
            },
            "expected_visit_revision": written["revision"],
            "expected_source_decision_revision": 0,
            "expected_followup_revision": pricing["data"]["followup_revision"],
        },
        200,
    )
    assert decided["data"]["actor_role"] == "DOCTOR_OWNER"

    # Doctor exceptional cancellation pair under the original session marker.
    second = _admitted_visit(sessions, patch_pricing=False)
    second_visit = UUID(second["visit_id"])
    second_path = f"/api/visits/{second_visit}"
    status, second_initial = browser_request(current, second_path)
    assert status == 200, second_initial
    cancelled = exercise(
        "POST",
        second_path + "/cancel-exceptional",
        {
            "reason": "Synthetic R02 exceptional cancellation",
            "expected_visit_revision": second_initial["revision"],
            "expected_appointment_revision": second_initial["data"][
                "appointment_revision"
            ],
        },
        200,
    )
    assert cancelled["data"]["status"] == "Cancelled"

    # Confirmed-claim extension pair under the original session marker.
    source_visit, target_id, control, target_revision = _confirmed_followup_target(
        sessions, current
    )
    status, latest_visit = browser_request(current, f"/api/visits/{source_visit}")
    assert status == 200, latest_visit
    extension_path = f"/api/visits/{source_visit}/extend-followup"
    extended = exercise(
        "POST",
        extension_path,
        {
            "appointment_id": target_id,
            "extended_deadline": (
                date.fromisoformat(control["approved_deadline"]) + timedelta(days=3)
            ).isoformat(),
            "reason": "Synthetic R02 confirmed extension",
            "expected_visit_revision": latest_visit["revision"],
            "expected_claim_revision": control["claim_revision"],
            "expected_source_decision_revision": control["source_decision_revision"],
            "expected_followup_revision": control["followup_revision"],
            "expected_authorization_revision": control["authorization_revision"],
            "expected_appointment_revision": target_revision,
        },
        201,
    )
    assert extended["data"]["claim_id"] == control["claim_id"]
