import { setTimeout as delay } from "node:timers/promises";
import { loadWebConfig, ssePolicy } from "../config.ts";
import { isCompatEnabled } from "../compat/admission.ts";
import { failure, validMutation } from "./http.ts";
import { boundedBody } from "./proxy.ts";
import { currentActor, type CurrentActor } from "./session.ts";
import { canonicalQuery, signRequest } from "./signing.ts";

const CURSOR = /^(?=.{66,2048}$)[A-Za-z0-9_-]+\.[0-9a-f]{64}$/;
const UUID = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/;
const KEY = /^[A-Za-z0-9._:-]{1,128}$/;
const EVENT_TYPE = /^[A-Za-z0-9_-]{1,128}$/;
const encoder = new TextEncoder();
const nativeStreams = new WeakSet<Request>();

// Only the ingress writer can cancel a pending native socket write on revocation.
export function nativeStreamRequest(url: URL, headers: Headers, signal: AbortSignal): Request {
  const request = new Request(url, { headers, signal });
  nativeStreams.add(request);
  return request;
}

type Selectors = { cursor?: string; limit: number };
type PrivateCall = {
  path: string;
  purpose: string;
  query?: Record<string, string | number | undefined>;
  body?: Uint8Array;
  key?: string;
};
type EventItem = Record<string, unknown> & {
  cursor: string; type: string; event_id: string; notification_id: string; notification_type: string;
};
type EventBatch = { items: EventItem[]; cursor: string; requires_snapshot: boolean };

function requireCondition(condition: unknown, status: 401 | 403 | 422 | 503 = 503): asserts condition {
  if (!condition) throw failure(status);
}

function errorResponse(error: unknown): Response {
  return error instanceof Response ? error : failure(503);
}

function querySelectors(request: Request, allowed: string[]): URLSearchParams {
  let query: URLSearchParams;
  try {
    query = new URLSearchParams(canonicalQuery(new URL(request.url).search.slice(1)));
  } catch {
    throw failure(422);
  }
  requireCondition([...query.keys()].every((name) => allowed.includes(name) && query.getAll(name).length === 1), 422);
  return query;
}

function streamSelectors(request: Request, maximum: number, headerCursor: string | null): Selectors {
  const query = querySelectors(request, ["cursor", "limit"]);
  requireCondition(headerCursor === null || !query.has("cursor"), 422);
  const cursor = headerCursor ?? query.get("cursor") ?? undefined;
  requireCondition(cursor === undefined || CURSOR.test(cursor), 422);
  const rawLimit = query.get("limit");
  requireCondition(rawLimit === null || /^[1-9][0-9]{0,9}$/.test(rawLimit), 422);
  const limit = rawLimit === null ? maximum : Number(rawLimit);
  requireCondition(limit <= maximum, 422);
  return { cursor, limit };
}

function sameActor(left: CurrentActor, right: CurrentActor): boolean {
  return left.sessionId === right.sessionId && left.userId === right.userId &&
    left.organizationId === right.organizationId && left.staffId === right.staffId &&
    left.role === right.role && left.securityRevision === right.securityRevision;
}

function withAbort<T>(signal: AbortSignal, operation: () => Promise<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) { reject(failure(503)); return; }
    const abort = () => reject(failure(503));
    signal.addEventListener("abort", abort, { once: true });
    operation().then(resolve, reject).finally(() => signal.removeEventListener("abort", abort));
  });
}

function privateQuery(call: PrivateCall): string {
  const entries = Object.entries(call.query ?? {}).flatMap(([key, val]) =>
    val === undefined ? [] : [[key, String(val)]]);
  return new URLSearchParams(entries).toString();
}

class EventTransport {
  readonly policy = ssePolicy(loadWebConfig().policy);
  readonly request: Request;
  private actor?: CurrentActor;

  constructor(request: Request) { this.request = request; }

  verifyPolicy(): ReturnType<typeof loadWebConfig> {
    const config = loadWebConfig();
    requireCondition(ssePolicy(config.policy).digest === this.policy.digest);
    return config;
  }

  private async authorizedConfig(signal: AbortSignal) {
    this.verifyPolicy();
    const actor = await currentActor(this.request);
    requireCondition(actor, 401);
    requireCondition(!isCompatEnabled());
    requireCondition(!this.actor || sameActor(this.actor, actor), 403);
    requireCondition(!signal.aborted);
    this.actor = actor;
    return { config: this.verifyPolicy(), actor };
  }

  async call(call: PrivateCall, signal: AbortSignal): Promise<Response> {
    return withAbort(signal, async () => {
      const { config, actor } = await this.authorizedConfig(signal);
      const method = call.body === undefined ? "GET" : "POST";
      const signed = signRequest({
        method, rawPath: call.path, rawQuery: privateQuery(call), body: call.body ?? new Uint8Array(),
        organizationId: actor.organizationId, staffId: actor.staffId, sessionId: actor.sessionId,
        role: actor.role, securityRevision: actor.securityRevision, purpose: call.purpose,
        idempotencyKey: call.key, keyId: config.signingKeyId, serviceKey: config.serviceKey,
        dbIdentityKeyId: config.dbIdentityKeyId, dbIdentityKey: config.dbIdentityKey,
      });
      if (method === "POST") signed.headers.set("Content-Type", "application/json");
      const target = `${config.apiUrl}${signed.path}${signed.query ? `?${signed.query}` : ""}`;
      const response = await fetch(target, {
        method, headers: signed.headers, body: call.body === undefined ? undefined : Buffer.from(call.body),
        cache: "no-store", redirect: "manual", signal,
      });
      requireCondition([200, 401, 403, 404, 409, 422, 429, 503].includes(response.status) &&
        response.headers.get("content-type")?.startsWith("application/json"));
      const safeResponse = new Response(response.body, { status: response.status, headers: {
        "Cache-Control": "no-store", "Content-Type": "application/json",
      } });
      if (!safeResponse.ok) throw safeResponse;
      return safeResponse;
    });
  }

  async batch(selectors: Selectors, signal: AbortSignal): Promise<EventBatch> {
    const response = await this.call({
      path: "/v1/events/stream", purpose: "EVENT_STREAM_READ",
      query: { ...selectors, policy_digest: this.policy.digest },
    }, signal);
    const batch: unknown = await withAbort(signal, () => response.json());
    return parseBatch(batch, selectors.limit);
  }
}

function record(input: unknown): input is Record<string, unknown> {
  return input !== null && typeof input === "object" && !Array.isArray(input);
}

function validCursor(input: unknown): input is string {
  return typeof input === "string" && CURSOR.test(input);
}

function validEvent(input: unknown): input is EventItem {
  return record(input) && validCursor(input.cursor) &&
    typeof input.type === "string" && EVENT_TYPE.test(input.type) &&
    typeof input.event_id === "string" && UUID.test(input.event_id) &&
    typeof input.notification_id === "string" && UUID.test(input.notification_id) &&
    typeof input.notification_type === "string" && EVENT_TYPE.test(input.notification_type);
}

function parseBatch(batch: unknown, limit: number): EventBatch {
  requireCondition(record(batch) && Array.isArray(batch.items) && batch.items.length <= limit &&
    batch.items.every(validEvent) && validCursor(batch.cursor) && typeof batch.requires_snapshot === "boolean");
  requireCondition(!batch.requires_snapshot || batch.items.length === 0);
  requireCondition(new Set(batch.items.map((entry: EventItem) => entry.cursor)).size === batch.items.length);
  return { items: batch.items, cursor: batch.cursor, requires_snapshot: batch.requires_snapshot };
}

const EVENT_FIELDS = [
  "event_id", "notification_id", "type", "aggregate_id", "aggregate_type", "appointment_id",
  "queue_day_id", "visit_id", "service_date", "status", "revision", "origin", "origin_role", "notification_type",
] as const;

function eventFrame(entry: EventItem): Uint8Array {
  const projection = Object.fromEntries(EVENT_FIELDS.flatMap((key) => {
    const field = entry[key];
    if (field === undefined) return [];
    requireCondition(field === null || typeof field === "string" ||
      (typeof field === "number" && Number.isSafeInteger(field)));
    return [[key, field]];
  }));
  return encoder.encode(`id: ${entry.cursor}\nevent: ${entry.type}\ndata: ${JSON.stringify(projection)}\n\n`);
}

class LiveStream {
  private readonly abort = new AbortController();
  private readonly transport: EventTransport;
  private readonly selectors: Selectors;
  private controller?: ReadableStreamDefaultController<Uint8Array>;
  private batch?: EventBatch;
  private cursor?: string;
  private lastPollAt = performance.now();
  private lastVerifiedAt = performance.now();
  private readonly disconnect = () => this.stop(true);

  constructor(transport: EventTransport, selectors: Selectors, batch: EventBatch) {
    this.transport = transport;
    this.selectors = selectors;
    this.batch = batch;
    this.cursor = selectors.cursor;
  }

  private async read(selectors: Selectors): Promise<EventBatch> {
    const deadline = this.lastVerifiedAt + this.transport.policy.maxRecheckMs;
    const remaining = deadline - performance.now();
    requireCondition(remaining > 0 && !this.abort.signal.aborted);
    const signal = AbortSignal.any([this.abort.signal, AbortSignal.timeout(Math.ceil(remaining))]);
    const batch = await this.transport.batch(selectors, signal);
    this.transport.verifyPolicy();
    requireCondition(!signal.aborted && performance.now() < deadline);
    this.lastVerifiedAt = performance.now();
    return batch;
  }

  start(controller: ReadableStreamDefaultController<Uint8Array>): void {
    this.controller = controller;
    const signal = this.transport.request.signal;
    signal.addEventListener("abort", this.disconnect, { once: true });
    if (signal.aborted) { this.stop(true); return; }
    void this.watch();
  }

  private async watch(): Promise<void> {
    try {
      while (!this.abort.signal.aborted) {
        const interval = Math.max(1, Math.floor(this.transport.policy.maxRecheckMs / 2));
        await delay(interval, undefined, { signal: this.abort.signal });
        const check = await this.read({ cursor: this.cursor, limit: 1 });
        if (check.requires_snapshot) this.batch = check;
      }
    } catch {
      this.stop(true);
    }
  }

  private async poll(): Promise<void> {
    const wait = Math.max(0, this.lastPollAt + this.transport.policy.pollIntervalMs - performance.now());
    await delay(Math.ceil(wait), undefined, { signal: this.abort.signal });
    const batch = await this.read({ cursor: this.cursor, limit: this.selectors.limit });
    if (!this.batch?.requires_snapshot) this.batch = batch;
    this.lastPollAt = performance.now();
  }

  private async emit(entry: EventItem): Promise<void> {
    // Refresh the actual item before sending; a failed recheck cannot release a stale batch.
    const check = await this.read({ cursor: this.cursor, limit: 1 });
    if (check.requires_snapshot) { this.batch = check; return; }
    if (this.batch?.requires_snapshot) return;
    const fresh = check.items[0];
    requireCondition(fresh?.cursor === entry.cursor && fresh.event_id === entry.event_id &&
      fresh.notification_id === entry.notification_id && !this.abort.signal.aborted);
    this.controller!.enqueue(eventFrame(fresh));
    this.cursor = fresh.cursor;
    this.batch!.items.shift();
  }

  async pull(): Promise<void> {
    if (this.abort.signal.aborted) return;
    try {
      if (!this.batch) await this.poll();
      requireCondition(this.batch && !this.abort.signal.aborted);
      const entry = this.batch.items[0];
      if (entry && !this.batch.requires_snapshot) await this.emit(entry);
      requireCondition(this.batch && !this.abort.signal.aborted);
      if (this.batch.requires_snapshot) {
        this.controller!.enqueue(encoder.encode("event: requires_snapshot\ndata: {}\n\n"));
        this.controller!.close();
        this.stop(false);
        return;
      }
      if (!entry) this.controller!.enqueue(encoder.encode(": keepalive\n\n"));
      if (!this.batch.items.length) {
        this.cursor = this.batch.cursor;
        this.batch = undefined;
      }
    } catch {
      this.stop(true);
    }
  }

  stop(failed: boolean): void {
    if (this.abort.signal.aborted) return;
    this.abort.abort();
    this.batch = undefined;
    this.transport.request.signal.removeEventListener("abort", this.disconnect);
    if (failed) this.controller?.error(new Error("Stream unavailable"));
  }
}

export async function eventStream(request: Request): Promise<Response> {
  try {
    requireCondition(request.method === "GET" && nativeStreams.delete(request));
    const transport = new EventTransport(request);
    const selectors = streamSelectors(request, transport.policy.batchLimit, request.headers.get("last-event-id"));
    const signal = AbortSignal.any([request.signal, AbortSignal.timeout(transport.policy.maxRecheckMs)]);
    const batch = await transport.batch(selectors, signal);
    transport.verifyPolicy();
    requireCondition(!signal.aborted);
    const stream = new LiveStream(transport, selectors, batch);
    const body = new ReadableStream<Uint8Array>({
      start: (controller) => stream.start(controller),
      pull: () => stream.pull(),
      cancel: () => stream.stop(false),
    }, { highWaterMark: 0 });
    return new Response(body, { headers: {
      "Content-Type": "text/event-stream; charset=utf-8", "Cache-Control": "no-store",
    } });
  } catch (error) {
    return errorResponse(error);
  }
}

async function jsonRequest(request: Request, call: (transport: EventTransport) => PrivateCall): Promise<Response> {
  try {
    requireCondition(!request.headers.has("last-event-id"), 422);
    const transport = new EventTransport(request);
    const signal = AbortSignal.any([request.signal, AbortSignal.timeout(transport.policy.maxRecheckMs)]);
    return await transport.call(call(transport), signal);
  } catch (error) {
    return errorResponse(error);
  }
}

export function eventSnapshot(request: Request): Promise<Response> {
  return jsonRequest(request, (transport) => {
    querySelectors(request, []);
    return { path: "/v1/events/snapshot", purpose: "EVENT_SNAPSHOT_READ",
      query: { policy_digest: transport.policy.digest } };
  });
}

export function notificationList(request: Request): Promise<Response> {
  return jsonRequest(request, (transport) => ({
    path: "/v1/notifications", purpose: "NOTIFICATION_LIST",
    query: streamSelectors(request, transport.policy.batchLimit, null),
  }));
}

export async function notificationRead(request: Request, id: string): Promise<Response> {
  if (!validMutation(request)) return failure(403);
  try {
    querySelectors(request, []);
    requireCondition(UUID.test(id), 422);
    requireCondition(request.headers.get("content-type") === "application/json", 422);
    const key = request.headers.get("idempotency-key");
    requireCondition(key && KEY.test(key), 422);
    const body = await boundedBody(request);
    requireCondition(body, 422);
    let command: unknown;
    try { command = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(body)); } catch { throw failure(422); }
    requireCondition(record(command) && Object.keys(command).length === 0, 422);
    return jsonRequest(request, () => ({
      path: `/v1/notifications/${id}/read`, purpose: "NOTIFICATION_MARK_READ", body, key,
    }));
  } catch (error) {
    return errorResponse(error);
  }
}
