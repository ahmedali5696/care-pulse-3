import { ApiError } from "../../lib/api";
import { parseQualifiedInstant } from "../../lib/format";
import type { SlotSelection } from "./calendar";

export type ServiceType = "NEW_EXAMINATION" | "FOLLOW_UP";
export type DiscountType = "NONE" | "FIXED" | "PERCENT";
export type Discount = { discount_type: DiscountType; discount_value: string; discount_reason: string | null };
export type PriceQuote = {
  service_type: ServiceType; classification?: "URGENT"; base_egp: string; net_egp: string; discount_type: DiscountType;
  discount_value: string; is_free: boolean; price_revision: number; followup_revision?: number;
};
export type DecisionControl = {
  source_visit_id: string; source_decision_revision: number; visit_revision: number; followup_revision: number;
  kind: string; actor_role: string | null; deadline_date: string | null;
  completion_local_date: string | null; can_revise: boolean;
};
export type Qualification = {
  patient_id: string; intended_service_date: string; requested_service_type: "FOLLOW_UP";
  actual_service_type: ServiceType; preferential_available: boolean;
  source_visit_id: string | null; source_decision_revision: number | null; visit_revision: number | null;
  price_revision: number; followup_revision: number; schedule_revision: number;
  price_quote: PriceQuote | null; decision_control?: DecisionControl;
};
export type SourceChoice = { appointmentId: string; qualification: Qualification };
export type BookingIntent = "new" | "preferential" | "fallback" | "exception";
export type BookingBody = {
  patient_id: string; service_date: string; requested_service_type: ServiceType;
  starts_at?: string; ends_at?: string; discount: Discount;
  expected_base_egp: string; expected_net_egp: string; expected_price_revision: number;
  expected_schedule_revision: number; expected_capacity_revision?: number;
  expected_followup_revision?: number; source_visit_id?: string;
  expected_source_decision_revision?: number; expected_visit_revision?: number;
  fallback_acknowledgment?: { service_type: "NEW_EXAMINATION"; discount_reaffirmed: true };
  new_booking_date_exception?: { selected_service_date: string; reason?: string };
  physical_presence_confirmed?: true;
};
export type BookingReceipt = {
  id: string; patient_id: string; service_date: string; status: string; service_type: ServiceType;
  classification: string; lane: string; booking_mode: string; starts_at: string | null; ends_at: string | null;
  number: number; revision: number; base_egp: string; net_egp: string; creation_standard_base_egp: string;
  discount_type: DiscountType; discount_value: string; discount_reason: string | null;
  is_free: boolean; pricing_version: number;
};

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const MONEY = /^(0|[1-9][0-9]*)\.\d{2}$/;
const DECIMAL = /^(0|[1-9][0-9]*)(\.\d+)?$/;
export const noDiscount: Discount = { discount_type: "NONE", discount_value: "0.00", discount_reason: null };

function revision(input: unknown): input is number {
  return typeof input === "number" && Number.isSafeInteger(input) && input >= 0;
}

export function validDiscountValue(discount: Discount): boolean {
  if (discount.discount_type === "NONE") return discount.discount_value === "0.00";
  return (discount.discount_type === "FIXED" ? /^(0|[1-9][0-9]*)(\.\d{1,2})?$/ :
    /^(?:(?:0|[1-9][0-9]?)(?:\.\d+)?|100(?:\.0+)?)$/).test(discount.discount_value);
}

export function validDiscountReason(discount: Discount): boolean {
  return discount.discount_type === "NONE" ||
    (!!discount.discount_reason?.trim() && !discount.discount_reason.includes("\0"));
}

export function discountReady(discount: Discount): boolean {
  return validDiscountValue(discount) && validDiscountReason(discount);
}

export function quoteService(intent: BookingIntent): ServiceType {
  return intent === "preferential" || intent === "exception" ? "FOLLOW_UP" : "NEW_EXAMINATION";
}

function hasSourceTokens(qualification: Qualification): boolean {
  return typeof qualification.source_visit_id === "string" && UUID.test(qualification.source_visit_id) &&
    revision(qualification.source_decision_revision) && revision(qualification.visit_revision);
}

export function canRequestException(qualification: Qualification, role: string): boolean {
  const control = qualification.decision_control;
  return !qualification.preferential_available && hasSourceTokens(qualification) &&
    !!control?.can_revise && !!control.completion_local_date &&
    qualification.intended_service_date >= control.completion_local_date &&
    (control.kind === "DEFAULT" || control.kind === "NO_DECISION" || control.kind === "DEADLINE") &&
    !(role === "RECEPTIONIST" && control.kind === "DEADLINE" && control.actor_role === "DOCTOR_OWNER");
}

export function validateQualification(qualification: Qualification, patientId: string, serviceDate: string) {
  if (!qualification || qualification.patient_id !== patientId || qualification.intended_service_date !== serviceDate ||
    qualification.requested_service_type !== "FOLLOW_UP" ||
    typeof qualification.preferential_available !== "boolean" ||
    qualification.actual_service_type !== (qualification.preferential_available ? "FOLLOW_UP" : "NEW_EXAMINATION") ||
    !revision(qualification.price_revision) || !revision(qualification.followup_revision) ||
    !revision(qualification.schedule_revision) || (qualification.source_visit_id !== null && !hasSourceTokens(qualification)) ||
    (qualification.preferential_available && !hasSourceTokens(qualification))) {
    throw new ApiError(503, "UNAVAILABLE");
  }
  const control = qualification.decision_control;
  if (control && (control.source_visit_id !== qualification.source_visit_id ||
      control.source_decision_revision !== qualification.source_decision_revision ||
      control.visit_revision !== qualification.visit_revision ||
      control.followup_revision !== qualification.followup_revision || typeof control.can_revise !== "boolean")) {
    throw new ApiError(503, "UNAVAILABLE");
  }
  if (qualification.price_quote !== null) {
    const quote = validateQuote(qualification.price_quote, qualification.actual_service_type, noDiscount);
    if (quote.price_revision !== qualification.price_revision || quote.followup_revision !== qualification.followup_revision) {
      throw new ApiError(503, "UNAVAILABLE");
    }
  }
  return qualification;
}

export function validateQuote(quote: PriceQuote, service: ServiceType, discount: Discount): PriceQuote {
  if (!quote || quote.service_type !== service || quote.discount_type !== discount.discount_type ||
      !MONEY.test(quote.base_egp) || !MONEY.test(quote.net_egp) || typeof quote.is_free !== "boolean" ||
      !revision(quote.price_revision) || (service === "FOLLOW_UP" && !revision(quote.followup_revision)) ||
      typeof quote.discount_value !== "string" || !DECIMAL.test(quote.discount_value) ||
      !sameDecimal(quote.discount_value, discount.discount_value) || quote.is_free !== (quote.net_egp === "0.00")) {
    throw new ApiError(503, "UNAVAILABLE");
  }
  return quote;
}

type BookingTerms = {
  patientId: string; selection: SlotSelection; intent: BookingIntent; discount: Discount;
  quote: PriceQuote; source: SourceChoice | null; exceptionReason: string;
};

export function bookingBody(terms: BookingTerms): BookingBody {
  const { patientId, selection, intent, discount, quote, source, exceptionReason } = terms;
  const body: BookingBody = {
    patient_id: patientId, service_date: selection.serviceDate,
    requested_service_type: intent === "new" ? "NEW_EXAMINATION" : "FOLLOW_UP",
    discount, expected_base_egp: quote.base_egp, expected_net_egp: quote.net_egp,
    expected_price_revision: quote.price_revision, expected_schedule_revision: selection.scheduleRevision,
  };
  if (selection.startsAt && selection.endsAt) {
    body.starts_at = selection.startsAt; body.ends_at = selection.endsAt;
  }
  if (selection.capacityRevision !== undefined) body.expected_capacity_revision = selection.capacityRevision;
  if (intent !== "new" && source) {
    const q = source.qualification;
    body.expected_followup_revision = q.followup_revision;
    if (hasSourceTokens(q)) {
      body.source_visit_id = q.source_visit_id!;
      body.expected_source_decision_revision = q.source_decision_revision!;
      body.expected_visit_revision = q.visit_revision!;
    }
    if (intent === "fallback") body.fallback_acknowledgment = { service_type: "NEW_EXAMINATION", discount_reaffirmed: true };
    if (intent === "exception") body.new_booking_date_exception = {
      selected_service_date: selection.serviceDate, ...(exceptionReason.trim() ? { reason: exceptionReason.trim() } : {}),
    };
  }
  return body;
}

export function quoteMatchesSource(quote: PriceQuote, source: SourceChoice | null, selection: SlotSelection): boolean {
  if (!source) return true;
  const q = source.qualification;
  return quote.price_revision === q.price_revision && selection.scheduleRevision === q.schedule_revision &&
    (quote.followup_revision === undefined || quote.followup_revision === q.followup_revision);
}

function sameDecimal(left: string, right: string) {
  const canonical = (decimal: string) => decimal.includes(".") ? decimal.replace(/0+$/, "").replace(/\.$/, "") : decimal;
  return canonical(left) === canonical(right);
}

function receiptFieldsValid(receipt: BookingReceipt) {
  return !!receipt && UUID.test(receipt.id) && revision(receipt.revision) && revision(receipt.pricing_version) &&
    Number.isSafeInteger(receipt.number) && receipt.number > 0 && MONEY.test(receipt.base_egp) &&
    MONEY.test(receipt.net_egp) && MONEY.test(receipt.creation_standard_base_egp) &&
    typeof receipt.discount_value === "string" && typeof receipt.is_free === "boolean" &&
    (receipt.discount_type === "PERCENT" ? DECIMAL.test(receipt.discount_value) : MONEY.test(receipt.discount_value));
}

function matchingInterval(receipt: BookingReceipt, body: BookingBody) {
  if (!body.starts_at && !body.ends_at) {
    return receipt.booking_mode === "OPEN" && receipt.starts_at === null && receipt.ends_at === null;
  }
  if (receipt.booking_mode !== "EXACT_TIME" || !receipt.starts_at || !receipt.ends_at || !body.starts_at || !body.ends_at) return false;
  try {
    return parseQualifiedInstant(receipt.starts_at).getTime() === parseQualifiedInstant(body.starts_at).getTime() &&
      parseQualifiedInstant(receipt.ends_at).getTime() === parseQualifiedInstant(body.ends_at).getTime();
  } catch (error) {
    if (error instanceof RangeError) return false;
    throw error;
  }
}

export function validateUrgentQuote(quote: PriceQuote, discount: Discount): PriceQuote {
  const checked = validateQuote(quote, "NEW_EXAMINATION", discount);
  if (checked.classification !== "URGENT" || checked.is_free || checked.net_egp === "0.00") {
    throw new ApiError(503, "UNAVAILABLE");
  }
  return checked;
}

export function validateReceipt(
  receipt: BookingReceipt, body: BookingBody,
  expectedStatus = "Booked", expectedClassification = "ROUTINE", expectedLane = "MAIN",
): BookingReceipt {
  const service = body.fallback_acknowledgment ? "NEW_EXAMINATION" : body.requested_service_type;
  if (!receiptFieldsValid(receipt) || receipt.patient_id !== body.patient_id || receipt.service_date !== body.service_date ||
      receipt.status !== expectedStatus || receipt.service_type !== service || receipt.classification !== expectedClassification ||
      receipt.lane !== expectedLane || receipt.base_egp !== body.expected_base_egp || receipt.net_egp !== body.expected_net_egp ||
      receipt.discount_type !== body.discount.discount_type || !sameDecimal(receipt.discount_value, body.discount.discount_value) ||
      receipt.discount_reason !== body.discount.discount_reason || receipt.is_free !== (receipt.net_egp === "0.00") ||
      !matchingInterval(receipt, body)) {
    throw new ApiError(503, "UNAVAILABLE");
  }
  return receipt;
}

export type FollowupControl = {
  source_visit_id: string; claim_id: string; claim_revision: number; authorization_revision: number;
  source_decision_revision: number; visit_revision: number; followup_revision: number;
  decision_kind: string; decision_deadline_date: string | null; decision_actor_role: string | null;
  can_extend: boolean; approved_deadline?: string | null;
  current_extension?: { event_id: string; extended_deadline: string } | null;
};
export type CancellationControl = Pick<FollowupControl,
  "source_visit_id" | "claim_id" | "claim_revision" | "authorization_revision" | "source_decision_revision">;

export type AppointmentDetail = BookingReceipt & {
  doctor_staff_id: string; history?: unknown[];
  followup_control?: FollowupControl | null;
};

const DATE_ONLY = /^\d{4}-\d{2}-\d{2}$/;

function canonicalDate(input: unknown): input is string {
  if (typeof input !== "string" || !DATE_ONLY.test(input) || input.startsWith("0000")) return false;
  const date = new Date(`${input}T00:00:00Z`);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === input;
}

export function validateFollowupControl(control: unknown): CancellationControl {
  if (!control || typeof control !== "object") throw new ApiError(503, "UNAVAILABLE");
  const value = control as CancellationControl;
  if (typeof value.source_visit_id !== "string" || !UUID.test(value.source_visit_id) ||
      typeof value.claim_id !== "string" || !UUID.test(value.claim_id) ||
      ![value.claim_revision, value.authorization_revision, value.source_decision_revision].every(revision)) {
    throw new ApiError(503, "UNAVAILABLE");
  }
  return value;
}

export function hasRescheduleEvidence(control: CancellationControl | null | undefined): control is FollowupControl {
  if (!control) return false;
  const move = control as FollowupControl;
  if (!canonicalDate(move.approved_deadline) ||
      ![move.visit_revision, move.followup_revision].every(revision) || typeof move.can_extend !== "boolean" ||
      !["DEFAULT", "NO_DECISION", "DEADLINE", "OPTED_OUT"].includes(move.decision_kind) ||
      !(move.decision_actor_role === null ? move.decision_kind === "NO_DECISION" :
        ["DOCTOR_OWNER", "RECEPTIONIST"].includes(move.decision_actor_role)) ||
      !(move.decision_kind === "DEADLINE" ? canonicalDate(move.decision_deadline_date) : move.decision_deadline_date === null)) return false;
  const extension = move.current_extension;
  return extension === null || (!!extension && typeof extension.event_id === "string" && UUID.test(extension.event_id) &&
    canonicalDate(extension.extended_deadline) && extension.extended_deadline > move.approved_deadline);
}

export function verifyFrozenSnapshot(current: BookingReceipt, receipt: BookingReceipt) {
  const frozen = ["id", "patient_id", "service_type", "base_egp", "net_egp", "creation_standard_base_egp",
    "discount_type", "discount_value", "discount_reason", "is_free", "pricing_version"] as const;
  if (!receiptFieldsValid(current) || frozen.some(field => current[field] !== receipt[field])) {
    throw new ApiError(503, "UNAVAILABLE");
  }
}
