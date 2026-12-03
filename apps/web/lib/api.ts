export type Session = {
  id: string;
  organization_id: string;
  role: "DOCTOR_OWNER" | "RECEPTIONIST";
  revision: number;
  operational_manager: boolean;
};

export type ApiEnvelope<T> = { data: T; revision?: number; event_id?: string };
type ApiOptions = {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  body?: unknown;
  signal?: AbortSignal;
  idempotencyKey?: string;
};

export const SESSION_LOST = "carepulse:session-lost";
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId?: string;

  constructor(status: number, code: string, requestId?: string) {
    super(code);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

function isRecord(input: unknown): input is Record<string, unknown> {
  return !!input && typeof input === "object" && !Array.isArray(input);
}

function errorFrom(status: number, payload: unknown): ApiError {
  const error = isRecord(payload) && isRecord(payload.error) ? payload.error : {};
  const code = typeof error.code === "string" && /^[A-Z][A-Z0-9_]{0,63}$/.test(error.code)
    ? error.code : "UNAVAILABLE";
  const requestId = typeof error.request_id === "string" && UUID_PATTERN.test(error.request_id)
    ? error.request_id : undefined;
  return new ApiError(status, code, requestId);
}

function requestPath(path: string): string {
  const base = "https://carepulse.invalid";
  const url = new URL(path, base);
  if (!path.startsWith("/api/") || url.origin !== base || !url.pathname.startsWith("/api/") || url.hash || path.includes("\\")) {
    throw new TypeError("Only same-origin API paths are supported");
  }
  return url.pathname + url.search;
}

async function fetchJson(path: string, options: ApiOptions): Promise<Response> {
  const method = options.method ?? "GET";
  const headers = new Headers({ Accept: "application/json" });
  if (method !== "GET") headers.set("X-Requested-With", "XMLHttpRequest");
  if (options.body !== undefined) headers.set("Content-Type", "application/json");
  if (options.idempotencyKey) headers.set("Idempotency-Key", options.idempotencyKey);
  const body = options.body === undefined ? undefined : JSON.stringify(options.body);
  try {
    return await fetch(path, { method, body, headers, signal: options.signal, credentials: "same-origin", cache: "no-store", redirect: "error" });
  } catch (error) {
    options.signal?.throwIfAborted();
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, "NETWORK_ERROR");
  }
}

export async function apiRequest<T>(path: string, options: ApiOptions = {}): Promise<T> {
  options.signal?.throwIfAborted();
  const response = await fetchJson(requestPath(path), options);
  options.signal?.throwIfAborted();
  if (response.status === 401 && typeof window !== "undefined") window.dispatchEvent(new Event(SESSION_LOST));
  let payload: unknown;
  try { payload = await response.json(); }
  catch {
    options.signal?.throwIfAborted();
    throw errorFrom(response.ok ? 503 : response.status, null);
  }
  options.signal?.throwIfAborted();
  if (!response.ok) throw errorFrom(response.status, payload);
  if (!isRecord(payload) || !Object.hasOwn(payload, "data")) throw new ApiError(503, "UNAVAILABLE");
  return payload as T;
}

export function parseSession(payload: unknown): Session {
  const staff = isRecord(payload) && isRecord(payload.data) ? payload.data : null;
  if (!staff || typeof staff.id !== "string" || typeof staff.organization_id !== "string" ||
      !UUID_PATTERN.test(staff.id) || !UUID_PATTERN.test(staff.organization_id) || (staff.role !== "DOCTOR_OWNER" && staff.role !== "RECEPTIONIST") ||
      typeof staff.revision !== "number" || !Number.isSafeInteger(staff.revision) || staff.revision < 0) {
    throw new ApiError(503, "UNAVAILABLE");
  }
  return {
    id: staff.id, organization_id: staff.organization_id, role: staff.role, revision: staff.revision,
    operational_manager: staff.role === "RECEPTIONIST" && staff.operational_manager === true,
  };
}

export async function getSession(signal?: AbortSignal): Promise<Session> {
  return parseSession(await apiRequest<unknown>("/api/session", { signal }));
}

export type Command = { path: string; body: object; key: string };

export function createCommand(path: string, body: object): Command {
  return { path, body: structuredClone(body), key: crypto.randomUUID() };
}

export function isUnknownOutcome(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 0 || error.status >= 500);
}
