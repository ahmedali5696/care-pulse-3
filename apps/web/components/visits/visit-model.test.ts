import assert from "node:assert/strict";
import { test } from "node:test";
import {
  beginGuardLoad, changedClinicalFields, clinicalEditPatch, conflictActionAllowed,
  corroboratedTerminalTransition, createVisitSnapshotGuard, decisionControlKey, draftFromVisit,
  extensionReadbackMatches, extensionSettlement, guardAllowsDispatch,
  guardAllowsReplay, guardMatchesVisit, invalidateGuard, isDeniedTargetError, isPriorDayOpen,
  MalformedReceiptError,
  publishGuardSnapshot, readAppointmentContext, readClinicalReceipt, readExtensionEvidence,
  readExtensionReceipt, readTerminalReceipt, readVisitDetail, reconcileClinicalEdits,
  sourceAppointmentCoherent, terminalRevisions,
  visitRevisionKey, visitTargetKey,
  type AppointmentContext, type ClinicalField, type DecisionControl, type ExtensionEvidence,
  type ExtensionReceipt, type VisitDetail,
} from "./visit-model.ts";

const VISIT_ID = "00000000-0000-4000-8000-000000000001";
const TARGET_ID = "00000000-0000-4000-8000-000000000010";
const CLAIM_ID = "00000000-0000-4000-8000-000000000011";
const EVENT_ID = "00000000-0000-4000-8000-000000000012";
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

function extensionReceipt(overrides: Partial<ExtensionReceipt> = {}): ExtensionReceipt {
  return {
    visit_id: VISIT_ID, appointment_id: TARGET_ID,
    extended_deadline: "2027-01-08", revision: 2,
    claim_id: CLAIM_ID, claim_revision: 2,
    authorization_revision: 2, source_decision_revision: 3,
    visit_revision: 3, followup_revision: 4, appointment_revision: 5,
    event_id: EVENT_ID, actor_role: "RECEPTIONIST", ...overrides,
  };
}

function extensionEvidence(overrides: Partial<ExtensionEvidence> = {}): ExtensionEvidence {
  return {
    approved_deadline: "2027-01-05", effective_deadline: "2027-01-08",
    latest_extension: {
      event_id: EVENT_ID, authorization_revision: 2, extended_deadline: "2027-01-08",
    },
    ...overrides,
  };
}

function contextWith(
  evidence: ExtensionEvidence | null | undefined,
  overrides: Partial<NonNullable<AppointmentContext["followup_control"]>> = {},
  appointment: Partial<AppointmentContext> = {},
): AppointmentContext {
  const control = {
    source_visit_id: VISIT_ID, claim_id: CLAIM_ID,
    claim_revision: 2, authorization_revision: 2,
    source_decision_revision: 3, visit_revision: 3, followup_revision: 4,
    decision_kind: "DEFAULT", decision_deadline_date: null,
    decision_actor_role: "DOCTOR_OWNER", can_extend: true,
    approved_deadline: "2027-01-05",
    current_extension: { event_id: EVENT_ID, extended_deadline: "2027-01-08" },
    ...(evidence === undefined ? {} : { extension_evidence: evidence }),
    ...overrides,
  };
  return {
    id: TARGET_ID,
    patient_id: "00000000-0000-4000-8000-000000000003",
    doctor_staff_id: "00000000-0000-4000-8000-000000000004",
    service_date: "2026-12-29", status: "Booked", service_type: "FOLLOW_UP",
    classification: "ROUTINE", lane: "MAIN", number: 1, revision: 5,
    history: [],
    decision_control: null,
    followup_control: control as NonNullable<AppointmentContext["followup_control"]>,
    ...appointment,
  };
}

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

test("authored edits survive disjoint refreshes, retire on convergence and conflict on divergence", () => {
  const initial = readVisitDetail({ ...operational, ...clinical }, VISIT_ID, true);
  const edits = {
    diagnosis: { baseline: "Synthetic diagnosis", intent: "Doctor diagnosis" },
    findings: { baseline: null, intent: "Doctor finding" },
    treatment: { baseline: null, intent: "Synthetic treatment" },
    examination: { baseline: "Synthetic examination", intent: null },
  };
  // Disjoint refresh (the other Doctor changed only tests): every authored
  // edit, including the intentional clear, survives with no conflict.
  const disjoint = readVisitDetail({
    ...operational, ...clinical, visit_revision: 4, tests: "Other tests",
  }, VISIT_ID, true);
  let step = reconcileClinicalEdits(disjoint, edits);
  assert.deepEqual(step.conflicts, []);
  assert.deepEqual(step.edits, edits);
  assert.deepEqual(clinicalEditPatch(step.edits, step.conflicts), {
    diagnosis: "Doctor diagnosis", findings: "Doctor finding",
    treatment: "Synthetic treatment", examination: null,
  });
  // First overlap: the edit is kept (baseline and intent) and blocks the save.
  const overlap = readVisitDetail({
    ...operational, ...clinical, visit_revision: 5,
    findings: "Other Doctor finding", treatment: "Synthetic treatment",
  }, VISIT_ID, true);
  step = reconcileClinicalEdits(overlap, step.edits);
  assert.deepEqual(step.conflicts, ["findings"]);
  assert.deepEqual(step.edits.findings, edits.findings);
  assert.equal(step.edits.treatment, undefined);
  assert.deepEqual(clinicalEditPatch(step.edits, step.conflicts), {
    diagnosis: "Doctor diagnosis", examination: null,
  });
  // Repeated identical refresh keeps the unresolved edit and conflict.
  step = reconcileClinicalEdits(overlap, step.edits);
  assert.deepEqual(step.conflicts, ["findings"]);
  assert.deepEqual(step.edits.findings, edits.findings);
  // Subsequent divergence still keeps the original intent under a fresh choice.
  const diverged = readVisitDetail({
    ...operational, ...clinical, visit_revision: 6, findings: "Third finding",
  }, VISIT_ID, true);
  step = reconcileClinicalEdits(diverged, step.edits);
  assert.deepEqual(step.conflicts, ["findings"]);
  assert.deepEqual(step.edits.findings, edits.findings);
  // "Keep my edit" rebases the intent against the currently verified value.
  const rebased = {
    ...step.edits, findings: { baseline: "Third finding", intent: "Doctor finding" },
  };
  step = reconcileClinicalEdits(diverged, rebased);
  assert.deepEqual(step.conflicts, []);
  assert.deepEqual(clinicalEditPatch(step.edits, step.conflicts), {
    diagnosis: "Doctor diagnosis", examination: null, findings: "Doctor finding",
  });
  // A further divergence after resolution requires a fresh choice again.
  const changedAgain = readVisitDetail({
    ...operational, ...clinical, visit_revision: 7, findings: "Fourth finding",
  }, VISIT_ID, true);
  step = reconcileClinicalEdits(changedAgain, step.edits);
  assert.deepEqual(step.conflicts, ["findings"]);
  assert.equal(clinicalEditPatch(step.edits, step.conflicts).findings, undefined);
  // Convergence (server now holds the intent) retires the edit; reverting to
  // the baseline likewise leaves nothing to save.
  const converged = readVisitDetail({
    ...operational, ...clinical, visit_revision: 8, findings: "Doctor finding",
  }, VISIT_ID, true);
  step = reconcileClinicalEdits(converged, step.edits);
  assert.deepEqual(step.conflicts, []);
  assert.equal(step.edits.findings, undefined);
  const reverted = reconcileClinicalEdits(initial, {
    diagnosis: { baseline: "Synthetic diagnosis", intent: "Synthetic diagnosis" },
  });
  assert.deepEqual(reverted, { edits: {}, conflicts: [] });
});

test("clinical edit patch preserves an explicit clear and omits untouched fields", () => {
  const edits: Partial<Record<ClinicalField, { baseline: string | null; intent: string | null }>> = {
    diagnosis: { baseline: "Synthetic diagnosis", intent: null },
    examination: { baseline: "Synthetic examination", intent: "Synthetic examination" },
  };
  assert.deepEqual(clinicalEditPatch(edits, []), { diagnosis: null });
});

test("extension evidence enforces nested allowlists, canonical dates and enclosing revision", () => {
  assert.deepEqual(readExtensionEvidence(extensionEvidence(), 2), extensionEvidence());
  assert.equal(readExtensionEvidence({ ...extensionEvidence(), injected: true }, 2), null);
  assert.equal(readExtensionEvidence(extensionEvidence(), 1), null);
  assert.equal(readExtensionEvidence(extensionEvidence({
    latest_extension: { event_id: EVENT_ID, authorization_revision: 2, extended_deadline: "2027-01-07" },
  }), 2), null);
  assert.equal(readExtensionEvidence(extensionEvidence({ latest_extension: null }), 2), null);
  assert.equal(readExtensionEvidence(extensionEvidence({ latest_extension: null }), 5), null);
  assert.equal(readExtensionEvidence(extensionEvidence({ latest_extension: null }), 1)?.latest_extension, null);
  assert.equal(readExtensionEvidence(extensionEvidence({ latest_extension: null }), 0)?.latest_extension, null);
  assert.equal(readExtensionEvidence(extensionEvidence({
    approved_deadline: "2027-02-30",
  }), 2), null);
  // Event IDs are canonical lowercase: an uppercase UUID is malformed
  // evidence, never a distinct event by casing alone.
  assert.equal(readExtensionEvidence(extensionEvidence({
    latest_extension: {
      event_id: "00000000-0000-4000-8000-00000000001A",
      authorization_revision: 2, extended_deadline: "2027-01-08",
    },
  }), 2), null);
  // Missing C2-only key leaves the confirmed target usable with unavailable extension controls.
  const older = readAppointmentContext(contextWith(undefined), TARGET_ID);
  assert.equal(older.followup_control?.extension_evidence, null);
  assert.equal(readAppointmentContext({
    ...older, followup_control: { ...older.followup_control, extension_evidence: null },
  }, TARGET_ID).followup_control?.extension_evidence, null);
  // Terminal-history fields are retained for settlement corroboration and
  // malformed history denies the whole context.
  const withHistory = readAppointmentContext({
    ...older,
    history: [{ action: "STATUS", old_status: "In Examination",
      new_status: "Completed", new_service_date: "2026-12-29",
      appointment_revision: 6 }],
  }, TARGET_ID);
  assert.deepEqual(withHistory.history, [{ action: "STATUS",
    old_status: "In Examination", new_status: "Completed",
    new_service_date: "2026-12-29", appointment_revision: 6 }]);
  assert.throws(() => readAppointmentContext({
    ...older, history: [{ action: "STATUS", old_status: "In Examination",
      new_status: "Completed", new_service_date: "2026-02-30",
      appointment_revision: 6 }],
  }, TARGET_ID));
  assert.throws(() => readAppointmentContext({
    ...older, history: [{ action: "STATUS", new_status: "Completed",
      new_service_date: "2026-12-29", appointment_revision: 6 }],
  }, TARGET_ID));
});

test("extension receipt binds the exact captured Claim ID and actor role", () => {
  const expected = {
    visitId: VISIT_ID, appointmentId: TARGET_ID, claimId: CLAIM_ID,
    actorRole: "RECEPTIONIST" as const, deadline: "2027-01-08",
    claimRevision: 2, authorizationRevision: 1, sourceDecisionRevision: 3,
    visitRevision: 3, followupRevision: 4, appointmentRevision: 5,
  };
  assert.equal(readExtensionReceipt(extensionReceipt(), expected).event_id, EVENT_ID);
  assert.throws(() => readExtensionReceipt(
    extensionReceipt({ claim_id: "00000000-0000-4000-8000-000000000099" }), expected));
  assert.throws(() => readExtensionReceipt(extensionReceipt({ actor_role: "DOCTOR_OWNER" }), expected));
  // A casing-only Event ID variant is a malformed receipt, and malformed
  // receipts are never definitive identity denials.
  assert.throws(() => readExtensionReceipt(
    extensionReceipt({ event_id: "00000000-0000-4000-8000-00000000001A" }), expected),
    MalformedReceiptError);
});

test("malformed clinical and terminal receipts are unresolved, not identity denials", () => {
  const visit = readVisitDetail({ ...operational, ...clinical }, VISIT_ID, true);
  const badClinical = {
    appointment_id: operational.appointment_id, appointment_revision: 5,
    status: "In Examination", visit_id: VISIT_ID, visit_revision: 99,
  };
  assert.throws(() => readClinicalReceipt(badClinical, visit), MalformedReceiptError);
  assert.throws(
    () => readTerminalReceipt({ ...badClinical, claim_revision: null }, visit, false),
    (error: unknown) => error instanceof MalformedReceiptError && !isDeniedTargetError(error));
});

test("extension readback matches the exact event at equal revision and a verified later tail", () => {
  const receipt = extensionReceipt();
  const context = contextWith(extensionEvidence());
  assert.equal(extensionReadbackMatches(context, receipt, "2027-01-05", CLAIM_ID), true);
  assert.equal(extensionReadbackMatches(context, receipt, "2027-01-06", CLAIM_ID), false);
  assert.equal(extensionReadbackMatches(context, receipt, "2027-01-05",
    "00000000-0000-4000-8000-000000000099"), false);
  const mismatchedEvent = contextWith(extensionEvidence({
    latest_extension: {
      event_id: "00000000-0000-4000-8000-000000000099",
      authorization_revision: 2, extended_deadline: "2027-01-08",
    },
  }));
  assert.equal(extensionReadbackMatches(mismatchedEvent, receipt, "2027-01-05", CLAIM_ID), false);
  const later = contextWith(extensionEvidence({
    effective_deadline: "2027-01-09",
    latest_extension: {
      event_id: "00000000-0000-4000-8000-000000000099",
      authorization_revision: 3, extended_deadline: "2027-01-09",
    },
  }), { authorization_revision: 3 });
  assert.equal(extensionReadbackMatches(later, receipt, "2027-01-05", CLAIM_ID), true);
  const noExtension = contextWith(extensionEvidence({ latest_extension: null }));
  assert.equal(extensionReadbackMatches(noExtension, receipt, "2027-01-05", CLAIM_ID), false);
});

test("extension settlement distinguishes current, historical and unresolved readback", () => {
  const receipt = extensionReceipt();
  const visit = readVisitDetail({ ...operational, ...clinical }, VISIT_ID, true);
  const input = {
    visit, claimId: CLAIM_ID, frozenApprovedDeadline: "2027-01-05", receipt,
  };
  assert.equal(extensionSettlement({ ...input, target: contextWith(extensionEvidence()) }), "current");
  // Admitted target: the legacy outer deadline is null; the dedicated
  // evidence carries the frozen deadline and the exact event.
  assert.equal(extensionSettlement({
    ...input,
    target: contextWith(extensionEvidence(),
      { approved_deadline: null, current_extension: null },
      { status: "In Examination" }),
  }), "current");
  assert.equal(extensionSettlement({
    ...input, target: contextWith(null, { claim_revision: 3 }),
  }), "unresolved");
  // Contradictory dedicated frozen deadline: unresolved, never a settlement.
  assert.equal(extensionSettlement({
    ...input,
    target: contextWith(extensionEvidence({ approved_deadline: "2027-01-06" })),
  }), "unresolved");
  // Terminal target with null legacy/dedicated evidence: settlement needs
  // the exact retained claim, one-step claim advance, newer revision and
  // the corroborating terminal-history row at that revision.
  const terminalHistory = [{
    action: "STATUS", old_status: "In Examination", new_status: "Completed",
    new_service_date: "2026-12-29", appointment_revision: 6,
  }];
  assert.equal(extensionSettlement({
    ...input,
    target: contextWith(null,
      { claim_revision: 3, approved_deadline: null, current_extension: null },
      { status: "Completed", revision: 6, history: terminalHistory }),
  }), "historical");
  assert.equal(extensionSettlement({
    ...input,
    target: contextWith(extensionEvidence({ approved_deadline: "2027-01-06" }),
      { claim_revision: 3, approved_deadline: null, current_extension: null },
      { status: "Completed", revision: 6, history: terminalHistory }),
  }), "unresolved");
  assert.equal(extensionSettlement({
    ...input,
    target: contextWith(null,
      { claim_revision: 3, approved_deadline: null, current_extension: null },
      { status: "Completed", revision: 6 }),
  }), "unresolved");
  assert.equal(extensionSettlement({
    ...input,
    target: contextWith(null,
      { claim_revision: 3, approved_deadline: null, current_extension: null },
      { status: "Cancelled", revision: 6, history: [{
        ...terminalHistory[0], new_status: "Cancelled",
        action: "DOCTOR_EXCEPTION", old_status: "In Examination",
      }] }),
  }), "historical");
  assert.equal(extensionSettlement({
    ...input,
    target: contextWith(null,
      { claim_revision: 3, approved_deadline: null, current_extension: null },
      { status: "Cancelled", revision: 6, history: [{
        ...terminalHistory[0], new_status: "Cancelled", action: "STATUS",
        old_status: "Booked",
      }] }),
  }), "historical");
  assert.equal(extensionSettlement({
    ...input,
    target: contextWith(null,
      { claim_revision: 3, approved_deadline: null, current_extension: null },
      { status: "Completed", revision: 6, history: [{
        ...terminalHistory[0], new_service_date: "2026-12-28",
      }] }),
  }), "unresolved");
  // Lawful terminal history requires the exact action, prior status and
  // target revision; fabricated or impossible transitions stay unresolved.
  assert.equal(extensionSettlement({
    ...input,
    target: contextWith(null,
      { claim_revision: 3, approved_deadline: null, current_extension: null },
      { status: "Completed", revision: 6, history: [{
        ...terminalHistory[0], action: "COMPLETE_VISIT",
      }] }),
  }), "unresolved");
  assert.equal(extensionSettlement({
    ...input,
    target: contextWith(null,
      { claim_revision: 3, approved_deadline: null, current_extension: null },
      { status: "Completed", revision: 6, history: [{
        ...terminalHistory[0], old_status: "Booked",
      }] }),
  }), "unresolved");
  // No-show history corroborates a terminal release exactly like Completed
  // and Cancelled; a contradicted history row stays unresolved.
  assert.equal(extensionSettlement({
    ...input,
    target: contextWith(null,
      { claim_revision: 3, approved_deadline: null, current_extension: null },
      { status: "No-show", revision: 6, history: [{
        ...terminalHistory[0], new_status: "No-show", action: "STATUS",
        old_status: "Booked",
      }] }),
  }), "historical");
  assert.equal(extensionSettlement({
    ...input,
    target: contextWith(null,
      { claim_revision: 3, approved_deadline: null, current_extension: null },
      { status: "No-show", revision: 6, history: [{
        ...terminalHistory[0], new_status: "Cancelled", action: "STATUS",
        old_status: "Booked",
      }] }),
  }), "unresolved");
  assert.equal(extensionSettlement({
    ...input, target: contextWith(null, {}, { status: "In Examination", revision: 6 }),
  }), "unresolved");
  assert.equal(extensionSettlement({
    ...input, target: contextWith(extensionEvidence(), { approved_deadline: "2027-01-06" }),
  }), "unresolved");
  // A later covering EXTENSION event settles current only when distinct and
  // covering; the same event, a lower deadline or a changed claim never do.
  const later = contextWith(extensionEvidence({
    effective_deadline: "2027-01-10",
    latest_extension: {
      event_id: "00000000-0000-4000-8000-000000000099",
      authorization_revision: 3, extended_deadline: "2027-01-10",
    },
  }), { authorization_revision: 3 });
  assert.equal(extensionSettlement({ ...input, target: later }), "current");
  assert.equal(extensionSettlement({
    ...input,
    target: contextWith(extensionEvidence({
      effective_deadline: "2027-01-10",
      latest_extension: {
        event_id: "00000000-0000-4000-8000-000000000099",
        authorization_revision: 3, extended_deadline: "2027-01-07",
      },
    }), { authorization_revision: 3 }),
  }), "unresolved");
  assert.equal(extensionSettlement({
    ...input,
    target: contextWith(extensionEvidence({
      latest_extension: {
        event_id: EVENT_ID, authorization_revision: 3, extended_deadline: "2027-01-10",
      },
    }), { authorization_revision: 3 }),
  }), "unresolved");
  assert.equal(extensionSettlement({
    ...input,
    target: contextWith(extensionEvidence(), { claim_id: "00000000-0000-4000-8000-000000000099" }),
  }), "unresolved");
  // A historical terminal target requires exactly the one-step claim advance
  // and no fabricated history at or beyond the target revision.
  const release = contextWith(null, {
    claim_revision: 3, approved_deadline: null, current_extension: null,
  }, {
    status: "Completed", revision: 6, history: [{
      ...terminalHistory[0],
      appointment_revision: 6,
    }, { ...terminalHistory[0], appointment_revision: 7 }],
  });
  assert.equal(extensionSettlement({ ...input, target: release }), "unresolved");
});

test("snapshot guard blocks dispatch in both refresh response orderings", () => {
  const visit = readVisitDetail({ ...operational, ...clinical }, VISIT_ID, true);
  const refreshed = readVisitDetail(
    { ...operational, ...clinical, visit_revision: 4, appointment_revision: 6 }, VISIT_ID, true);
  // Ordering A: refresh begins during a running preflight, preflight
  // response lands first. Generation already stepped at load begin.
  const guardA = createVisitSnapshotGuard();
  publishGuardSnapshot(guardA, visit, null, true);
  const capturedA = guardA.generation;
  beginGuardLoad(guardA);
  assert.equal(guardAllowsDispatch(guardA, capturedA), false);
  // Ordering B: refresh publication lands first, preflight response last.
  publishGuardSnapshot(guardA, refreshed, null, true);
  assert.equal(guardAllowsDispatch(guardA, capturedA), false);
  assert.equal(guardAllowsDispatch(guardA, guardA.generation), true);
  assert.equal(guardMatchesVisit(guardA, refreshed), true);
  assert.equal(guardMatchesVisit(guardA, visit), false);
  // A partially enriched publication never allows dispatch, and a later
  // same-revision complete publication captured at its generation does.
  const guardB = createVisitSnapshotGuard();
  beginGuardLoad(guardB);
  publishGuardSnapshot(guardB, visit, null, false);
  assert.equal(guardAllowsDispatch(guardB, guardB.generation), false);
  beginGuardLoad(guardB);
  publishGuardSnapshot(guardB, visit, null, true);
  assert.equal(guardAllowsDispatch(guardB, guardB.generation), true);
  // Definitive invalidation blocks until a fresh load completes.
  invalidateGuard(guardB);
  assert.equal(guardAllowsDispatch(guardB, guardB.generation), false);
  // Decision identity changes with every frozen revision domain.
  const control = {
    source_visit_id: VISIT_ID, kind: "DEFAULT", deadline_date: null, actor_role: null,
    can_revise: true, completion_local_date: "2026-12-28", source_decision_revision: 1,
    visit_revision: 3, followup_revision: 2,
  } satisfies DecisionControl;
  assert.equal(decisionControlKey(control),
    `${VISIT_ID}:1:3:2`);
  assert.equal(decisionControlKey({ ...control, followup_revision: 3 }),
    `${VISIT_ID}:1:3:3`);
  assert.equal(decisionControlKey(null), "");
});

test("replay and conflict fences require the current coherent generation and target", () => {
  const visit = readVisitDetail({ ...operational, ...clinical }, VISIT_ID, true);
  const guard = createVisitSnapshotGuard();
  beginGuardLoad(guard);
  publishGuardSnapshot(guard, visit, null, true);
  const targetKey = visitTargetKey(visit);
  const revisionKey = visitRevisionKey(visit);
  assert.equal(guardAllowsReplay(guard, targetKey), true);
  // A revalidating generation suppresses replay until it publishes coherently.
  beginGuardLoad(guard);
  assert.equal(guardAllowsReplay(guard, targetKey), false);
  const refreshed = readVisitDetail({
    ...operational, ...clinical, visit_revision: 4, appointment_revision: 6,
  }, VISIT_ID, true);
  publishGuardSnapshot(guard, refreshed, null, true);
  // A coherent refresh of the same target may replay the exact frozen command.
  assert.equal(guardAllowsReplay(guard, targetKey), true);
  // A retargeted publication or partial read never does.
  const retargeted = readVisitDetail({
    ...operational, ...clinical, visit_id: "00000000-0000-4000-8000-000000000099",
  }, "00000000-0000-4000-8000-000000000099", true);
  publishGuardSnapshot(guard, retargeted, null, true);
  assert.equal(guardAllowsReplay(guard, targetKey), false);
  publishGuardSnapshot(guard, visit, null, false);
  assert.equal(guardAllowsReplay(guard, targetKey), false);
  publishGuardSnapshot(guard, visit, null, true);
  // Definitive invalidation blocks fresh dispatch, but does not strand an
  // unresolved obligation: replay is fenced after a fresh reconciliation
  // under the original session, and no load is then in flight to publish.
  invalidateGuard(guard);
  assert.equal(guardAllowsDispatch(guard, guard.generation), false);
  assert.equal(guardAllowsReplay(guard, targetKey), true);
  beginGuardLoad(guard);
  assert.equal(guardAllowsReplay(guard, targetKey), false);
  // Conflict choices bind the recorded revision key and block during refresh.
  const conflictGuard = createVisitSnapshotGuard();
  beginGuardLoad(conflictGuard);
  publishGuardSnapshot(conflictGuard, visit, null, true);
  assert.equal(conflictActionAllowed(conflictGuard, visit, revisionKey), true);
  assert.equal(conflictActionAllowed(conflictGuard, visit, "older-key"), false);
  beginGuardLoad(conflictGuard);
  assert.equal(conflictActionAllowed(conflictGuard, visit, revisionKey), false);
  publishGuardSnapshot(conflictGuard, refreshed, null, true);
  assert.equal(conflictActionAllowed(conflictGuard, visit, revisionKey), false);
  assert.equal(conflictActionAllowed(conflictGuard, refreshed, revisionKey), false);
  assert.equal(
    conflictActionAllowed(conflictGuard, refreshed, visitRevisionKey(refreshed)),
    true);
});

test("corroborated terminal transition requires the exact lawful transition from frozen revisions", () => {
  const legal = [{
    action: "STATUS", old_status: "In Examination", new_status: "Completed",
    new_service_date: "2026-12-29", appointment_revision: 6,
  }];
  const terminal = (overrides: Partial<AppointmentContext> = {},
    control: Partial<NonNullable<AppointmentContext["followup_control"]>> = {}) =>
    contextWith(null,
      { claim_revision: 3, approved_deadline: null, current_extension: null, ...control },
      { status: "Completed", revision: 6, history: legal, ...overrides });
  // Frozen before dispatch at claim revision 2 / appointment revision 5.
  assert.equal(corroboratedTerminalTransition(terminal(), 2, 5), true);
  assert.equal(corroboratedTerminalTransition(
    terminal({ history: [{ ...legal[0], action: "DOCTOR_EXCEPTION" }] }), 2, 5), false);
  assert.equal(corroboratedTerminalTransition(
    terminal({ history: [{ ...legal[0], old_status: "Booked" }] }), 2, 5), false);
  assert.equal(corroboratedTerminalTransition(
    terminal({}, { claim_revision: 2 }), 2, 5), false);
  assert.equal(corroboratedTerminalTransition(
    terminal({ revision: 5 }), 2, 5), false);
  assert.equal(corroboratedTerminalTransition(
    terminal({ status: "Cancelled",
      history: [{ ...legal[0], action: "DOCTOR_EXCEPTION", new_status: "Cancelled" }] }), 2, 5), true);
  assert.equal(corroboratedTerminalTransition(
    terminal({ status: "Booked" }), 2, 5), false);
  assert.equal(corroboratedTerminalTransition(
    contextWith(null, { claim_revision: 3 }, { status: "Completed", revision: 6, history: legal }), 2, 5), true);
});

test("owning appointment coherence requires the exact revision on a Completed source", () => {
  const visit = readVisitDetail({
    ...operational, ...clinical, status: "Completed",
    completion_attestation: {
      actor_staff_id: operational.doctor_staff_id, actor_role: "DOCTOR_OWNER",
      completed_at: "2026-12-28T09:00:00Z", examination_occurred: true,
    },
  }, VISIT_ID, true);
  const source = (overrides: Partial<AppointmentContext> = {}): AppointmentContext => ({
    ...contextWith(null),
    id: "00000000-0000-4000-8000-000000000002",
    status: "Completed", service_type: "NEW_EXAMINATION",
    classification: "URGENT", revision: visit.appointment_revision,
    ...overrides,
  });
  assert.equal(sourceAppointmentCoherent(source(), visit), true);
  // Each incoherence dimension alone breaks the composed snapshot.
  assert.equal(sourceAppointmentCoherent(
    source({ revision: visit.appointment_revision + 1 }), visit), false);
  assert.equal(sourceAppointmentCoherent(source({ status: "In Examination" }), visit), false);
  assert.equal(sourceAppointmentCoherent(
    source({ service_type: "FOLLOW_UP" }), visit), false);
  assert.equal(sourceAppointmentCoherent(
    source({ classification: "WALK_IN" }), visit), false);
});
