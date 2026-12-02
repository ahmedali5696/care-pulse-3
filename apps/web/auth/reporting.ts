import { reportRangeLimit } from "../config.ts";
import { failure } from "./http.ts";
import { forwardPrivate } from "./proxy.ts";
import { canonicalQuery } from "./signing.ts";

const BASE_METRICS = new Set([
  "TODAY_BOOKINGS_TOTAL", "TODAY_BOOKED_CURRENT", "TODAY_WAITING",
  "TODAY_IN_EXAMINATION", "TODAY_COMPLETED", "TODAY_CANCELLED_SERVICE",
  "TODAY_NO_SHOW", "GROSS_SCHEDULED_APPOINTMENTS", "CANCELLATION_EVENTS",
  "COMPLETED_EXAMINATION_VALUE_EGP", "PATIENT_FLOW", "UNIQUE_PATIENTS_SERVED",
]);

const REPORT_ROUTES = {
  dictionary: {
    path: "/v1/metrics/dictionary", purpose: "METRIC_DICTIONARY_READ", keys: [],
  },
  dashboard: {
    path: "/v1/dashboard", purpose: "DASHBOARD_READ", keys: ["service_date"],
  },
  trends: {
    path: "/v1/reports/trends", purpose: "REPORT_TRENDS_READ",
    keys: ["start_date", "end_date", "metric", "bucket"],
    bound: "CP_REPORT_TRENDS_MAX_DAYS",
  },
  throughput: {
    path: "/v1/reports/throughput", purpose: "REPORT_THROUGHPUT_READ",
    keys: ["start_at", "end_at", "bucket"],
    bound: "CP_REPORT_THROUGHPUT_MAX_SECONDS",
  },
} as const;

type ReportRoute = keyof typeof REPORT_ROUTES;

function exactQuery(request: Request, keys: readonly string[]): Record<string, string> | null {
  try {
    const params = new URLSearchParams(canonicalQuery(new URL(request.url).search.slice(1)));
    if (params.size !== keys.length || !keys.every((key) => params.getAll(key).length === 1)) {
      return null;
    }
    return Object.fromEntries(params);
  } catch {
    return null;
  }
}

function utcSeconds(instant: string): number {
  if (!/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$/.test(instant) ||
      instant.startsWith("0000")) return NaN;
  const milliseconds = Date.parse(instant);
  if (!Number.isFinite(milliseconds) ||
      new Date(milliseconds).toISOString() !== instant.replace(/Z$/, ".000Z")) return NaN;
  return milliseconds / 1000;
}

// Calendar day arithmetic uses date labels, independent of Cairo DST day lengths.
function calendarDay(day: string): number {
  return utcSeconds(`${day}T00:00:00Z`) / 86400;
}

function withinSpan(start: number, end: number, maximum: number): boolean {
  return end > start && end - start <= maximum;
}

function validSelectors(route: ReportRoute, query: Record<string, string>, maximum: number): boolean {
  switch (route) {
    case "dictionary": return true;
    case "dashboard": return Number.isFinite(calendarDay(query.service_date));
    case "trends":
      return BASE_METRICS.has(query.metric) && ["day", "week", "month"].includes(query.bucket) &&
        withinSpan(calendarDay(query.start_date), calendarDay(query.end_date), maximum);
    case "throughput":
      return query.bucket === "day" &&
        withinSpan(utcSeconds(query.start_at), utcSeconds(query.end_at), maximum);
  }
}

export function reportRead(request: Request, route: ReportRoute): Promise<Response> | Response {
  const approved = REPORT_ROUTES[route];
  let maximum = 0;
  try {
    if ("bound" in approved) maximum = reportRangeLimit(approved.bound);
  } catch {
    return failure(503);
  }
  const query = exactQuery(request, approved.keys);
  if (!query || !validSelectors(route, query, maximum)) return failure(422);
  return forwardPrivate(request, { path: approved.path, purpose: approved.purpose, method: "GET" });
}
