export const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export const CLINICAL_FIELDS = [
  "examination", "findings", "diagnosis", "medical_notes", "treatment", "tests", "recommendation",
] as const;
export type ClinicalField = (typeof CLINICAL_FIELDS)[number];
export type ClinicalDraft = Record<ClinicalField, string>;
/** An authored edit: the value the Doctor changed from and the intended value. */
export type ClinicalEdit = { baseline: string | null; intent: string | null };
export type ClinicalEdits = Partial<Record<ClinicalField, ClinicalEdit>>;

/** Definitive denial, absence or protected projection violation (never retryable). */
export class DeniedTargetError extends Error {
  constructor() {
    super("UNAVAILABLE");
    this.name = "DeniedTargetError";
  }
}

export function isDeniedTargetError(error: unknown): boolean {
  return error instanceof DeniedTargetError;
}

/** A receipt whose shape/identity cannot be trusted: unresolved, never a definitive denial. */
export class MalformedReceiptError extends Error {
  constructor() {
    super("UNAVAILABLE");
    this.name = "MalformedReceiptError";
  }
}

export type CompletionAttestation = {
  actor_staff_id: string; actor_role: string; completed_at: string; examination_occurred: true;
};
export type VisitDetail = {
  visit_id: string; appointment_id: string; patient_id: string; doctor_staff_id: string;
  status: "In Examination" | "Completed" | "Cancelled";
  service_date: string; admitted_at: string;
  visit_revision: number; appointment_revision: number;
  claim_revision: number | null; source_decision_revision: number | null;
  followup_revision: number | null; authorization_revision: number | null;
  source_visit_id: string | null;
  completion_attestation: CompletionAttestation | null;
  clinical: Record<ClinicalField, string | null> | null;
};
export type DecisionControl = {
  source_visit_id: string; kind: string; deadline_date: string | null;
  actor_role: string | null; can_revise: boolean; completion_local_date: string | null;
  source_decision_revision: number; visit_revision: number; followup_revision: number;
};
export type LatestExtension = {
  event_id: string; authorization_revision: number; extended_deadline: string;
};
export type ExtensionEvidence = {
  approved_deadline: string; effective_deadline: string; latest_extension: LatestExtension | null;
};
export type FollowupControl = {
  source_visit_id: string; claim_id: string; claim_revision: number;
  authorization_revision: number; source_decision_revision: number;
  visit_revision: number; followup_revision: number;
  decision_kind: string; decision_deadline_date: string | null;
  decision_actor_role: string | null; can_extend: boolean;
  approved_deadline: string | null;
  current_extension: { event_id: string; extended_deadline: string } | null;
  extension_evidence: ExtensionEvidence | null;
};
export type AppointmentHistoryEntry = {
  action: string; old_status: string | null; new_status: string; new_service_date: string | null;
  appointment_revision: number;
};
export type AppointmentContext = {
  id: string; patient_id: string; doctor_staff_id: string; service_date: string;
  status: string; service_type: string; classification: string; lane: string;
  number: number; revision: number;
  decision_control: DecisionControl | null;
  followup_control: FollowupControl | null;
  history: AppointmentHistoryEntry[];
};

const denied = () => new DeniedTargetError();
const malformed = () => new MalformedReceiptError();
const eventId = (value: unknown): value is string =>
  typeof value === "string" &&
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(value);
const record = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === "object" && !Array.isArray(value);
const revision = (value: unknown): value is number =>
  typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
const nullableRevision = (value: unknown): value is number | null =>
  value === null || revision(value);
const uuid = (value: unknown): value is string => typeof value === "string" && UUID.test(value);
export const canonicalDate = (value: unknown): value is string => {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value) || value.startsWith("0000")) return false;
  const day = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(day.getTime()) && day.toISOString().slice(0, 10) === value;
};
const instant = (value: unknown): value is string =>
  typeof value === "string" &&
  /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(value) &&
  !Number.isNaN(Date.parse(value));
const keysMatch = (value: Record<string, unknown>, expected: readonly string[]): boolean =>
  Object.keys(value).sort().join() === [...expected].sort().join();

const OPERATIONAL_FIELDS = [
  "visit_id", "appointment_id", "status", "visit_revision", "appointment_revision",
  "patient_id", "doctor_staff_id", "service_date", "admitted_at", "completion_attestation",
  "claim_revision", "source_decision_revision", "followup_revision",
  "authorization_revision", "source_visit_id",
] as const;
const FOLLOWUP_CONTROL_FIELDS = [
  "source_visit_id", "claim_id", "claim_revision", "authorization_revision",
  "source_decision_revision", "visit_revision", "followup_revision",
  "decision_kind", "decision_deadline_date", "decision_actor_role",
  "can_extend", "approved_deadline", "current_extension",
] as const;
const followupControlKeys = (value: Record<string, unknown>): boolean =>
  keysMatch(value, FOLLOWUP_CONTROL_FIELDS) ||
  keysMatch(value, [...FOLLOWUP_CONTROL_FIELDS, "extension_evidence"]);
const EXTENSION_EVIDENCE_FIELDS = [
  "approved_deadline", "effective_deadline", "latest_extension",
] as const;
const LATEST_EXTENSION_FIELDS = [
  "event_id", "authorization_revision", "extended_deadline",
] as const;

function readAttestation(value: unknown): CompletionAttestation | null {
  if (value === null) return null;
  if (!record(value) || !keysMatch(value, [
    "actor_role", "actor_staff_id", "completed_at", "examination_occurred",
  ]) ||
      !uuid(value.actor_staff_id) ||
      (value.actor_role !== "DOCTOR_OWNER" && value.actor_role !== "RECEPTIONIST") ||
      !instant(value.completed_at) || value.examination_occurred !== true) throw denied();
  return value as unknown as CompletionAttestation;
}

/**
 * Strict role-scoped Visit projection. A Receptionist payload carrying any
 * clinical key is rejected whole rather than rendered partially.
 */
export function readVisitDetail(value: unknown, expectedVisitId: string, doctor: boolean): VisitDetail {
  if (!record(value)) throw denied();
  const expectedKeys = doctor ? [...OPERATIONAL_FIELDS, ...CLINICAL_FIELDS] : [...OPERATIONAL_FIELDS];
  if (!keysMatch(value, expectedKeys)) throw denied();
  if (value.visit_id !== expectedVisitId || !uuid(value.appointment_id) ||
      !uuid(value.patient_id) || !uuid(value.doctor_staff_id) ||
      !["In Examination", "Completed", "Cancelled"].includes(value.status as string) ||
      !canonicalDate(value.service_date) || !instant(value.admitted_at) ||
      !revision(value.visit_revision) || !revision(value.appointment_revision) ||
      !nullableRevision(value.claim_revision) ||
      !nullableRevision(value.source_decision_revision) ||
      !nullableRevision(value.followup_revision) ||
      !nullableRevision(value.authorization_revision) ||
      !(value.source_visit_id === null || uuid(value.source_visit_id))) throw denied();
  const attestation = readAttestation(value.completion_attestation);
  if ((value.status === "Completed") !== (attestation !== null)) throw denied();
  let clinical: VisitDetail["clinical"] = null;
  if (doctor) {
    clinical = {} as Record<ClinicalField, string | null>;
    for (const field of CLINICAL_FIELDS) {
      const authored = value[field];
      if (authored !== null && typeof authored !== "string") throw denied();
      clinical[field] = authored;
    }
  }
  return {
    visit_id: value.visit_id as string,
    appointment_id: value.appointment_id as string,
    patient_id: value.patient_id as string,
    doctor_staff_id: value.doctor_staff_id as string,
    status: value.status as VisitDetail["status"],
    service_date: value.service_date as string,
    admitted_at: value.admitted_at as string,
    visit_revision: value.visit_revision as number,
    appointment_revision: value.appointment_revision as number,
    claim_revision: value.claim_revision as number | null,
    source_decision_revision: value.source_decision_revision as number | null,
    followup_revision: value.followup_revision as number | null,
    authorization_revision: value.authorization_revision as number | null,
    source_visit_id: value.source_visit_id as string | null,
    completion_attestation: attestation,
    clinical,
  };
}

export function draftFromVisit(visit: VisitDetail): ClinicalDraft {
  const draft = {} as ClinicalDraft;
  for (const field of CLINICAL_FIELDS) draft[field] = visit.clinical?.[field] ?? "";
  return draft;
}

/** Server value for a field, with null representing an unset clinical field. */
export function authoredClinicalValue(visit: VisitDetail, field: ClinicalField): string | null {
  return visit.clinical?.[field] ?? null;
}

/**
 * Compare each pending edit's baseline and intent against a freshly verified
 * Visit. Unchanged server values preserve the edit, converged values retire it,
 * and divergent values keep the original baseline/intent (including null)
 * through every unresolved refresh so "Keep my edit" can rebase it later.
 * A later divergence after a rebase surfaces a fresh conflict.
 */
export function reconcileClinicalEdits(
  visit: VisitDetail, edits: ClinicalEdits,
): { edits: ClinicalEdits; conflicts: ClinicalField[] } {
  const resolved: ClinicalEdits = {};
  const conflicts: ClinicalField[] = [];
  for (const field of CLINICAL_FIELDS) {
    const edit = edits[field];
    if (!edit) continue;
    const fresh = authoredClinicalValue(visit, field);
    if (fresh === edit.intent) continue;
    if (fresh === edit.baseline) {
      if (edit.intent !== edit.baseline) resolved[field] = edit;
      continue;
    }
    resolved[field] = edit;
    conflicts.push(field);
  }
  return { edits: resolved, conflicts };
}

/**
 * Only explicitly resolved edits are sent. Clearing a previously authored
 * field sends null; untouched or reverted fields are omitted.
 */
export function changedClinicalFields(
  visit: VisitDetail, draft: ClinicalDraft,
): Partial<Record<ClinicalField, string | null>> {
  const changed: Partial<Record<ClinicalField, string | null>> = {};
  for (const field of CLINICAL_FIELDS) {
    const authored = visit.clinical?.[field] ?? null;
    if (draft[field] === (authored ?? "")) continue;
    changed[field] = draft[field] === "" ? null : draft[field];
  }
  return changed;
}

/** Patch from per-field authored edits against the displayed Visit revision. */
export function clinicalEditPatch(
  edits: ClinicalEdits, conflicts: ClinicalField[],
): Partial<Record<ClinicalField, string | null>> {
  const patch: Partial<Record<ClinicalField, string | null>> = {};
  for (const field of CLINICAL_FIELDS) {
    if (conflicts.includes(field)) continue;
    const edit = edits[field];
    if (edit && edit.intent !== edit.baseline) patch[field] = edit.intent;
  }
  return patch;
}

export function hasUnsavedClinical(visit: VisitDetail, draft: ClinicalDraft): boolean {
  return Object.keys(changedClinicalFields(visit, draft)).length > 0;
}

/** TerminalRevisions: claim-family tokens only when a claim is bound. */
export function terminalRevisions(visit: VisitDetail): Record<string, number> {
  const body: Record<string, number> = {
    expected_appointment_revision: visit.appointment_revision,
    expected_visit_revision: visit.visit_revision,
  };
  if (visit.claim_revision !== null) {
    const family = {
      expected_claim_revision: visit.claim_revision,
      expected_source_decision_revision: visit.source_decision_revision,
      expected_followup_revision: visit.followup_revision,
      expected_authorization_revision: visit.authorization_revision,
    };
    for (const [name, token] of Object.entries(family)) {
      if (token !== null) body[name] = token;
    }
  }
  return body;
}

export type MutationReceipt = {
  visit_id: string; appointment_id: string; status: string;
  visit_revision: number; appointment_revision: number; claim_revision: number | null;
  completion_attestation?: CompletionAttestation;
};

export function readTerminalReceipt(
  value: unknown, visit: VisitDetail, completing: boolean,
): MutationReceipt {
  if (!record(value)) throw malformed();
  const fields = ["visit_id", "appointment_id", "status", "visit_revision",
    "appointment_revision", "claim_revision",
    ...(completing ? ["completion_attestation"] : [])];
  if (!keysMatch(value, fields) ||
      value.visit_id !== visit.visit_id || value.appointment_id !== visit.appointment_id ||
      value.status !== (completing ? "Completed" : "Cancelled") ||
      value.visit_revision !== visit.visit_revision ||
      value.appointment_revision !== visit.appointment_revision + 1 ||
      value.claim_revision !==
        (visit.claim_revision === null ? null : visit.claim_revision + 1)) throw malformed();
  if (completing) {
    let attestation: CompletionAttestation | null = null;
    try { attestation = readAttestation(value.completion_attestation); }
    catch { throw malformed(); }
    if (attestation === null) throw malformed();
  }
  return value as unknown as MutationReceipt;
}

export function readClinicalReceipt(value: unknown, visit: VisitDetail): MutationReceipt {
  if (!record(value) || !keysMatch(value, [
    "appointment_id", "appointment_revision", "status", "visit_id", "visit_revision",
  ]) ||
      value.visit_id !== visit.visit_id || value.appointment_id !== visit.appointment_id ||
      value.status !== visit.status ||
      value.visit_revision !== visit.visit_revision + 1 ||
      value.appointment_revision !== visit.appointment_revision) throw malformed();
  return { ...(value as unknown as MutationReceipt), claim_revision: visit.claim_revision };
}

const DECISION_KINDS = ["DEFAULT", "OPTED_OUT", "DEADLINE", "NO_DECISION", "ANCESTRY_UNKNOWN"];

export function readDecisionControl(value: unknown): DecisionControl | null {
  if (value === undefined || value === null) return null;
  if (!record(value) || !keysMatch(value, [
    "source_visit_id", "kind", "deadline_date", "actor_role", "can_revise",
    "completion_local_date", "source_decision_revision", "visit_revision", "followup_revision",
  ]) || !uuid(value.source_visit_id) ||
      !DECISION_KINDS.includes(value.kind as string) ||
      !(value.deadline_date === null || canonicalDate(value.deadline_date)) ||
      !(value.actor_role === null ||
        value.actor_role === "DOCTOR_OWNER" || value.actor_role === "RECEPTIONIST") ||
      typeof value.can_revise !== "boolean" ||
      !(value.completion_local_date === null || canonicalDate(value.completion_local_date)) ||
      !revision(value.source_decision_revision) || !revision(value.visit_revision) ||
      !revision(value.followup_revision)) throw denied();
  if (value.kind === "DEADLINE" && value.deadline_date === null) throw denied();
  if (value.kind !== "DEADLINE" && value.deadline_date !== null) throw denied();
  return value as unknown as DecisionControl;
}

function readLatestExtension(value: unknown, enclosingRevision: number): LatestExtension | null {
  if (value === null) return null;
  if (!record(value) || !keysMatch(value, LATEST_EXTENSION_FIELDS) ||
      !eventId(value.event_id) || value.authorization_revision !== enclosingRevision ||
      typeof value.authorization_revision !== "number" ||
      !Number.isSafeInteger(value.authorization_revision) || value.authorization_revision < 1 ||
      !canonicalDate(value.extended_deadline)) return null;
  return value as unknown as LatestExtension;
}

/**
 * C2-only evidence: malformed, missing or null evidence leaves T013
 * unavailable without denying the underlying identity or authorization.
 */
export function readExtensionEvidence(
  value: unknown, enclosingRevision: number,
): ExtensionEvidence | null {
  if (!record(value) || !keysMatch(value, EXTENSION_EVIDENCE_FIELDS) ||
      !canonicalDate(value.approved_deadline) ||
      !canonicalDate(value.effective_deadline) ||
      value.effective_deadline < value.approved_deadline) return null;
  const latest = readLatestExtension(value.latest_extension, enclosingRevision);
  if (value.latest_extension !== null && latest === null) return null;
  // Approved nullability: latest_extension is null only at revision zero
  // or for the revision-one NEW_DATE tail; a later revision without its
  // verified tail contradicts the enclosing authorization revision.
  if (latest === null && enclosingRevision > 1) return null;
  if (latest && latest.extended_deadline !== value.effective_deadline) return null;
  return {
    approved_deadline: value.approved_deadline,
    effective_deadline: value.effective_deadline,
    latest_extension: latest,
  };
}

export function readFollowupControl(value: unknown): FollowupControl | null {
  if (value === undefined || value === null) return null;
  if (!record(value) || !followupControlKeys(value) ||
      !uuid(value.source_visit_id) || !uuid(value.claim_id) ||
      !revision(value.claim_revision) || !revision(value.authorization_revision) ||
      !revision(value.source_decision_revision) || !revision(value.visit_revision) ||
      !revision(value.followup_revision) ||
      !DECISION_KINDS.includes(value.decision_kind as string) ||
      !(value.decision_deadline_date === null || canonicalDate(value.decision_deadline_date)) ||
      !(value.decision_actor_role === null ||
        value.decision_actor_role === "DOCTOR_OWNER" ||
        value.decision_actor_role === "RECEPTIONIST") ||
      typeof value.can_extend !== "boolean" ||
      !(value.approved_deadline === null || canonicalDate(value.approved_deadline))) throw denied();
  let extension: FollowupControl["current_extension"] = null;
  if (value.current_extension !== null) {
    const candidate = value.current_extension;
    if (!record(candidate) || !keysMatch(candidate, ["event_id", "extended_deadline"]) ||
        !eventId(candidate.event_id) ||
        !canonicalDate(candidate.extended_deadline)) throw denied();
    extension = candidate as FollowupControl["current_extension"];
  }
  const evidence = readExtensionEvidence(value.extension_evidence, value.authorization_revision);
  return {
    ...(value as unknown as FollowupControl),
    approved_deadline: value.approved_deadline as string | null,
    current_extension: extension,
    extension_evidence: evidence,
  };
}

/** Selected-record Appointment context; pricing/intake fields are dropped. */
export function readAppointmentContext(value: unknown, expectedId: string): AppointmentContext {
  if (!record(value) || value.id !== expectedId || !uuid(value.patient_id) ||
      !uuid(value.doctor_staff_id) || !canonicalDate(value.service_date) ||
      typeof value.status !== "string" || typeof value.service_type !== "string" ||
      typeof value.classification !== "string" || typeof value.lane !== "string" ||
      !(typeof value.number === "number" && Number.isSafeInteger(value.number) && value.number >= 1) ||
      !revision(value.revision)) throw denied();
  if (value.decision_control !== undefined && value.decision_control !== null &&
      (!record(value.decision_control) ||
       !keysMatch(value.decision_control, [
         "source_visit_id", "kind", "deadline_date", "actor_role", "can_revise",
         "completion_local_date", "source_decision_revision", "visit_revision", "followup_revision",
       ]))) throw denied();
  if (value.followup_control !== undefined && value.followup_control !== null &&
      (!record(value.followup_control) ||
       !followupControlKeys(value.followup_control))) throw denied();
  // Minimum terminal-history fields retained for historical settlement
  // corroboration; an absent array (predecessor projection) reads as empty.
  const history: AppointmentHistoryEntry[] = [];
  if (value.history !== undefined) {
    if (!Array.isArray(value.history)) throw denied();
    for (const entry of value.history) {
      if (!record(entry) || typeof entry.action !== "string" ||
          !(entry.old_status === null || typeof entry.old_status === "string") ||
          typeof entry.new_status !== "string" ||
          !(entry.new_service_date === null || canonicalDate(entry.new_service_date)) ||
          !revision(entry.appointment_revision)) throw denied();
      history.push({
        action: entry.action, old_status: entry.old_status as string | null,
        new_status: entry.new_status,
        new_service_date: entry.new_service_date as string | null,
        appointment_revision: entry.appointment_revision,
      });
    }
  }
  return {
    id: value.id, patient_id: value.patient_id, doctor_staff_id: value.doctor_staff_id,
    service_date: value.service_date, status: value.status,
    service_type: value.service_type, classification: value.classification,
    lane: value.lane, number: value.number, revision: value.revision,
    decision_control: readDecisionControl(value.decision_control),
    followup_control: readFollowupControl(value.followup_control),
    history,
  };
}

export type DecisionReceipt = {
  visit_id: string; revision: number; source_decision_revision: number;
  visit_revision: number; followup_revision: number; event_id: string; actor_role: string;
  followup_decision: { kind: string; deadline_date?: string | null; reason?: string | null };
};

export function readDecisionReceipt(
  value: unknown, visitId: string, kind: string,
  expected: { sourceDecisionRevision: number; visitRevision: number; followupRevision: number },
): DecisionReceipt {
  if (!record(value) || value.visit_id !== visitId || !revision(value.revision) ||
      value.revision !== expected.sourceDecisionRevision + 1 ||
      value.source_decision_revision !== expected.sourceDecisionRevision + 1 ||
      value.visit_revision !== expected.visitRevision ||
      value.followup_revision !== expected.followupRevision || !eventId(value.event_id) ||
      (value.actor_role !== "DOCTOR_OWNER" && value.actor_role !== "RECEPTIONIST") ||
      !record(value.followup_decision) || value.followup_decision.kind !== kind) {
    throw malformed();
  }
  return value as unknown as DecisionReceipt;
}

export type ExtensionReceipt = {
  visit_id: string; appointment_id: string; extended_deadline: string;
  revision: number; claim_id: string; claim_revision: number;
  authorization_revision: number; source_decision_revision: number;
  visit_revision: number; followup_revision: number; appointment_revision: number;
  event_id: string; actor_role: string;
};
export type ExtensionExpectation = {
  visitId: string; appointmentId: string; claimId: string;
  actorRole: "DOCTOR_OWNER" | "RECEPTIONIST"; deadline: string;
  claimRevision: number; authorizationRevision: number;
  sourceDecisionRevision: number; visitRevision: number;
  followupRevision: number; appointmentRevision: number;
};
const EXTENSION_RECEIPT_FIELDS = [
  "visit_id", "appointment_id", "extended_deadline", "revision", "claim_id",
  "claim_revision", "authorization_revision", "source_decision_revision",
  "visit_revision", "followup_revision", "appointment_revision", "event_id", "actor_role",
] as const;

export function readExtensionReceipt(value: unknown, expected: ExtensionExpectation): ExtensionReceipt {
  if (!record(value) || !keysMatch(value, EXTENSION_RECEIPT_FIELDS) ||
      value.visit_id !== expected.visitId ||
      value.appointment_id !== expected.appointmentId ||
      value.claim_id !== expected.claimId ||
      value.extended_deadline !== expected.deadline ||
      value.revision !== expected.authorizationRevision + 1 ||
      value.authorization_revision !== expected.authorizationRevision + 1 ||
      value.claim_revision !== expected.claimRevision ||
      value.source_decision_revision !== expected.sourceDecisionRevision ||
      value.visit_revision !== expected.visitRevision ||
      value.followup_revision !== expected.followupRevision ||
      value.appointment_revision !== expected.appointmentRevision ||
      !eventId(value.event_id) || value.actor_role !== expected.actorRole) {
    throw malformed();
  }
  return value as unknown as ExtensionReceipt;
}

/**
 * Extension readback against the confirmed Appointment's followup_control.
 * The source Visit read carries no claim authorization token for a claim
 * targeting the confirmed Appointment, so verify the settled extension on
 * that Appointment with the exact captured Claim ID and Event ID.
 */
export function extensionReadbackMatches(
  context: AppointmentContext, receipt: ExtensionReceipt,
  frozenApprovedDeadline: string | null, expectedClaimId: string,
): boolean {
  const control = context.followup_control;
  const evidence = control?.extension_evidence ?? null;
  return context.id === receipt.appointment_id && control !== null &&
    evidence !== null &&
    control.source_visit_id === receipt.visit_id &&
    control.claim_id === expectedClaimId &&
    control.claim_id === receipt.claim_id &&
    control.claim_revision === receipt.claim_revision &&
    control.authorization_revision >= receipt.authorization_revision &&
    control.source_decision_revision >= receipt.source_decision_revision &&
    // The dedicated evidence carries the frozen deadline for every target
    // status; the legacy outer field, when present, must mirror it.
    (control.approved_deadline === null ||
     control.approved_deadline === frozenApprovedDeadline) &&
    evidence.approved_deadline === frozenApprovedDeadline &&
    evidence.effective_deadline >= receipt.extended_deadline &&
    (control.authorization_revision === receipt.authorization_revision
      ? evidence.latest_extension !== null &&
        evidence.latest_extension.event_id === receipt.event_id &&
        evidence.latest_extension.extended_deadline === receipt.extended_deadline
      : evidence.latest_extension !== null &&
        evidence.latest_extension.event_id !== receipt.event_id &&
        evidence.latest_extension.authorization_revision === control.authorization_revision &&
        evidence.latest_extension.extended_deadline >= receipt.extended_deadline);
}

export type ExtensionSettlementInput = {
  visit: VisitDetail;
  target: AppointmentContext;
  claimId: string;
  frozenApprovedDeadline: string | null;
  receipt: ExtensionReceipt;
};

/**
 * Minimum legal terminal transition at the target's current revision.
 * Appointment writers record Completed from In Examination and Cancelled from
 * Booked/Waiting (STATUS) or In Examination (DOCTOR_EXCEPTION); No-show comes
 * from Booked only. A status/date/revision match without a legal action and
 * prior status is insufficient terminal evidence.
 */
function legalTerminalHistory(target: AppointmentContext): boolean {
  const rows = target.history.filter(
    entry => entry.appointment_revision === target.revision,
  );
  if (rows.length !== 1 ||
      target.history.some(entry => entry.appointment_revision > target.revision)) {
    return false;
  }
  const entry = rows[0];
  if (entry.new_status !== target.status ||
      entry.new_service_date !== target.service_date) return false;
  if (target.status === "Completed") {
    return entry.action === "STATUS" && entry.old_status === "In Examination";
  }
  if (target.status === "Cancelled") {
    return (entry.action === "DOCTOR_EXCEPTION" &&
            entry.old_status === "In Examination") ||
      (entry.action === "STATUS" &&
       (entry.old_status === "Booked" || entry.old_status === "Waiting"));
  }
  if (target.status === "No-show") {
    return entry.action === "STATUS" && entry.old_status === "Booked";
  }
  return false;
}

/**
 * Corroborated terminal transition relative to the revisions frozen before
 * the original extension dispatch: terminal status at a newer appointment
 * revision, the one-step claim-revision advance and the exact legal
 * terminal-history row. Identity/linkage is established by the caller.
 */
export function corroboratedTerminalTransition(
  target: AppointmentContext, expectedClaimRevision: number, expectedAppointmentRevision: number,
): boolean {
  const control = target.followup_control;
  return control !== null &&
    ["Completed", "Cancelled", "No-show"].includes(target.status) &&
    target.revision > expectedAppointmentRevision &&
    control.claim_revision === expectedClaimRevision + 1 &&
    legalTerminalHistory(target);
}

/** Owning-Appoint­ment coherence: the exact Visit revision on a lawful Completed source. */
export function sourceAppointmentCoherent(
  source: AppointmentContext, visit: VisitDetail,
): boolean {
  return source.revision === visit.appointment_revision &&
    source.status === "Completed" &&
    source.service_type === "NEW_EXAMINATION" &&
    ["ROUTINE", "URGENT", "EMERGENCY"].includes(source.classification);
}

/**
 * One settlement decision shared by attached and detached extension recovery.
 * Verifies the exact claim and event at equal authorization revision, or a
 * verified later covering extension, or a corroborated lawful terminal
 * transition. Anything else leaves the outcome unresolved. Current,
 * historical and unresolved stay distinct: a verified terminal observation
 * alone never establishes the original commit.
 */
export function extensionSettlement(input: ExtensionSettlementInput):
  "current" | "historical" | "unresolved" {
  const { visit, target, claimId, frozenApprovedDeadline, receipt } = input;
  const control = target.followup_control;
  const evidence = control?.extension_evidence ?? null;
  if (target.id !== receipt.appointment_id || control === null ||
      target.patient_id !== visit.patient_id ||
      target.doctor_staff_id !== visit.doctor_staff_id ||
      control.source_visit_id !== receipt.visit_id ||
      control.claim_id !== claimId || control.claim_id !== receipt.claim_id ||
      // Dedicated evidence is the frozen-deadline authority; the legacy
      // outer field is null for admitted targets and must mirror it when set.
      (control.approved_deadline !== null &&
       control.approved_deadline !== frozenApprovedDeadline) ||
      // Contradictory dedicated evidence is unresolved in every branch,
      // including historical settlement; it is not identity denial.
      (evidence !== null && evidence.approved_deadline !== frozenApprovedDeadline) ||
      control.source_decision_revision < receipt.source_decision_revision ||
      control.visit_revision < receipt.visit_revision ||
      control.followup_revision < receipt.followup_revision ||
      control.authorization_revision < receipt.authorization_revision ||
      visit.visit_revision < receipt.visit_revision ||
      target.revision < receipt.appointment_revision) return "unresolved";
  if (control.claim_revision !== receipt.claim_revision) {
    return corroboratedTerminalTransition(
      target, receipt.claim_revision, receipt.appointment_revision) ? "historical" : "unresolved";
  }
  if (evidence === null || evidence.approved_deadline !== frozenApprovedDeadline) {
    return "unresolved";
  }
  const latest = evidence.latest_extension;
  if (control.authorization_revision === receipt.authorization_revision) {
    return latest !== null &&
      latest.event_id === receipt.event_id &&
      latest.extended_deadline === receipt.extended_deadline ? "current" : "unresolved";
  }
  return latest !== null &&
    latest.event_id !== receipt.event_id &&
    latest.authorization_revision === control.authorization_revision &&
    latest.extended_deadline >= receipt.extended_deadline ? "current" : "unresolved";
}

/**
 * Synchronous dispatch snapshot owned by the Visit page. Generation steps
 * when a load begins (before any await) and facts are published into the
 * guard before React state, so a submit racing a refresh cannot consult
 * stale rendered props: the captured generation no longer matches.
 */
export type VisitSnapshotGuard = {
  generation: number;
  revalidating: boolean;
  invalidated: boolean;
  /** True only when the last publication was a complete composed read. */
  complete: boolean;
  visitRevisionKey: string;
  sourceDecisionKey: string;
  /** Exact composed Visit target identity of the last publication. */
  targetKey: string;
};

export function createVisitSnapshotGuard(): VisitSnapshotGuard {
  return {
    generation: 0, revalidating: false, invalidated: false,
    complete: false, visitRevisionKey: "", sourceDecisionKey: "", targetKey: "",
  };
}

export function visitTargetKey(
  visit: Pick<VisitDetail, "visit_id" | "appointment_id" | "patient_id" |
    "doctor_staff_id" | "service_date">,
): string {
  return `${visit.visit_id}:${visit.appointment_id}:${visit.patient_id}:` +
    `${visit.doctor_staff_id}:${visit.service_date}`;
}

export function visitRevisionKey(
  visit: Pick<VisitDetail, "visit_revision" | "appointment_revision" | "claim_revision" |
    "source_decision_revision" | "followup_revision" | "authorization_revision">,
): string {
  return `${visit.visit_revision}:${visit.appointment_revision}:` +
    `${visit.claim_revision ?? "-"}:${visit.source_decision_revision ?? "-"}:` +
    `${visit.followup_revision ?? "-"}:${visit.authorization_revision ?? "-"}`;
}

export function decisionControlKey(control: DecisionControl | null): string {
  return control === null ? "" :
    `${control.source_visit_id}:${control.source_decision_revision}:` +
    `${control.visit_revision}:${control.followup_revision}`;
}

export function beginGuardLoad(guard: VisitSnapshotGuard): void {
  guard.generation += 1;
  guard.revalidating = true;
  guard.invalidated = false;
}

export function publishGuardSnapshot(
  guard: VisitSnapshotGuard, visit: VisitDetail,
  source: DecisionControl | null, complete: boolean,
): void {
  guard.visitRevisionKey = visitRevisionKey(visit);
  guard.sourceDecisionKey = decisionControlKey(source);
  guard.targetKey = visitTargetKey(visit);
  guard.complete = complete;
  guard.revalidating = false;
}

export function invalidateGuard(guard: VisitSnapshotGuard): void {
  guard.invalidated = true;
  guard.revalidating = false;
  guard.complete = false;
}

export function guardAllowsDispatch(
  guard: VisitSnapshotGuard, capturedGeneration: number,
): boolean {
  return !guard.invalidated && !guard.revalidating && guard.complete &&
    guard.generation === capturedGeneration;
}

export function guardMatchesVisit(guard: VisitSnapshotGuard, visit: VisitDetail): boolean {
  return guard.visitRevisionKey === visitRevisionKey(visit);
}

/**
 * Replay fence evaluated synchronously after a fresh reconciliation under
 * the original session and immediately before the exact write. A coherent
 * publication of the same target allows replay. A definitively cleared
 * guard (invalidation with no load in flight that can publish) also allows
 * it: the reconciliation just re-established identity under the original
 * authority and the server fences marker/revisions, so a cleared workspace
 * cannot strand the unresolved obligation forever. A revalidation in
 * flight, an incomplete unpublished read or a retargeted guard suppresses it.
 */
export function guardAllowsReplay(guard: VisitSnapshotGuard, expectedTargetKey: string): boolean {
  return !guard.revalidating && guard.targetKey === expectedTargetKey &&
    (guard.complete || guard.invalidated);
}

/** A conflict choice is valid only against its recorded snapshot and generation. */
export function conflictActionAllowed(
  guard: VisitSnapshotGuard, visit: VisitDetail, recordedKey: string,
): boolean {
  return guardAllowsDispatch(guard, guard.generation) &&
    guardMatchesVisit(guard, visit) &&
    recordedKey === guard.visitRevisionKey;
}

/** Reason rules mirror the server validator: nonblank, no control chars. */
export function validReason(value: string): boolean {
  return value.trim().length > 0 && !/[\x00-\x1f\x7f]/.test(value);
}

/**
 * Prior-day derivation needs a confirmed server Cairo date; without one the
 * original service date stands alone and no carry-over claim is made.
 */
export function isPriorDayOpen(
  visit: Pick<VisitDetail, "status" | "service_date">,
  authoritativeCairoDate: string | null,
): boolean {
  return visit.status === "In Examination" && authoritativeCairoDate !== null &&
    canonicalDate(authoritativeCairoDate) && visit.service_date < authoritativeCairoDate;
}
