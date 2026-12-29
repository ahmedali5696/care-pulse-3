import { ApiError } from "../../lib/api.ts";

export const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export const CLINICAL_FIELDS = [
  "examination", "findings", "diagnosis", "medical_notes", "treatment", "tests", "recommendation",
] as const;
export type ClinicalField = (typeof CLINICAL_FIELDS)[number];
export type ClinicalDraft = Record<ClinicalField, string>;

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
export type FollowupControl = {
  source_visit_id: string; claim_id: string; claim_revision: number;
  authorization_revision: number; source_decision_revision: number;
  visit_revision: number; followup_revision: number;
  decision_kind: string; decision_deadline_date: string | null;
  decision_actor_role: string | null; can_extend: boolean;
  approved_deadline: string | null;
  current_extension: { event_id: string; extended_deadline: string } | null;
};
export type AppointmentContext = {
  id: string; patient_id: string; doctor_staff_id: string; service_date: string;
  status: string; service_type: string; classification: string; lane: string;
  number: number; revision: number;
  decision_control: DecisionControl | null;
  followup_control: FollowupControl | null;
};

const unavailable = () => new ApiError(503, "UNAVAILABLE");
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

const OPERATIONAL_FIELDS = [
  "visit_id", "appointment_id", "status", "visit_revision", "appointment_revision",
  "patient_id", "doctor_staff_id", "service_date", "admitted_at", "completion_attestation",
  "claim_revision", "source_decision_revision", "followup_revision",
  "authorization_revision", "source_visit_id",
] as const;

function readAttestation(value: unknown): CompletionAttestation | null {
  if (value === null) return null;
  if (!record(value) || Object.keys(value).sort().join() !==
      ["actor_role", "actor_staff_id", "completed_at", "examination_occurred"].sort().join() ||
      !uuid(value.actor_staff_id) ||
      (value.actor_role !== "DOCTOR_OWNER" && value.actor_role !== "RECEPTIONIST") ||
      !instant(value.completed_at) || value.examination_occurred !== true) throw unavailable();
  return value as unknown as CompletionAttestation;
}

/**
 * Strict role-scoped Visit projection. A Receptionist payload carrying any
 * clinical key is rejected whole rather than rendered partially.
 */
export function readVisitDetail(value: unknown, expectedVisitId: string, doctor: boolean): VisitDetail {
  if (!record(value)) throw unavailable();
  const expectedKeys = doctor ? [...OPERATIONAL_FIELDS, ...CLINICAL_FIELDS] : [...OPERATIONAL_FIELDS];
  if (Object.keys(value).sort().join() !== expectedKeys.sort().join()) throw unavailable();
  if (value.visit_id !== expectedVisitId || !uuid(value.appointment_id) ||
      !uuid(value.patient_id) || !uuid(value.doctor_staff_id) ||
      !["In Examination", "Completed", "Cancelled"].includes(value.status as string) ||
      !canonicalDate(value.service_date) || !instant(value.admitted_at) ||
      !revision(value.visit_revision) || !revision(value.appointment_revision) ||
      !nullableRevision(value.claim_revision) ||
      !nullableRevision(value.source_decision_revision) ||
      !nullableRevision(value.followup_revision) ||
      !nullableRevision(value.authorization_revision) ||
      !(value.source_visit_id === null || uuid(value.source_visit_id))) throw unavailable();
  const attestation = readAttestation(value.completion_attestation);
  if ((value.status === "Completed") !== (attestation !== null)) throw unavailable();
  let clinical: VisitDetail["clinical"] = null;
  if (doctor) {
    clinical = {} as Record<ClinicalField, string | null>;
    for (const field of CLINICAL_FIELDS) {
      const authored = value[field];
      if (authored !== null && typeof authored !== "string") throw unavailable();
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

/**
 * Only explicitly changed fields are sent. Clearing a previously authored
 * field sends null; an untouched empty field sends nothing, so the two
 * remain distinguishable on the wire and in audit.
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
  if (!record(value)) throw unavailable();
  const fields = ["visit_id", "appointment_id", "status", "visit_revision",
    "appointment_revision", "claim_revision",
    ...(completing ? ["completion_attestation"] : [])];
  if (Object.keys(value).sort().join() !== fields.sort().join() ||
      value.visit_id !== visit.visit_id || value.appointment_id !== visit.appointment_id ||
      value.status !== (completing ? "Completed" : "Cancelled") ||
      value.visit_revision !== visit.visit_revision ||
      value.appointment_revision !== visit.appointment_revision + 1 ||
      value.claim_revision !==
        (visit.claim_revision === null ? null : visit.claim_revision + 1)) throw unavailable();
  if (completing && readAttestation(value.completion_attestation) === null) throw unavailable();
  return value as unknown as MutationReceipt;
}

export function readClinicalReceipt(value: unknown, visit: VisitDetail): MutationReceipt {
  if (!record(value) ||
      Object.keys(value).sort().join() !==
        ["appointment_id", "appointment_revision", "status", "visit_id", "visit_revision"].sort().join() ||
      value.visit_id !== visit.visit_id || value.appointment_id !== visit.appointment_id ||
      value.status !== visit.status ||
      value.visit_revision !== visit.visit_revision + 1 ||
      value.appointment_revision !== visit.appointment_revision) throw unavailable();
  return { ...(value as unknown as MutationReceipt), claim_revision: visit.claim_revision };
}

const DECISION_KINDS = ["DEFAULT", "OPTED_OUT", "DEADLINE", "NO_DECISION", "ANCESTRY_UNKNOWN"];

export function readDecisionControl(value: unknown): DecisionControl | null {
  if (value === undefined || value === null) return null;
  if (!record(value) || !uuid(value.source_visit_id) ||
      !DECISION_KINDS.includes(value.kind as string) ||
      !(value.deadline_date === null || canonicalDate(value.deadline_date)) ||
      !(value.actor_role === null ||
        value.actor_role === "DOCTOR_OWNER" || value.actor_role === "RECEPTIONIST") ||
      typeof value.can_revise !== "boolean" ||
      !(value.completion_local_date === null || canonicalDate(value.completion_local_date)) ||
      !revision(value.source_decision_revision) || !revision(value.visit_revision) ||
      !revision(value.followup_revision)) throw unavailable();
  if (value.kind === "DEADLINE" && value.deadline_date === null) throw unavailable();
  if (value.kind !== "DEADLINE" && value.deadline_date !== null) throw unavailable();
  return value as unknown as DecisionControl;
}

export function readFollowupControl(value: unknown): FollowupControl | null {
  if (value === undefined || value === null) return null;
  if (!record(value) || !uuid(value.source_visit_id) || !uuid(value.claim_id) ||
      !revision(value.claim_revision) || !revision(value.authorization_revision) ||
      !revision(value.source_decision_revision) || !revision(value.visit_revision) ||
      !revision(value.followup_revision) ||
      !DECISION_KINDS.includes(value.decision_kind as string) ||
      !(value.decision_deadline_date === null || canonicalDate(value.decision_deadline_date)) ||
      !(value.decision_actor_role === null ||
        value.decision_actor_role === "DOCTOR_OWNER" ||
        value.decision_actor_role === "RECEPTIONIST") ||
      typeof value.can_extend !== "boolean" ||
      !(value.approved_deadline === null || value.approved_deadline === undefined ||
        canonicalDate(value.approved_deadline))) throw unavailable();
  let extension: FollowupControl["current_extension"] = null;
  if (value.current_extension !== null && value.current_extension !== undefined) {
    const candidate = value.current_extension;
    if (!record(candidate) || !uuid(candidate.event_id) ||
        !canonicalDate(candidate.extended_deadline)) throw unavailable();
    extension = candidate as FollowupControl["current_extension"];
  }
  return {
    ...(value as unknown as FollowupControl),
    approved_deadline: (value.approved_deadline as string | null | undefined) ?? null,
    current_extension: extension,
  };
}

/** Selected-record Appointment context; pricing/intake fields are dropped. */
export function readAppointmentContext(value: unknown, expectedId: string): AppointmentContext {
  if (!record(value) || value.id !== expectedId || !uuid(value.patient_id) ||
      !uuid(value.doctor_staff_id) || !canonicalDate(value.service_date) ||
      typeof value.status !== "string" || typeof value.service_type !== "string" ||
      typeof value.classification !== "string" || typeof value.lane !== "string" ||
      !(typeof value.number === "number" && Number.isSafeInteger(value.number) && value.number >= 1) ||
      !revision(value.revision)) throw unavailable();
  return {
    id: value.id, patient_id: value.patient_id, doctor_staff_id: value.doctor_staff_id,
    service_date: value.service_date, status: value.status,
    service_type: value.service_type, classification: value.classification,
    lane: value.lane, number: value.number, revision: value.revision,
    decision_control: readDecisionControl(value.decision_control),
    followup_control: readFollowupControl(value.followup_control),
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
      value.followup_revision !== expected.followupRevision || !uuid(value.event_id) ||
      (value.actor_role !== "DOCTOR_OWNER" && value.actor_role !== "RECEPTIONIST") ||
      !record(value.followup_decision) || value.followup_decision.kind !== kind) {
    throw unavailable();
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

export function readExtensionReceipt(
  value: unknown, visitId: string, appointmentId: string, deadline: string,
  expected: {
    claimRevision: number; authorizationRevision: number;
    sourceDecisionRevision: number; visitRevision: number;
    followupRevision: number; appointmentRevision: number;
  },
): ExtensionReceipt {
  if (!record(value) || value.visit_id !== visitId ||
      value.appointment_id !== appointmentId || value.extended_deadline !== deadline ||
      value.revision !== expected.authorizationRevision + 1 ||
      value.authorization_revision !== expected.authorizationRevision + 1 ||
      value.claim_revision !== expected.claimRevision || !uuid(value.claim_id) ||
      value.source_decision_revision !== expected.sourceDecisionRevision ||
      value.visit_revision !== expected.visitRevision ||
      value.followup_revision !== expected.followupRevision ||
      value.appointment_revision !== expected.appointmentRevision ||
      !uuid(value.event_id) ||
      (value.actor_role !== "DOCTOR_OWNER" && value.actor_role !== "RECEPTIONIST")) {
    throw unavailable();
  }
  return value as unknown as ExtensionReceipt;
}

/**
 * Extension readback against the confirmed Appointment's followup_control.
 * The source Visit read cannot verify an extension: its claim-family tokens
 * bind only a claim targeting the Visit's own Appointment, so
 * authorization_revision is null on the source Visit. Frozen approved terms
 * must be unchanged and the current extension must cover the receipt.
 */
export function extensionReadbackMatches(
  context: AppointmentContext, receipt: ExtensionReceipt,
  frozenApprovedDeadline: string | null,
): boolean {
  const control = context.followup_control;
  return context.id === receipt.appointment_id && control !== null &&
    control.source_visit_id === receipt.visit_id &&
    control.claim_id === receipt.claim_id &&
    control.claim_revision === receipt.claim_revision &&
    control.authorization_revision >= receipt.authorization_revision &&
    control.source_decision_revision >= receipt.source_decision_revision &&
    control.approved_deadline === frozenApprovedDeadline &&
    control.current_extension !== null &&
    control.current_extension.extended_deadline >= receipt.extended_deadline;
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
