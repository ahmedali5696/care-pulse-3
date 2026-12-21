import { ApiError, type ApiEnvelope, type Command } from "../../lib/api";
import { validDiscoveryPage } from "./discovery-page";

export const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export const DATE = /^\d{4}-\d{2}-\d{2}$/;
export type Lane = "MAIN" | "EMERGENCY";
export const LANES: readonly Lane[] = ["MAIN", "EMERGENCY"];

export type QueueEntry = {
  queue_entry_id: string; appointment_id: string; patient_id: string; patient_name: string;
  patient_archived: boolean; service_date: string; lane: Lane; classification: string;
  service_type: string; status: string; booking_number: number; position: number;
  arrival_sequence: number; routine_rank: number | null; attested_by_staff_id: string;
  attested_at: string; appointment_revision: number; queue_entry_revision: number;
};
export type QueueLane = {
  service_date: string; lane: Lane; queue_day_id: string | null; queue_day_revision: number;
  queue_policy_version: number | null; routine_order: string | null; late_depth: number | null;
  arrival_counter: number; routine_cursor: number; paused: boolean; admission_mode: string;
  admission_policy_version: number; examination_capacity: number; capacity_policy_version: number;
  control_revision: number; active_in_examination_count: number; total_waiting: number;
  limit: number; offset: number; entries: QueueEntry[];
};
export type Confirmation = { id: string; issued_at?: string; expires_at: string };
export type UsableConfirmation = {
  id: string; expires_at: string; appointment_revision: number; queue_day_revision: number;
  control_revision: number; capacity_revision: number; admission_revision: number;
};
export type Discovery = {
  appointment_id: string; date: string; lane: Lane; control_revision: number;
  limit: number; offset: number; total: number; items: Confirmation[];
};
export type PlacementProjection = {
  date: string; queue_day_revision: number;
  entries: { queue_entry_id: string; routine_rank: number; queue_entry_revision: number }[];
};
export type AdmitProjection = {
  visit_id: string; appointment_id: string; patient_id: string; service_date: string;
  lane: Lane; status: string; appointment_revision: number; queue_day_revision: number;
  queue_entry_revision: number; control_revision: number; capacity_revision: number;
  admission_revision: number; routine_cursor: number; confirmation_id: string | null;
  admitted_at: string;
};
export type ControlProjection = {
  capacity: number; paused: boolean; capacity_revision: number; control_revision: number;
};
export type IssuedConfirmation = {
  id: string; state: string; issued_at: string; expires_at: string;
  appointment_revision: number; queue_day_revision: number; control_revision: number;
  capacity_revision: number; admission_revision: number;
};
export type RevokeProjection = {
  id: string; state: string; revoked_at: string; control_revision: number;
};
export type VisitSummary = {
  visit_id: string; appointment_id: string; patient_id: string; status: string;
  visit_revision: number; admitted_at: string;
};

const unavailable = () => new ApiError(503, "UNAVAILABLE");
const record = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === "object" && !Array.isArray(value);
const integer = (value: unknown, minimum = 0): value is number =>
  typeof value === "number" && Number.isSafeInteger(value) && value >= minimum;
const revision = (value: unknown): value is number => integer(value, 0);
const text = (value: unknown): value is string => typeof value === "string" && value.length > 0;
const uuid = (value: unknown): value is string => typeof value === "string" && UUID.test(value);
const dateValue = (value: unknown): value is string =>
  typeof value === "string" && DATE.test(value) && !Number.isNaN(Date.parse(`${value}T12:00:00Z`));
const instant = (value: unknown): value is string =>
  typeof value === "string" &&
  /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(value) &&
  !Number.isNaN(Date.parse(value));

function entryOf(value: unknown, date: string, lane: Lane, position: number): QueueEntry {
  if (!record(value)) throw unavailable();
  const entry = value;
  const rank = entry.routine_rank;
  if (
    !uuid(entry.queue_entry_id) || !uuid(entry.appointment_id) || !uuid(entry.patient_id) ||
    typeof entry.patient_name !== "string" || typeof entry.patient_archived !== "boolean" ||
    entry.service_date !== date || entry.lane !== lane || !text(entry.classification) ||
    !text(entry.service_type) || entry.status !== "Waiting" || !integer(entry.booking_number, 1) ||
    entry.position !== position || !integer(entry.arrival_sequence, 1) ||
    !(rank === null || integer(rank, 1)) || !uuid(entry.attested_by_staff_id) ||
    !instant(entry.attested_at) || !revision(entry.appointment_revision) ||
    !integer(entry.queue_entry_revision, 1)
  ) throw unavailable();
  if ((entry.classification === "ROUTINE") !== (rank !== null)) throw unavailable();
  return entry as unknown as QueueEntry;
}

export function readLane(value: unknown, date: string, lane: Lane): QueueLane {
  if (!record(value)) throw unavailable();
  const data = value;
  const entries = data.entries;
  if (
    data.service_date !== date || data.lane !== lane || !(data.queue_day_id === null || uuid(data.queue_day_id)) ||
    !revision(data.queue_day_revision) || !(data.queue_policy_version === null || integer(data.queue_policy_version, 1)) ||
    !(data.routine_order === null || text(data.routine_order)) || !(data.late_depth === null || revision(data.late_depth)) ||
    !revision(data.arrival_counter) || !revision(data.routine_cursor) || typeof data.paused !== "boolean" ||
    !text(data.admission_mode) || !integer(data.admission_policy_version, 1) ||
    !integer(data.examination_capacity, 1) || !integer(data.capacity_policy_version, 1) ||
    !revision(data.control_revision) || !revision(data.active_in_examination_count) ||
    !revision(data.total_waiting) || !integer(data.limit, 1) || data.limit > 100 ||
    !revision(data.offset) || !Array.isArray(entries) || entries.length > data.limit ||
    entries.length > data.total_waiting
  ) throw unavailable();
  if (lane === "EMERGENCY" && data.routine_cursor !== 0) throw unavailable();
  const offset = data.offset;
  return {
    ...data,
    entries: entries.map((entry, index) =>
      entryOf(entry, date, lane, offset + index + 1)),
  } as unknown as QueueLane;
}

export function sameControls(main: QueueLane, emergency: QueueLane): boolean {
  return main.paused === emergency.paused && main.admission_mode === emergency.admission_mode &&
    main.admission_policy_version === emergency.admission_policy_version &&
    main.examination_capacity === emergency.examination_capacity &&
    main.capacity_policy_version === emergency.capacity_policy_version &&
    main.control_revision === emergency.control_revision &&
    main.active_in_examination_count === emergency.active_in_examination_count;
}

export function laneHead(lane: QueueLane): QueueEntry | null {
  return lane.entries.find((entry) => entry.position === 1) ?? null;
}

export function readUsableConfirmation(value: unknown): UsableConfirmation {
  if (!record(value) || !uuid(value.id) || !instant(value.expires_at) ||
    !revision(value.appointment_revision) || !revision(value.queue_day_revision) ||
    !revision(value.control_revision) || !revision(value.capacity_revision) ||
    !revision(value.admission_revision)) throw unavailable();
  return value as unknown as UsableConfirmation;
}

export function readPlacement(value: unknown): PlacementProjection {
  if (!record(value) || !dateValue(value.date) || !integer(value.queue_day_revision, 1) || !Array.isArray(value.entries)) {
    throw unavailable();
  }
  value.entries.forEach((entry, index) => {
    if (!record(entry) || !uuid(entry.queue_entry_id) || entry.routine_rank !== index + 1 ||
      !integer(entry.queue_entry_revision, 1)) throw unavailable();
  });
  return value as unknown as PlacementProjection;
}

export function readAdmit(value: unknown): AdmitProjection {
  if (!record(value)) throw unavailable();
  const visit = value;
  if (
    !uuid(visit.visit_id) || !uuid(visit.appointment_id) || !uuid(visit.patient_id) ||
    !dateValue(visit.service_date) || (visit.lane !== "MAIN" && visit.lane !== "EMERGENCY") ||
    !text(visit.status) || !revision(visit.appointment_revision) || !revision(visit.queue_day_revision) ||
    !revision(visit.queue_entry_revision) || !revision(visit.control_revision) ||
    !revision(visit.capacity_revision) || !revision(visit.admission_revision) ||
    !revision(visit.routine_cursor) || !(visit.confirmation_id === null || uuid(visit.confirmation_id)) ||
    !instant(visit.admitted_at)
  ) throw unavailable();
  return visit as unknown as AdmitProjection;
}

export function readControl(value: unknown): ControlProjection {
  if (!record(value) || !integer(value.capacity, 1) || typeof value.paused !== "boolean" ||
    !integer(value.capacity_revision, 1) || !integer(value.control_revision, 1)) throw unavailable();
  return {
    capacity: value.capacity, paused: value.paused,
    capacity_revision: value.capacity_revision, control_revision: value.control_revision,
  };
}

export function readIssuedConfirmation(value: unknown): IssuedConfirmation {
  if (!record(value) || !uuid(value.id) || value.state !== "ISSUED" || !instant(value.issued_at) ||
    !instant(value.expires_at) || !revision(value.appointment_revision) ||
    !revision(value.queue_day_revision) || !revision(value.control_revision) ||
    !revision(value.capacity_revision) || !revision(value.admission_revision)) throw unavailable();
  return value as unknown as IssuedConfirmation;
}

export function readRevoke(value: unknown): RevokeProjection {
  if (!record(value) || !uuid(value.id) || value.state !== "REVOKED" ||
    !instant(value.revoked_at) || !revision(value.control_revision)) throw unavailable();
  return {
    id: value.id, state: value.state,
    revoked_at: value.revoked_at, control_revision: value.control_revision,
  };
}

export function readVisit(value: unknown, visitId: string): VisitSummary {
  if (!record(value) || value.visit_id !== visitId || !uuid(value.appointment_id) ||
    !uuid(value.patient_id) || !text(value.status) || !revision(value.visit_revision) ||
    !instant(value.admitted_at)) throw unavailable();
  return {
    visit_id: value.visit_id, appointment_id: value.appointment_id,
    patient_id: value.patient_id, status: value.status,
    visit_revision: value.visit_revision, admitted_at: value.admitted_at,
  };
}

export function readDiscovery(value: unknown, appointment: string, date: string, lane: Lane): Discovery {
  if (!record(value) || value.appointment_id !== appointment || value.date !== date ||
    value.lane !== lane || !revision(value.control_revision) || !integer(value.limit, 1) ||
    value.limit > 100 || !revision(value.offset) || !revision(value.total) ||
    !Array.isArray(value.items) ||
    !validDiscoveryPage(value.offset, value.total, value.limit, value.items.length)) throw unavailable();
  value.items.forEach((item) => {
    if (!record(item) || !uuid(item.id) || !instant(item.expires_at)) throw unavailable();
  });
  const ids = value.items.map(item => (item as { id: string }).id);
  if (new Set(ids).size !== ids.length) throw unavailable();
  return value as unknown as Discovery;
}

export function lanePath(date: string, lane: Lane, limit = 100, offset = 0) {
  return `/api/queue?${new URLSearchParams({ date, lane, limit: String(limit), offset: String(offset) })}`;
}

const LANE_PAGE = 100;

export async function fetchLane(
  request: <T>(path: string, options?: { signal?: AbortSignal }) => Promise<T>,
  date: string, lane: Lane, offset: number, signal: AbortSignal,
): Promise<QueueLane> {
  const { data } = await request<ApiEnvelope<unknown>>(lanePath(date, lane, LANE_PAGE, offset), { signal });
  return readLane(data, date, lane);
}

// Collect the complete lane snapshot: every page must belong to one queue-day
// revision and total, cover the offsets exactly once, and contain unique cases.
// The page count is bounded by the server-reported total, not a local cap.
export async function fetchLaneSnapshot(
  request: <T>(path: string, options?: { signal?: AbortSignal }) => Promise<T>,
  date: string, lane: Lane, signal: AbortSignal,
): Promise<QueueLane> {
  const first = await fetchLane(request, date, lane, 0, signal);
  const pages = Math.ceil(first.total_waiting / first.limit);
  if (first.entries.length !== Math.min(first.limit, first.total_waiting)) throw unavailable();
  const entries = [...first.entries];
  for (let page = 1; page < pages; page++) {
    const offset = page * first.limit;
    const next = await fetchLane(request, date, lane, offset, signal);
    if (next.queue_day_id !== first.queue_day_id ||
        next.queue_day_revision !== first.queue_day_revision || next.total_waiting !== first.total_waiting ||
        next.offset !== offset || next.entries.length !== Math.min(first.limit, first.total_waiting - offset)) {
      throw new ApiError(409, "STALE_REVISION");
    }
    entries.push(...next.entries);
  }
  if (entries.length !== first.total_waiting ||
      new Set(entries.map(entry => entry.queue_entry_id)).size !== entries.length) throw unavailable();
  return { ...first, entries };
}

export async function fetchVisit(
  request: <T>(path: string, options?: { signal?: AbortSignal }) => Promise<T>,
  visitId: string, signal: AbortSignal,
): Promise<VisitSummary> {
  const { data } = await request<ApiEnvelope<unknown>>(`/api/visits/${visitId}`, { signal });
  return readVisit(data, visitId);
}

export function queueCommand(path: string, body: object): Command & { method: "POST" } {
  return { path, body: structuredClone(body), key: crypto.randomUUID(), method: "POST" };
}
