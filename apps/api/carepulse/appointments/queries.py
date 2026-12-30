"""Role-safe operational appointment reads and tenant-bound keyset pagination."""

import base64
import binascii
import hashlib
import hmac
import json
from datetime import date
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import Connection, select, text

from carepulse.appointments.booking_contracts import AppointmentQuery
from carepulse.appointments.followup_rules import (
    current_last_day_inclusive,
    intended_date_allowed,
)
from carepulse.appointments.followups import _approved_deadline
from carepulse.appointments.tables import (
    appointment_history,
    appointment_price_snapshots,
    appointments,
)
from carepulse.identity.authorization import AuthorizedStaff
from carepulse.identity.contracts import ContractError
from carepulse.policies.pricing import quote_price
from carepulse.policies.pricing_service import _money_output, current_price_state
from carepulse.policies.schedule_service import _schedule_head

READ_FIELDS = (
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
    "current_number",
    "revision",
)
PRICE_FIELDS = (
    "base_egp",
    "discount_type",
    "discount_value",
    "discount_percent_text",
    "discount_reason",
    "is_free",
    "net_egp",
    "pricing_version",
    "creation_standard_base_egp",
)


def _appointment_statement(actor: AuthorizedStaff):
    return (
        select(
            *(appointments.c[name] for name in READ_FIELDS),
            *(appointment_price_snapshots.c[name] for name in PRICE_FIELDS),
        )
        .join(
            appointment_price_snapshots,
            (
                appointments.c.organization_id
                == appointment_price_snapshots.c.organization_id
            )
            & (appointments.c.id == appointment_price_snapshots.c.appointment_id),
        )
        .where(appointments.c.organization_id == actor.organization_id)
    )


def _projection(row) -> dict:
    projection = {
        key: (value.isoformat() if hasattr(value, "isoformat") else value)
        for key, value in row.items()
        if key
        not in (
            "base_egp",
            "discount_value",
            "discount_percent_text",
            "net_egp",
            "creation_standard_base_egp",
        )
    }
    for key in ("id", "patient_id", "doctor_staff_id"):
        projection[key] = str(projection[key])
    for key in ("base_egp", "net_egp", "creation_standard_base_egp"):
        projection[key] = format(row[key], ".2f")
    percent_text = row.get("discount_percent_text")
    projection["discount_value"] = (
        percent_text
        if row["discount_type"] == "PERCENT" and percent_text is not None
        else format(
            row["discount_value"],
            "f" if row["discount_type"] == "PERCENT" else ".2f",
        )
    )
    projection["number"] = projection.pop("current_number")
    return projection


def appointment_detail(
    connection: Connection, actor: AuthorizedStaff, appointment_id: UUID
) -> dict:
    if actor.role not in ("DOCTOR_OWNER", "RECEPTIONIST"):
        raise ContractError(403)
    row = (
        connection.execute(
            _appointment_statement(actor).where(appointments.c.id == appointment_id)
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ContractError(404)
    history = (
        connection.execute(
            select(
                appointment_history.c.action,
                appointment_history.c.old_status,
                appointment_history.c.new_status,
                appointment_history.c.old_service_date,
                appointment_history.c.new_service_date,
                appointment_history.c.old_number,
                appointment_history.c.new_number,
                appointment_history.c.appointment_revision,
                appointment_history.c.reason,
            )
            .where(
                appointment_history.c.organization_id == actor.organization_id,
                appointment_history.c.appointment_id == appointment_id,
            )
            .order_by(appointment_history.c.appointment_revision)
        )
        .mappings()
        .all()
    )
    recorded = []
    for entry in history:
        item = {
            key: value.isoformat() if hasattr(value, "isoformat") else value
            for key, value in entry.items()
            if key != "reason"
        }
        # An original CREATED null is classified history, not free-text rationale.
        if entry["action"] == "CREATED" and entry["reason"] is None:
            item["reason"] = None
        recorded.append(item)
    return {**_projection(row), "history": recorded}


def _source_evidence(
    connection: Connection, actor: AuthorizedStaff, appointment_id: UUID
):
    evidence = (
        connection.execute(
            text("""
            SELECT v.id, v.patient_id, v.doctor_staff_id,
                   v.clinical_revision,
                   s.source_revision, s.provenance_state, s.decision,
                   s.decision_actor_staff_id, s.decision_actor_role,
                (SELECT h.occurred_at FROM public.appointment_history h
                 WHERE h.organization_id = v.organization_id
                   AND h.appointment_id = v.appointment_id
                   AND h.new_status = 'Completed'
                 ORDER BY h.appointment_revision DESC LIMIT 1) AS completed_at
            FROM public.visits v
            LEFT JOIN public.followup_source_state s
              ON s.organization_id=v.organization_id AND s.visit_id=v.id
            WHERE v.organization_id = :tenant AND v.appointment_id = :appointment
        """),
            {"tenant": actor.organization_id, "appointment": appointment_id},
        )
        .mappings()
        .one_or_none()
    )
    if evidence is not None and evidence["source_revision"] is None:
        proof = connection.scalar(
            text("SELECT public.b10_operational_source_proof(:tenant, :visit)"),
            {"tenant": actor.organization_id, "visit": evidence["id"]},
        )
        evidence = {
            **evidence,
            "source_revision": 0,
            "provenance_state": proof["state"] if proof else "ANCESTRY_UNKNOWN",
            "decision": proof.get("decision") if proof else None,
            "decision_actor_staff_id": proof.get("actor_staff_id") if proof else None,
            "decision_actor_role": proof.get("actor_role") if proof else None,
        }
    return evidence


def _valid_source(connection: Connection, actor: AuthorizedStaff, source, evidence):
    return bool(
        source["status"] == "Completed"
        and source["service_type"] == "NEW_EXAMINATION"
        and source["classification"] in ("ROUTINE", "URGENT", "EMERGENCY")
        and evidence
        and evidence["completed_at"] is not None
        and evidence["provenance_state"] == "VERIFIED"
        and evidence["patient_id"] == UUID(source["patient_id"])
        and evidence["doctor_staff_id"] == UUID(source["doctor_staff_id"])
        and connection.scalar(
            text("""
                SELECT EXISTS (SELECT 1 FROM public.completion_attestations
                WHERE organization_id=:tenant AND visit_id=:visit
                  AND examination_occurred)
            """),
            {"tenant": actor.organization_id, "visit": evidence["id"]},
        )
    )


def _decision_control(actor, source, evidence, valid_source, followup_revision):
    if (
        evidence is None
        or evidence["patient_id"] != UUID(source["patient_id"])
        or evidence["doctor_staff_id"] != UUID(source["doctor_staff_id"])
        or (
            actor.role == "DOCTOR_OWNER"
            and evidence["doctor_staff_id"] != actor.staff_id
        )
    ):
        return None
    verified = evidence["provenance_state"] == "VERIFIED"
    decision = evidence["decision"] if verified else None
    author_role = evidence["decision_actor_role"] if verified else None
    kind = (
        decision.get("kind", "NO_DECISION")
        if isinstance(decision, dict)
        else "NO_DECISION"
    )
    deadline = decision.get("deadline_date") if isinstance(decision, dict) else None
    doctor_restriction = author_role == "DOCTOR_OWNER" and kind in (
        "OPTED_OUT",
        "DEADLINE",
    )
    return {
        "source_visit_id": str(evidence["id"]),
        "kind": kind if verified else "ANCESTRY_UNKNOWN",
        "deadline_date": deadline,
        "actor_role": author_role,
        "can_revise": valid_source
        and (actor.role == "DOCTOR_OWNER" or not doctor_restriction),
        "completion_local_date": (
            evidence["completed_at"]
            .astimezone(ZoneInfo("Africa/Cairo"))
            .date()
            .isoformat()
            if evidence["completed_at"] is not None
            else None
        ),
        "source_decision_revision": evidence["source_revision"],
        "visit_revision": evidence["clinical_revision"],
        "followup_revision": followup_revision,
    }


def source_decision_control(
    connection: Connection, actor: AuthorizedStaff, source: dict
) -> dict | None:
    """Decision context for an already-authorized Appointment, independent of claims."""
    evidence = _source_evidence(connection, actor, UUID(source["id"]))
    if evidence is None:
        return None
    revision = connection.scalar(
        text("""
            SELECT revision FROM public.clinic_policy_heads
            WHERE organization_id=:tenant AND kind='FOLLOWUP'
        """),
        {"tenant": actor.organization_id},
    )
    if revision is None:
        raise ContractError(409)
    return _decision_control(
        actor,
        source,
        evidence,
        _valid_source(connection, actor, source, evidence),
        revision,
    )


def followup_qualification(
    connection: Connection,
    actor: AuthorizedStaff,
    appointment_id: UUID,
    intended_date: date,
) -> dict:
    """Operational qualification of a selected source appointment, without Visit narrative."""
    source = appointment_detail(connection, actor, appointment_id)
    evidence = _source_evidence(connection, actor, appointment_id)
    claim_state = None
    if evidence is not None:
        claim_state = connection.scalar(
            text("""
                SELECT state FROM public.followup_claims
                WHERE organization_id = :tenant AND source_visit_id = :visit
                  AND state IN ('ACTIVE', 'CONSUMED')
                LIMIT 1
            """),
            {"tenant": actor.organization_id, "visit": evidence["id"]},
        )
        if claim_state == "ACTIVE":
            raise ContractError(409)
    pricing = current_price_state(connection, actor.organization_id)
    try:
        last_day = current_last_day_inclusive(pricing["FOLLOWUP"]["payload"])
    except (TypeError, ValueError) as invalid:
        raise ContractError(409) from invalid
    eligible = False
    valid_source = _valid_source(connection, actor, source, evidence)
    if valid_source:
        decision = evidence["decision"]
        completed = evidence["completed_at"].astimezone(ZoneInfo("Africa/Cairo")).date()
        deadline = _approved_deadline(completed, decision, last_day)
        if deadline is not None and evidence["provenance_state"] == "VERIFIED":
            active_doctor = connection.scalar(
                text("""
                    SELECT id FROM public.staff_accounts
                    WHERE organization_id = :tenant AND role='DOCTOR_OWNER'
                      AND enabled AND verified
                """),
                {"tenant": actor.organization_id},
            )
            eligible = (
                claim_state != "CONSUMED"
                and evidence["doctor_staff_id"] == active_doctor
                and intended_date_allowed(completed, intended_date, deadline)
            )
    service_type = "FOLLOW_UP" if eligible else "NEW_EXAMINATION"
    standard = _money_output(pricing["PRICE"]["payload"]["standard_new_exam_egp"])
    base = _money_output(
        pricing["PRICE"]["payload"][
            "preferential_followup_egp" if eligible else "standard_new_exam_egp"
        ]
    )
    price_quote = None
    if base is not None and standard is not None:
        quote = quote_price(base, standard, service_type, "ROUTINE", "NONE", "0")
        price_quote = {
            "service_type": quote.service_type,
            "base_egp": format(quote.base_egp, ".2f"),
            "discount_type": "NONE",
            "discount_value": "0.00",
            "is_free": quote.is_free,
            "net_egp": format(quote.net_egp, ".2f"),
            "price_revision": pricing["PRICE"]["revision"],
            "followup_revision": pricing["FOLLOWUP"]["revision"],
        }
    qualification = {
        "patient_id": source["patient_id"],
        "intended_service_date": intended_date.isoformat(),
        "requested_service_type": "FOLLOW_UP",
        "actual_service_type": service_type,
        "preferential_available": eligible,
        "source_visit_id": str(evidence["id"]) if evidence else None,
        "source_revision": evidence["clinical_revision"] if evidence else None,
        "source_decision_revision": evidence["source_revision"] if evidence else None,
        "visit_revision": evidence["clinical_revision"] if evidence else None,
        "price_revision": pricing["PRICE"]["revision"],
        "followup_revision": pricing["FOLLOWUP"]["revision"],
        "schedule_revision": _schedule_head(connection, actor.organization_id)[
            "revision"
        ],
        "price_quote": price_quote,
    }
    control = _decision_control(
        actor, source, evidence, valid_source, pricing["FOLLOWUP"]["revision"]
    )
    if control is not None:
        qualification["decision_control"] = control
    return qualification


def _extension_evidence(
    claim, authorization_revision: int, effective_deadline: date
) -> dict | None:
    """Dedicated T013 tail evidence; an unestablished tail yields None."""
    frozen = claim["approved_deadline"]
    if not isinstance(frozen, date) or not isinstance(effective_deadline, date):
        return None
    latest = None
    if authorization_revision == 0:
        if claim.get("tail_event_id") is not None:
            return None
    elif (
        claim.get("tail_event_id") is None
        or claim.get("tail_authorization_revision") != authorization_revision
        or claim.get("tail_appointment_id") != claim.get("target_appointment_id")
        or claim.get("tail_source_visit_id") != claim["source_visit_id"]
    ):
        return None
    elif claim.get("tail_kind") == "NEW_DATE" and authorization_revision == 1:
        latest = None
    elif claim.get("tail_kind") == "EXTENSION":
        new_deadline = claim.get("tail_new_deadline")
        prior_deadline = claim.get("tail_prior_deadline")
        reason = claim.get("tail_reason")
        tail_revision = claim.get("tail_appointment_revision")
        if (
            claim.get("tail_claim_revision") != claim["claim_revision"]
            or claim["state"] != "ACTIVE"
            or not isinstance(tail_revision, int)
            or tail_revision > claim["target_revision"]
            or not isinstance(new_deadline, date)
            or not isinstance(prior_deadline, date)
            or new_deadline < prior_deadline
            or new_deadline != effective_deadline
            or not isinstance(reason, str)
            or not reason.strip()
        ):
            return None
        latest = {
            "event_id": str(claim["tail_event_id"]),
            "authorization_revision": authorization_revision,
            "extended_deadline": new_deadline.isoformat(),
        }
    else:
        return None
    return {
        "approved_deadline": frozen.isoformat(),
        "effective_deadline": effective_deadline.isoformat(),
        "latest_extension": latest,
    }


def confirmed_followup_control(
    connection: Connection,
    actor: AuthorizedStaff,
    appointment_id: UUID,
    outer_revision: int | None = None,
) -> dict | None:
    """Action-specific extension tokens for this visible claim, without Visit content."""
    statement = text("""
                SELECT c.id, c.source_visit_id, c.revision AS claim_revision,
                       c.state, c.approved_deadline,
                       v.clinical_revision AS visit_revision,
                       v.doctor_staff_id AS source_doctor_id,
                       s.source_revision AS source_decision_revision,
                       s.provenance_state, s.decision, s.decision_actor_role,
                       a.status AS source_status, a.service_type AS source_type,
                       a.classification AS source_classification,
                       a.id AS source_appointment_id, a.revision AS source_appointment_revision,
                       (c.patient_id=v.patient_id AND c.doctor_staff_id=v.doctor_staff_id
                        AND c.source_appointment_id=a.id)
                        AS claim_matches,
                       (s.visit_id IS NULL OR (s.appointment_id=a.id AND s.patient_id=v.patient_id
                        AND s.doctor_staff_id=v.doctor_staff_id)) AS source_ledger_matches,
                       (a.patient_id = v.patient_id AND a.doctor_staff_id = v.doctor_staff_id
                        AND a.doctor_staff_id = (SELECT id FROM public.staff_accounts
                            WHERE organization_id=c.organization_id AND role='DOCTOR_OWNER'
                              AND enabled AND verified)) AS source_matches,
                       (t.patient_id = v.patient_id AND t.doctor_staff_id = v.doctor_staff_id
                        AND t.service_type = 'FOLLOW_UP'
                        AND t.status IN ('Booked','Waiting','In Examination')) AS target_matches,
                       (SELECT (completed_at AT TIME ZONE 'Africa/Cairo')::date
                        FROM public.completion_attestations ca
                        WHERE ca.organization_id=c.organization_id AND ca.visit_id=v.id
                          AND ca.appointment_id=a.id AND ca.examination_occurred)
                        AS completion_date,
                       (SELECT max(new_deadline) FROM public.followup_authorization_events e
                        WHERE e.organization_id=c.organization_id AND e.claim_id=c.id
                          AND e.kind IN ('NEW_DATE','EXTENSION')) AS event_deadline,
                       (SELECT max(extended_deadline) FROM public.followup_extensions e
                        WHERE e.organization_id=c.organization_id AND e.claim_id=c.id)
                        AS legacy_deadline,
                       (SELECT max(authorization_revision)
                        FROM public.followup_authorization_events e
                        WHERE e.organization_id=c.organization_id AND e.claim_id=c.id)
                        AS authorization_revision,
                       t.revision AS target_revision,
                       t.classification AS target_classification,
                       t.lane AS target_lane,
                       t.status AS target_status,
                       EXISTS (SELECT 1 FROM public.appointment_price_snapshots ps
                        WHERE ps.organization_id=c.organization_id
                          AND ps.appointment_id=t.id
                          AND ps.entitlement_provenance=c.policy_snapshot)
                        AS price_provenance_matches,
                       h.revision AS followup_revision,
                        ext.extension_id,
                        ext.extension_deadline,
                        t.id AS target_appointment_id,
                        tail.id AS tail_event_id,
                        tail.kind AS tail_kind,
                        tail.new_deadline AS tail_new_deadline,
                        tail.prior_deadline AS tail_prior_deadline,
                        tail.authorization_revision AS tail_authorization_revision,
                        tail.claim_revision AS tail_claim_revision,
                        tail.appointment_id AS tail_appointment_id,
                        tail.source_visit_id AS tail_source_visit_id,
                        tail.appointment_revision AS tail_appointment_revision,
                        tail.reason AS tail_reason
                FROM public.followup_claims c
                JOIN public.visits v
                  ON v.organization_id=c.organization_id AND v.id=c.source_visit_id
                JOIN public.appointments a
                  ON a.organization_id=v.organization_id AND a.id=v.appointment_id
                JOIN public.appointments t
                  ON t.organization_id=c.organization_id AND t.id=c.appointment_id
                LEFT JOIN public.followup_source_state s
                  ON s.organization_id=v.organization_id AND s.visit_id=v.id
                JOIN public.clinic_policy_heads h
                  ON h.organization_id=c.organization_id AND h.kind='FOLLOWUP'
                LEFT JOIN LATERAL (
                    SELECT e.id AS extension_id, e.new_deadline AS extension_deadline
                    FROM public.followup_authorization_events e
                    WHERE e.organization_id=c.organization_id AND e.claim_id=c.id
                      AND e.appointment_id=t.id AND e.source_visit_id=v.id
                      AND e.kind='EXTENSION'
                      AND e.authorization_revision = (
                          SELECT max(e2.authorization_revision)
                          FROM public.followup_authorization_events e2
                          WHERE e2.organization_id=c.organization_id AND e2.claim_id=c.id)
                      AND e.claim_revision=c.revision
                      AND e.appointment_revision<=t.revision
                      AND e.new_deadline>=e.prior_deadline
                      AND e.reason IS NOT NULL AND btrim(e.reason)<>''
                      AND e.new_deadline>c.approved_deadline
                    LIMIT 1
                ) ext ON true
                LEFT JOIN LATERAL (
                    SELECT e.id AS tail_event_id, e.kind AS tail_kind,
                           e.new_deadline AS tail_new_deadline,
                           e.prior_deadline AS tail_prior_deadline,
                           e.authorization_revision AS tail_authorization_revision,
                           e.claim_revision AS tail_claim_revision,
                           e.appointment_id AS tail_appointment_id,
                           e.source_visit_id AS tail_source_visit_id,
                           e.appointment_revision AS tail_appointment_revision,
                           e.reason AS tail_reason
                    FROM public.followup_authorization_events e
                    WHERE e.organization_id=c.organization_id AND e.claim_id=c.id
                    ORDER BY e.authorization_revision DESC LIMIT 1
                ) tail ON true
                WHERE c.organization_id=:tenant AND c.appointment_id=:appointment
            """)
    params = {"tenant": actor.organization_id, "appointment": appointment_id}
    snapshot = connection.execute(statement, params).mappings().one_or_none()
    claim = snapshot
    if claim is None:
        return None
    legacy_fallback = claim["source_decision_revision"] is None
    if legacy_fallback:
        proof = connection.scalar(
            text("SELECT public.b10_operational_source_proof(:tenant, :visit)"),
            {"tenant": actor.organization_id, "visit": claim["source_visit_id"]},
        )
        if not isinstance(proof, dict) or proof.get("state") not in (
            "VERIFIED",
            "ANCESTRY_UNKNOWN",
        ):
            raise ContractError(503)
        claim = {
            **claim,
            "source_decision_revision": 0,
            "provenance_state": proof["state"],
            "decision": proof.get("decision"),
            "decision_actor_role": proof.get("actor_role"),
        }
    decision = claim["decision"]
    restriction = (
        claim["decision_actor_role"] == "DOCTOR_OWNER"
        and isinstance(decision, dict)
        and decision.get("kind") in ("OPTED_OUT", "DEADLINE")
    )
    effective_deadline = max(
        value
        for value in (
            claim["approved_deadline"],
            claim["event_deadline"],
            claim["legacy_deadline"],
        )
        if value is not None
    )
    doctor_deadline = (
        _approved_deadline(claim["completion_date"], decision, 7)
        if restriction
        and decision.get("kind") == "DEADLINE"
        and claim["completion_date"]
        else None
    )
    source_eligible = (
        claim["source_status"] == "Completed"
        and claim["source_type"] == "NEW_EXAMINATION"
        and claim["source_classification"] in ("ROUTINE", "URGENT", "EMERGENCY")
        and claim["source_matches"] is True
        and claim["target_matches"] is True
        and claim["completion_date"] is not None
        and (
            actor.role != "DOCTOR_OWNER" or actor.staff_id == claim["source_doctor_id"]
        )
    )
    # T009 evidence is independent of can_extend: only the frozen claim deadline
    # and the lateral current-extension candidate from the same statement.
    evidence_eligible = (
        claim["state"] == "ACTIVE"
        and claim["provenance_state"] == "VERIFIED"
        and source_eligible
        and claim["target_status"] in ("Booked", "Waiting")
        and claim["target_classification"] == "ROUTINE"
        and claim["target_lane"] == "MAIN"
        and claim["claim_matches"] is True
        and claim["source_ledger_matches"] is True
        and claim["price_provenance_matches"] is True
        and claim["approved_deadline"] is not None
        and (outer_revision is None or claim["target_revision"] == outer_revision)
    )
    # T013 dedicated evidence covers Booked, Waiting and In Examination;
    # T009 keeps its narrower Booked/Waiting MAIN/ROUTINE predicate above.
    c2_eligible = (
        claim["state"] == "ACTIVE"
        and claim["provenance_state"] == "VERIFIED"
        and source_eligible
        and claim["target_status"] in ("Booked", "Waiting", "In Examination")
        and claim["claim_matches"] is True
        and claim["source_ledger_matches"] is True
        and claim["price_provenance_matches"] is True
        and isinstance(claim["approved_deadline"], date)
        and (outer_revision is None or claim["target_revision"] == outer_revision)
    )
    if legacy_fallback and (evidence_eligible or c2_eligible):
        # Legacy proof is a separate statement: bind it to the entire original read.
        recheck = connection.execute(statement, params).mappings().one_or_none()
        unchanged = recheck == snapshot
        evidence_eligible = evidence_eligible and unchanged
        c2_eligible = c2_eligible and unchanged
    authorization_revision = claim["authorization_revision"] or 0
    extension_evidence = (
        _extension_evidence(claim, authorization_revision, effective_deadline)
        if c2_eligible
        else None
    )
    frozen_deadline = claim["approved_deadline"]
    return {
        "source_visit_id": str(claim["source_visit_id"]),
        "claim_id": str(claim["id"]),
        "claim_revision": claim["claim_revision"],
        "authorization_revision": authorization_revision,
        "source_decision_revision": claim["source_decision_revision"],
        "visit_revision": claim["visit_revision"],
        "followup_revision": claim["followup_revision"],
        "decision_kind": (
            "ANCESTRY_UNKNOWN"
            if claim["provenance_state"] != "VERIFIED"
            else decision.get("kind")
            if isinstance(decision, dict)
            else "NO_DECISION"
        ),
        "decision_deadline_date": (
            decision.get("deadline_date") if isinstance(decision, dict) else None
        ),
        "decision_actor_role": claim["decision_actor_role"],
        "approved_deadline": (
            frozen_deadline.isoformat()
            if hasattr(frozen_deadline, "isoformat")
            else frozen_deadline
        )
        if evidence_eligible
        else None,
        "current_extension": (
            {
                "event_id": str(claim["extension_id"]),
                "extended_deadline": (
                    claim["extension_deadline"].isoformat()
                    if hasattr(claim["extension_deadline"], "isoformat")
                    else claim["extension_deadline"]
                ),
            }
            if evidence_eligible and claim["extension_id"] is not None
            else None
        ),
        "extension_evidence": extension_evidence,
        "can_extend": (
            claim["state"] == "ACTIVE"
            and claim["provenance_state"] == "VERIFIED"
            and source_eligible
            and effective_deadline < date.max
            and not (isinstance(decision, dict) and decision.get("kind") == "OPTED_OUT")
            and (
                actor.role == "DOCTOR_OWNER"
                or not restriction
                or (
                    doctor_deadline is not None and effective_deadline < doctor_deadline
                )
            )
        ),
    }


def _cursor_signature(secret: str, scope: bytes, identifier: bytes) -> bytes:
    return hmac.digest(
        secret.encode(), b"B09:appointments:" + scope + identifier, "sha256"
    )


def _after(cursor: str | None, secret: str, scope: bytes) -> UUID | None:
    if cursor is None:
        return None
    try:
        decoded = base64.b64decode(cursor, altchars=b"-_", validate=True)
    except (ValueError, binascii.Error) as invalid:
        raise ContractError(422) from invalid
    if len(decoded) != 48 or not hmac.compare_digest(
        decoded[16:], _cursor_signature(secret, scope, decoded[:16])
    ):
        raise ContractError(422)
    return UUID(bytes=decoded[:16])


def _collection_projections(connection: Connection, rows) -> list[dict]:
    if not rows:
        return []
    ids = [row["id"] for row in rows]
    names = connection.execute(
        text(
            "SELECT appointment_id, patient_name FROM "
            "public.f01_appointment_collection_patient_names(CAST(:ids AS uuid[]))"
        ),
        {"ids": ids},
    ).all()
    by_id = dict(names)
    if (
        len(names) != len(ids)
        or by_id.keys() != set(ids)
        or any(not isinstance(name, str) or not name.strip() for name in by_id.values())
    ):
        raise ContractError(503)
    return [dict(_projection(row), patient_name=by_id[row["id"]]) for row in rows]


def list_appointments(
    connection: Connection, actor: AuthorizedStaff, query: AppointmentQuery, secret: str
) -> dict:
    if actor.role not in ("DOCTOR_OWNER", "RECEPTIONIST"):
        raise ContractError(403)
    scope = hashlib.sha256(
        json.dumps(
            [
                str(actor.organization_id),
                actor.role,
                query.model_dump(mode="json", exclude={"cursor"}),
            ],
            sort_keys=True,
            ensure_ascii=False,
        ).encode()
    ).digest()
    after = _after(query.cursor, secret, scope)
    statement = _appointment_statement(actor)
    for name in ("patient_id", "service_date", "status", "lane"):
        selected = getattr(query, name)
        if selected is not None:
            statement = statement.where(appointments.c[name] == selected)
    if after is not None:
        statement = statement.where(appointments.c.id > after)
    rows = (
        connection.execute(statement.order_by(appointments.c.id).limit(query.limit + 1))
        .mappings()
        .all()
    )
    selected_rows = rows[: query.limit]
    next_cursor = None
    if len(rows) > query.limit:
        last = selected_rows[-1]["id"].bytes
        next_cursor = base64.urlsafe_b64encode(
            last + _cursor_signature(secret, scope, last)
        ).decode()
    return {
        "items": _collection_projections(connection, selected_rows),
        "next_cursor": next_cursor,
    }
