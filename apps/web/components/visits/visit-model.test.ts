import assert from "node:assert/strict";
import { test } from "node:test";
import {
  changedClinicalFields, draftFromVisit, extensionReadbackMatches,
  isPriorDayOpen, readVisitDetail, terminalRevisions,
  type AppointmentContext, type ExtensionReceipt, type VisitDetail,
} from "./visit-model.ts";

const VISIT_ID = "00000000-0000-4000-8000-000000000001";
const operational = {
  visit_id: VISIT_ID,
  appointment_id: "00000000-0000-4000-8000-000000000002",
  status: "In Examination",
  visit_revision: 3,
  appointment_revision: 5,
  patient_id: "00000000-0000-4000-8000-000000000003",
  doctor_staff_id: "00000000-0000-4000-8000-000000000004",
  service_date: "2026-12-28",
  admitted_at: "2026-12-28T08:00:00Z",
  completion_attestation: null,
  claim_revision: null,
  source_decision_revision: null,
  followup_revision: null,
  authorization_revision: null,
  source_visit_id: null,
};
const clinical = {
  examination: "Synthetic examination", findings: null, diagnosis: "Synthetic diagnosis",
  medical_notes: null, treatment: null, tests: null, recommendation: null,
};

test("receptionist projection with narrative keys is rejected whole", () => {
  const visit = readVisitDetail(operational, VISIT_ID, false);
  assert.equal(visit.clinical, null);
  assert.throws(() => readVisitDetail({ ...operational, ...clinical }, VISIT_ID, false));
  assert.throws(() => readVisitDetail(operational, VISIT_ID, true));
});

test("changed fields distinguish untouched, edited and intentionally cleared", () => {
  const visit = readVisitDetail({ ...operational, ...clinical }, VISIT_ID, true);
  const draft = draftFromVisit(visit);
  assert.deepEqual(changedClinicalFields(visit, draft), {});
  draft.diagnosis = "";
  draft.findings = "New finding";
  assert.deepEqual(changedClinicalFields(visit, draft), {
    diagnosis: null, findings: "New finding",
  });
});

test("terminal revisions include the claim family only when a claim is bound", () => {
  const visit = readVisitDetail(operational, VISIT_ID, false) as VisitDetail;
  assert.deepEqual(terminalRevisions(visit), {
    expected_appointment_revision: 5, expected_visit_revision: 3,
  });
  const claimed = {
    ...visit, claim_revision: 2, source_decision_revision: 1,
    followup_revision: 4, authorization_revision: 7,
  };
  assert.deepEqual(terminalRevisions(claimed), {
    expected_appointment_revision: 5, expected_visit_revision: 3,
    expected_claim_revision: 2, expected_source_decision_revision: 1,
    expected_followup_revision: 4, expected_authorization_revision: 7,
  });
});

test("prior-day label requires a confirmed server Cairo date", () => {
  const visit = readVisitDetail(operational, VISIT_ID, false);
  assert.equal(isPriorDayOpen(visit, null), false);
  assert.equal(isPriorDayOpen(visit, "2026-12-28"), false);
  assert.equal(isPriorDayOpen(visit, "2026-12-29"), true);
  assert.equal(isPriorDayOpen({ ...visit, status: "Completed" }, "2026-12-29"), false);
});

test("extension readback matches the confirmed claim, not the source visit", () => {
  const receipt: ExtensionReceipt = {
    visit_id: VISIT_ID,
    appointment_id: "00000000-0000-4000-8000-000000000010",
    extended_deadline: "2027-01-08", revision: 1,
    claim_id: "00000000-0000-4000-8000-000000000011", claim_revision: 2,
    authorization_revision: 1, source_decision_revision: 3,
    visit_revision: 3, followup_revision: 4, appointment_revision: 5,
    event_id: "00000000-0000-4000-8000-000000000012",
    actor_role: "RECEPTIONIST",
  };
  const context: AppointmentContext = {
    id: receipt.appointment_id,
    patient_id: "00000000-0000-4000-8000-000000000003",
    doctor_staff_id: "00000000-0000-4000-8000-000000000004",
    service_date: "2026-12-29", status: "Booked", service_type: "FOLLOW_UP",
    classification: "ROUTINE", lane: "MAIN", number: 1, revision: 5,
    decision_control: null,
    followup_control: {
      source_visit_id: VISIT_ID, claim_id: receipt.claim_id,
      claim_revision: 2, authorization_revision: 1,
      source_decision_revision: 3, visit_revision: 3, followup_revision: 4,
      decision_kind: "DEFAULT", decision_deadline_date: null,
      decision_actor_role: "DOCTOR_OWNER", can_extend: true,
      approved_deadline: "2027-01-05",
      current_extension: {
        event_id: receipt.event_id, extended_deadline: "2027-01-08",
      },
    },
  };
  assert.equal(extensionReadbackMatches(context, receipt, "2027-01-05"), true);
  // Frozen terms moved, extension absent, or stale authorization: no match.
  assert.equal(extensionReadbackMatches(context, receipt, "2027-01-06"), false);
  const noExtension = {
    ...context,
    followup_control: { ...context.followup_control!, current_extension: null },
  };
  assert.equal(extensionReadbackMatches(noExtension, receipt, "2027-01-05"), false);
  const stale = {
    ...context,
    followup_control: { ...context.followup_control!, authorization_revision: 0 },
  };
  assert.equal(extensionReadbackMatches(stale, receipt, "2027-01-05"), false);
});
