import { createHash } from "node:crypto";
import { mkdtemp, open, rm, type FileHandle } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { attachmentPolicy, loadWebConfig } from "../config.ts";
import { isCompatEnabled } from "../compat/admission.ts";
import { failure, validMutation } from "./http.ts";
import { boundedBody } from "./proxy.ts";
import { currentActor } from "./session.ts";
import { signRequest } from "./signing.ts";

const CHUNK = 1_048_576;
const UUID = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/;
const DIGEST = /^[0-9a-f]{64}$/;
const KEY = /^[A-Za-z0-9._:-]{1,128}$/;
const BEARER = /^[A-Za-z0-9_-]{43}$/;
const MAX_COUNTER = 2_147_483_647;
type Query = Record<string, string | number>;
type Projection = Record<string, unknown>;
type PrivateCall = {
  method: "GET" | "POST";
  path: string;
  purpose: string;
  query?: Query;
  body?: Uint8Array;
  key?: string;
  binary?: boolean;
};

function requireCondition(condition: unknown, status: 409 | 422 | 503 = 409): asserts condition {
  if (!condition) throw failure(status);
}

function counter(value: unknown, minimum = 0): value is number {
  return typeof value === "number" && Number.isInteger(value) && value >= minimum && value <= MAX_COUNTER;
}

function decimal(value: string | null, minimum = 0): number {
  requireCondition(value !== null && /^(0|[1-9][0-9]{0,9})$/.test(value), 422);
  const parsed = Number(value);
  requireCondition(counter(parsed, minimum), 422);
  return parsed;
}

function validId(value: unknown): value is string {
  return typeof value === "string" && UUID.test(value);
}

function validDigest(value: unknown): value is string {
  return typeof value === "string" && DIGEST.test(value);
}

function jsonBody(payload: object): Uint8Array {
  return Buffer.from(JSON.stringify(payload), "utf8");
}

function safeError(response: Response): Response {
  if (![401, 403, 404, 409, 422, 429, 503].includes(response.status) ||
      !response.headers.get("content-type")?.startsWith("application/json")) return failure(503);
  return new Response(response.body, { status: response.status, headers: {
    "Content-Type": "application/json", "Cache-Control": "no-store",
  } });
}

function unknownOutcome(error: unknown): boolean {
  return !(error instanceof Response) || error.status === 503;
}

function success(data: Projection, status = 200): Response {
  requireCondition(counter(data.revision), 503);
  return Response.json({ data, revision: data.revision }, { status, headers: { "Cache-Control": "no-store" } });
}

class FileTransport {
  readonly policy = attachmentPolicy(loadWebConfig().policy);

  constructor(readonly request: Request) {
    if (isCompatEnabled()) throw failure(503);
  }

  async call(phase: PrivateCall): Promise<Response> {
    const config = loadWebConfig();
    const policy = attachmentPolicy(config.policy);
    requireCondition(policy.digest === this.policy.digest, 503);
    const actor = await currentActor(this.request);
    if (!actor) throw failure(401);
    const query = new URLSearchParams(Object.entries({ ...phase.query, policy_digest: policy.digest }).map(
      ([name, value]) => [name, String(value)],
    )).toString();
    const body = phase.body ?? new Uint8Array();
    const signed = signRequest({
      method: phase.method, rawPath: phase.path, rawQuery: query, body,
      organizationId: actor.organizationId, staffId: actor.staffId, role: actor.role,
      sessionId: actor.sessionId, securityRevision: actor.securityRevision, purpose: phase.purpose,
      idempotencyKey: phase.key, keyId: config.signingKeyId, serviceKey: config.serviceKey,
      dbIdentityKeyId: config.dbIdentityKeyId, dbIdentityKey: config.dbIdentityKey,
    });
    if (phase.method === "POST") signed.headers.set("Content-Type", phase.binary ? "application/octet-stream" : "application/json");
    const response = await fetch(`${config.apiUrl}${signed.path}?${signed.query}`, {
      method: phase.method, headers: signed.headers, body: phase.method === "POST" ? Buffer.from(body) : undefined,
      cache: "no-store", redirect: "manual",
      signal: AbortSignal.any([this.request.signal, AbortSignal.timeout(policy.timeoutMs)]),
    });
    if (!response.ok) throw safeError(response);
    return response;
  }

  async json(phase: PrivateCall): Promise<Projection> {
    const response = await this.call(phase);
    requireCondition(response.headers.get("content-type")?.startsWith("application/json"), 503);
    const result = await response.json() as { data?: Projection; revision?: number };
    requireCondition(result.data && typeof result.data === "object" && !Array.isArray(result.data) &&
      counter(result.revision) && result.data.revision === result.revision, 503);
    return result.data;
  }
}

type Spool = { file: FileHandle; length: number; digest: string; directory: string };

async function writeAll(file: FileHandle, bytes: Uint8Array, start: number): Promise<void> {
  let written = 0;
  while (written < bytes.byteLength) {
    const progress = await file.write(bytes, written, bytes.byteLength - written, start + written);
    requireCondition(progress.bytesWritten > 0, 503);
    written += progress.bytesWritten;
  }
}

async function spoolUpload(transport: FileTransport): Promise<Spool> {
  const request = transport.request;
  const maximum = transport.policy.file.max_file_bytes;
  const declared = request.headers.get("content-length");
  const claimed = declared === null ? null : decimal(declared, 1);
  requireCondition(claimed === null || claimed <= maximum, 422);
  requireCondition(transport.policy.file.allowed_mime_types.includes(request.headers.get("content-type") ?? ""), 422);
  requireCondition(request.body, 422);
  const directory = await mkdtemp(join(tmpdir(), "carepulse-upload-"));
  let file: FileHandle | undefined;
  let reader: ReadableStreamDefaultReader<Uint8Array> | undefined;
  let complete = false;
  const deadline = AbortSignal.any([request.signal, AbortSignal.timeout(transport.policy.timeoutMs)]);
  const cancelRead = () => { void reader?.cancel().catch(() => undefined); };
  deadline.addEventListener("abort", cancelRead, { once: true });
  try {
    file = await open(join(directory, "upload"), "wx+", 0o600);
    reader = request.body.getReader();
    const hash = createHash("sha256");
    let length = 0;
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      requireCondition(!deadline.aborted && length + value.byteLength <= maximum, 422);
      await writeAll(file, value, length);
      hash.update(value);
      length += value.byteLength;
    }
    requireCondition(!deadline.aborted && length > 0 && (claimed === null || claimed === length), 422);
    complete = true;
    return { file, directory, length, digest: hash.digest("hex") };
  } finally {
    deadline.removeEventListener("abort", cancelRead);
    if (reader) {
      if (!complete) await reader.cancel().catch(() => undefined);
      reader.releaseLock();
    }
    if (!complete) {
      await file?.close();
      await rm(directory, { recursive: true, force: true });
    }
  }
}

type Chunk = { generation: number; offset: number; chunk_length: number; chunk_digest: string; total_length: number; whole_digest: string };
type Progress = { generation: number; revision: number; committed_offset: number; state: string };

async function readChunk(spool: Spool, generation: number, offset: number) {
  const bytes = Buffer.alloc(Math.min(CHUNK, spool.length - offset));
  let read = 0;
  while (read < bytes.length) {
    const progress = await spool.file.read(bytes, read, bytes.length - read, offset + read);
    requireCondition(progress.bytesRead > 0, 503);
    read += progress.bytesRead;
  }
  const identity: Chunk = { generation, offset, chunk_length: bytes.length,
    chunk_digest: createHash("sha256").update(bytes).digest("hex"), total_length: spool.length, whole_digest: spool.digest };
  return { bytes, identity };
}

function progress(data: Projection): Progress {
  requireCondition(counter(data.generation, 1) && counter(data.revision) && counter(data.committed_offset) &&
    typeof data.state === "string", 503);
  return { generation: data.generation, revision: data.revision, committed_offset: data.committed_offset, state: data.state };
}

function sameProgress(actual: Progress, expected: Progress): void {
  requireCondition(actual.generation === expected.generation && actual.revision === expected.revision &&
    actual.committed_offset === expected.committed_offset && actual.state === expected.state);
}

function chunkKey(chunk: Chunk): string { return `upload:${chunk.generation}:${chunk.offset}`; }

async function chunkStatus(transport: FileTransport, target: string, query: Query, key?: string) {
  return transport.json({ method: "GET", path: `${target}/upload/status`, purpose: "ATTACHMENT_UPLOAD_STATUS", query, key });
}

function verifiedAck(value: unknown, chunk: Chunk, attemptId?: string): Projection {
  requireCondition(value && typeof value === "object" && !Array.isArray(value), 503);
  const ack = value as Projection;
  requireCondition(validId(ack.attempt_id) && (attemptId === undefined || ack.attempt_id === attemptId) &&
    ack.generation === chunk.generation && ack.offset === chunk.offset && ack.chunk_length === chunk.chunk_length &&
    ack.chunk_digest === chunk.chunk_digest && ack.committed_offset === chunk.offset + chunk.chunk_length &&
    counter(ack.revision, 1) && ack.state === (ack.committed_offset === chunk.total_length ? "STAGED" : "UPLOADING"));
  return ack;
}

async function verifyPrefix(transport: FileTransport, target: string, spool: Spool, current: Progress): Promise<void> {
  let offset = 0;
  while (offset < current.committed_offset) {
    const { identity } = await readChunk(spool, current.generation, offset);
    const status = await chunkStatus(transport, target, identity, chunkKey(identity));
    sameProgress(progress(status), current);
    requireCondition(status.phase === "COMMITTED" && validId(status.attempt_id));
    const ack = verifiedAck(status.ack, identity, status.attempt_id);
    offset = ack.committed_offset as number;
    requireCondition(offset <= current.committed_offset && (ack.revision as number) <= current.revision);
  }
  requireCondition(offset === current.committed_offset);
}

function stagedAttempt(data: Projection, chunk: Chunk, revision: number): string {
  requireCondition(data.phase === "STAGED" && validId(data.attempt_id) && data.revision === revision &&
    Object.entries(chunk).every(([name, value]) => data[name] === value));
  return data.attempt_id;
}

async function stageNext(transport: FileTransport, target: string, chunk: Chunk, bytes: Uint8Array, current: Progress) {
  const key = chunkKey(chunk);
  const status = await chunkStatus(transport, target, chunk, key);
  sameProgress(progress(status), current);
  if (status.phase === "STAGED") {
    requireCondition(validId(status.attempt_id));
    return { attemptId: status.attempt_id, revision: current.revision };
  }
  requireCondition(status.phase === "ABSENT");
  const revision = current.revision + (current.state === "INITIATED" ? 1 : 0);
  const query = { generation: chunk.generation, offset: chunk.offset, total_length: chunk.total_length,
    whole_digest: chunk.whole_digest, expected_revision: current.revision };
  try {
    const staged = await transport.json({ method: "POST", path: `${target}/upload`, purpose: "ATTACHMENT_UPLOAD",
      query, body: bytes, binary: true, key });
    return { attemptId: stagedAttempt(staged, chunk, revision), revision };
  } catch (error) {
    if (!unknownOutcome(error)) throw error;
    const reconciled = await chunkStatus(transport, target, chunk, key);
    const expected = { ...current, state: "UPLOADING", revision };
    sameProgress(progress(reconciled), expected);
    requireCondition(reconciled.phase === "STAGED" && validId(reconciled.attempt_id), 503);
    return { attemptId: reconciled.attempt_id, revision };
  }
}

async function publishNext(transport: FileTransport, target: string, chunk: Chunk, stage: { attemptId: string; revision: number }): Promise<Progress> {
  const key = chunkKey(chunk);
  const command = { ...chunk, attempt_id: stage.attemptId, expected_revision: stage.revision };
  let ack: Projection;
  try {
    const result = await transport.json({ method: "POST", path: `${target}/upload/publish`, purpose: "ATTACHMENT_UPLOAD_PUBLISH",
      body: jsonBody(command), key });
    ack = verifiedAck(result, chunk, stage.attemptId);
  } catch (error) {
    if (!unknownOutcome(error)) throw error;
    const reconciled = await chunkStatus(transport, target, chunk, key);
    requireCondition(reconciled.phase === "COMMITTED", 503);
    ack = verifiedAck(reconciled.ack, chunk, stage.attemptId);
    sameProgress(progress(reconciled), progress(ack));
  }
  requireCondition(ack.revision === stage.revision + 1);
  return progress(ack);
}

async function upload(transport: FileTransport, id: string): Promise<Response> {
  const target = `/v1/attachments/${id}`;
  const query = new URL(transport.request.url).searchParams;
  requireCondition([...query.keys()].sort().join(",") === "expected_revision,generation", 422);
  const generation = decimal(query.get("generation"), 1);
  const revision = decimal(query.get("expected_revision"));
  let current = progress(await chunkStatus(transport, target, { generation }));
  requireCondition(current.generation === generation && current.revision === revision);
  const spool = await spoolUpload(transport);
  try {
    const fresh = progress(await chunkStatus(transport, target, { generation }));
    sameProgress(fresh, current);
    requireCondition(current.committed_offset <= spool.length);
    await verifyPrefix(transport, target, spool, current);
    while (current.committed_offset < spool.length) {
      const { bytes, identity } = await readChunk(spool, generation, current.committed_offset);
      const stage = await stageNext(transport, target, identity, bytes, current);
      current = await publishNext(transport, target, identity, stage);
    }
    requireCondition(current.state === "STAGED" || current.state === "SCANNING" || current.state === "CLEAN");
    return success({ attachment_id: id, generation, revision: current.revision, state: current.state, accepted_length: spool.length });
  } finally {
    await spool.file.close();
    await rm(spool.directory, { recursive: true, force: true });
  }
}

function idempotencyKey(request: Request): string {
  const key = request.headers.get("idempotency-key");
  requireCondition(key && KEY.test(key), 422);
  return key;
}

async function finalize(transport: FileTransport, id: string): Promise<Response> {
  const body = await boundedBody(transport.request);
  requireCondition(body, 422);
  let command: Projection;
  try { command = JSON.parse(Buffer.from(body).toString("utf8")); } catch { throw failure(422); }
  requireCondition(command && Object.keys(command).sort().join(",") === "expected_revision,generation" &&
    counter(command.generation, 1) && counter(command.expected_revision), 422);
  const generation = command.generation, revision = command.expected_revision;
  const key = idempotencyKey(transport.request), target = `/v1/attachments/${id}`;
  const requestDigest = createHash("sha256").update(JSON.stringify({
    body: { expected_revision: revision, generation }, operation: "attachments.finalize", target: { attachment_id: id },
  })).digest("hex");
  const reconcile = () => transport.json({ method: "GET", path: `${target}/finalize/status`, purpose: "ATTACHMENT_FINALIZE_STATUS",
    query: { generation, request_digest: requestDigest }, key });
  let prepared: Projection;
  try {
    prepared = await transport.json({ method: "POST", path: `${target}/finalize/prepare`, purpose: "ATTACHMENT_FINALIZE_PREPARE", body, key });
  } catch (error) {
    if (!unknownOutcome(error)) throw error;
    prepared = await reconcile();
  }
  if (prepared.phase === "COMMITTED") return finalizedResponse(prepared, id, generation);
  requireCondition(prepared.phase === "STAGED" && validId(prepared.attempt_id) && prepared.generation === generation &&
    prepared.revision === revision + 1 && validDigest(prepared.source_digest) && validDigest(prepared.candidate_digest), 503);
  const publish = { attempt_id: prepared.attempt_id, generation, expected_revision: prepared.revision,
    source_digest: prepared.source_digest, candidate_digest: prepared.candidate_digest };
  try {
    return finalizedResponse(await transport.json({ method: "POST", path: `${target}/finalize/publish`,
      purpose: "ATTACHMENT_FINALIZE_PUBLISH", body: jsonBody(publish), key }), id, generation);
  } catch (error) {
    if (!unknownOutcome(error)) throw error;
    const reconciled = await reconcile();
    requireCondition(reconciled.phase === "COMMITTED", 503);
    return finalizedResponse(reconciled, id, generation);
  }
}

function finalizedResponse(data: Projection, id: string, generation: number): Response {
  requireCondition(data.attachment_id === id && data.generation === generation && data.state === "CLEAN" &&
    typeof data.class === "string" && counter(data.revision), 503);
  return success({ attachment_id: id, generation, revision: data.revision, state: data.state, class: data.class });
}

async function download(transport: FileTransport, id: string): Promise<Response> {
  const request = transport.request;
  requireCondition(!request.headers.has("range"), 422);
  const bearer = request.headers.get("x-download-grant");
  requireCondition(bearer && BEARER.test(bearer), 422);
  const target = `/v1/attachments/${id}`;
  const preflight = await transport.json({ method: "POST", path: `${target}/download/preflight`,
    purpose: "ATTACHMENT_DOWNLOAD_PREFLIGHT", body: jsonBody({ bearer }) });
  requireCondition(validId(preflight.attempt_id), 503);
  let response: Response;
  try {
    response = await transport.call({ method: "POST", path: `${target}/download/redeem`, purpose: "ATTACHMENT_DOWNLOAD_REDEEM",
      body: jsonBody({ bearer, attempt_id: preflight.attempt_id }) });
  } catch (error) {
    if (unknownOutcome(error)) {
      await transport.json({ method: "GET", path: `${target}/download/status`, purpose: "ATTACHMENT_DOWNLOAD_STATUS",
        query: { attempt_id: preflight.attempt_id } });
    }
    throw error;
  }
  const mime = response.headers.get("content-type"), length = response.headers.get("content-length"), disposition = response.headers.get("content-disposition");
  requireCondition(mime && transport.policy.file.allowed_mime_types.includes(mime.split(";", 1)[0]) &&
    length && decimal(length, 1) <= transport.policy.file.max_file_bytes && disposition !== null && disposition.startsWith("attachment;"), 503);
  return new Response(response.body, { status: 200, headers: { "Content-Type": mime, "Content-Length": length,
    "Content-Disposition": disposition, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" } });
}

export async function attachmentRequest(request: Request, segments: string[]): Promise<Response> {
  if (request.method !== "GET" && !validMutation(request)) return failure(403);
  if (request.headers.has("range")) return failure(422);
  try {
    const transport = new FileTransport(request);
    if (request.method === "POST" && segments.length === 1 && segments[0] === "initiate") {
      requireCondition(!new URL(request.url).search, 422);
      const body = await boundedBody(request);
      requireCondition(body, 422);
      return success(await transport.json({ method: "POST", path: "/v1/attachments/initiate", purpose: "ATTACHMENT_INITIATE",
        body, key: idempotencyKey(request) }), 201);
    }
    const id = segments[0]?.toLowerCase();
    requireCondition(validId(id) && segments.length <= 2, 422);
    const target = `/v1/attachments/${id}`;
    if (request.method === "POST" && segments[1] === "upload") return await upload(transport, id);
    requireCondition(!new URL(request.url).search, 422);
    if (request.method === "POST" && segments[1] === "finalize") return await finalize(transport, id);
    if (request.method === "GET" && segments[1] === "download") return await download(transport, id);
    if (request.method === "GET" && segments.length === 1) return success(await transport.json({ method: "GET", path: target, purpose: "ATTACHMENT_READ" }));
    if (request.method === "POST" && segments[1] === "download-grants") {
      const body = await boundedBody(request);
      requireCondition(body, 422);
      return success(await transport.json({ method: "POST", path: `${target}/download-grants`, purpose: "ATTACHMENT_GRANT_ISSUE", body }), 201);
    }
    return failure(403);
  } catch (error) {
    return error instanceof Response ? error : failure(503);
  }
}

function parseExportCommand(body: Uint8Array, creation: boolean): Projection {
  let command: Projection;
  try { command = JSON.parse(Buffer.from(body).toString("utf8")); } catch { throw failure(422); }
  requireCondition(command && typeof command === "object" && !Array.isArray(command), 422);
  const fields = creation ? "format,purpose,recipient,verification" : "artifact,recipient,verification";
  requireCondition(Object.keys(command).sort().join(",") === fields, 422);
  const verified = command.verification as Projection;
  const nonblank = (value: unknown): value is string =>
    typeof value === "string" && value.length > 0 && value === value.trim() && !/[\x00-\x1f]/.test(value);
  requireCondition(verified && typeof verified === "object" && !Array.isArray(verified) &&
    Object.keys(verified).sort().join(",") === "method,outcome" &&
    nonblank(verified.method) && verified.outcome === "VERIFIED" && nonblank(command.recipient), 422);
  requireCondition(creation
    ? ["pdf", "csv"].includes(String(command.format)) && typeof command.format === "string" && nonblank(command.purpose)
    : command.artifact === "record" || command.artifact === "manifest", 422);
  return command;
}

function exportResult(data: Projection, patientId: string, expectedId?: string): Response {
  requireCondition(data.phase === "COMMITTED" && data.state === "READY" && validId(data.export_id) &&
    data.patient_id === patientId && (!expectedId || expectedId === data.export_id) &&
    counter(data.generation, 1) && counter(data.revision) && typeof data.as_of === "string" &&
    validId(data.record_artifact_id) && validId(data.manifest_artifact_id) &&
    data.record_artifact_id !== data.manifest_artifact_id, 503);
  return success({
    export_id: data.export_id, patient_id: patientId, generation: data.generation, revision: data.revision,
    as_of: data.as_of, state: "READY", record_artifact_id: data.record_artifact_id,
    manifest_artifact_id: data.manifest_artifact_id,
  }, 201);
}

async function createExport(transport: FileTransport, patientId: string): Promise<Response> {
  const body = await boundedBody(transport.request);
  requireCondition(body, 422);
  const command = parseExportCommand(body, true);
  const verification = command.verification as Projection;
  const key = idempotencyKey(transport.request), target = `/v1/patients/${patientId}/exports`;
  const requestDigest = createHash("sha256").update(JSON.stringify({
    body: { format: command.format, purpose: command.purpose, recipient: command.recipient,
      verification: { method: verification.method, outcome: verification.outcome } },
    operation: "exports.create", target: { patient_id: patientId },
  })).digest("hex");
  const reconcile = (generation?: number) => transport.json({
    method: "GET", path: `${target}/status`, purpose: "EXPORT_STATUS", key,
    query: { request_digest: requestDigest, ...(generation === undefined ? {} : { generation }) },
  });
  const reserve = () => transport.json({ method: "POST", path: `${target}/reserve`, purpose: "EXPORT_RESERVE", body, key });
  let prepared: Projection;
  try { prepared = await reserve(); } catch (error) {
    if (!unknownOutcome(error)) throw error;
    prepared = await reconcile();
    if (prepared.phase === "ABSENT") prepared = await reserve();
  }
  if (prepared.phase === "COMMITTED") return exportResult(prepared, patientId);
  requireCondition(validId(prepared.export_id) && prepared.patient_id === patientId &&
    prepared.request_digest === requestDigest && counter(prepared.generation, 1) && counter(prepared.revision), 503);
  const exportId = prepared.export_id, generation = prepared.generation, exportTarget = `/v1/exports/${exportId}`;
  const samePreparation = (data: Projection) => requireCondition(data.export_id === exportId &&
    data.patient_id === patientId && data.request_digest === requestDigest && data.generation === generation &&
    counter(data.revision), 503);
  if (prepared.phase === "RESERVED") {
    const extract = () => transport.json({
      method: "POST", path: `${exportTarget}/extract`, purpose: "EXPORT_EXTRACT", key,
      body: jsonBody({ patient_id: patientId, generation, expected_revision: prepared.revision, request_digest: requestDigest }),
    });
    try { prepared = await extract(); } catch (error) {
      if (!unknownOutcome(error) && !(error instanceof Response && error.status === 409)) throw error;
      prepared = await reconcile(generation);
      if (prepared.phase === "RESERVED") {
        samePreparation(prepared);
        prepared = await extract();
      }
    }
  }
  if (prepared.phase === "COMMITTED") return exportResult(prepared, patientId, exportId);
  samePreparation(prepared);
  requireCondition(prepared.phase === "STAGED" && validId(prepared.attempt_id) &&
    validId(prepared.record_object_id) && validId(prepared.manifest_object_id) &&
    prepared.record_object_id === prepared.attempt_id && prepared.record_object_id !== prepared.manifest_object_id &&
    validDigest(prepared.snapshot_digest) && validDigest(prepared.record_digest) && validDigest(prepared.manifest_digest), 503);
  const publication = {
    patient_id: patientId, generation, expected_revision: prepared.revision, request_digest: requestDigest,
    attempt_id: prepared.attempt_id, snapshot_digest: prepared.snapshot_digest,
    record_object_id: prepared.record_object_id, manifest_object_id: prepared.manifest_object_id,
    record_digest: prepared.record_digest, manifest_digest: prepared.manifest_digest,
  };
  try {
    return exportResult(await transport.json({ method: "POST", path: `${exportTarget}/publish`,
      purpose: "EXPORT_PUBLISH", body: jsonBody(publication), key }), patientId, exportId);
  } catch (error) {
    if (!unknownOutcome(error) && !(error instanceof Response && error.status === 409)) throw error;
    const reconciled = await reconcile(generation);
    requireCondition(reconciled.phase === "COMMITTED", 503);
    return exportResult(reconciled, patientId, exportId);
  }
}

async function downloadExport(transport: FileTransport, id: string): Promise<Response> {
  const request = transport.request, query = new URL(request.url).searchParams;
  const artifact = query.get("artifact"), bearer = request.headers.get("x-download-grant");
  requireCondition(Array.from(query.keys()).length === 1 && (artifact === "record" || artifact === "manifest") &&
    bearer && BEARER.test(bearer), 422);
  const target = `/v1/exports/${id}/download`;
  const preflight = await transport.json({ method: "POST", path: `${target}/preflight`,
    purpose: "EXPORT_DOWNLOAD_PREFLIGHT", body: jsonBody({ artifact, bearer }) });
  requireCondition(validId(preflight.attempt_id), 503);
  let response: Response;
  try {
    response = await transport.call({ method: "POST", path: `${target}/redeem`, purpose: "EXPORT_DOWNLOAD_REDEEM",
      body: jsonBody({ artifact, bearer, attempt_id: preflight.attempt_id }) });
  } catch (error) {
    if (unknownOutcome(error)) {
      await transport.json({ method: "GET", path: `${target}/status`, purpose: "EXPORT_DOWNLOAD_STATUS",
        query: { artifact, attempt_id: preflight.attempt_id } });
    }
    throw error;
  }
  const mime = response.headers.get("content-type"), length = response.headers.get("content-length"), disposition = response.headers.get("content-disposition");
  const allowed: Record<string, string> = artifact === "record"
    ? {"application/pdf": 'attachment; filename="patient-record.pdf"', "text/csv; charset=utf-8": 'attachment; filename="patient-record.csv"'}
    : {"application/json; charset=utf-8": 'attachment; filename="attachment-manifest.json"'};
  requireCondition(mime && Object.hasOwn(allowed, mime) && disposition === allowed[mime] &&
    length && decimal(length, 1) <= transport.policy.file.max_file_bytes, 503);
  return new Response(response.body, { status: 200, headers: {
    "Content-Type": mime, "Content-Length": length, "Content-Disposition": disposition!,
    "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
  } });
}

export async function patientExportRequest(request: Request, patientId: string): Promise<Response> {
  if (request.method !== "POST" || !validMutation(request)) return failure(403);
  if (request.headers.has("range") || new URL(request.url).search) return failure(422);
  try {
    const id = patientId.toLowerCase();
    requireCondition(validId(id), 422);
    return await createExport(new FileTransport(request), id);
  } catch (error) {
    return error instanceof Response ? error : failure(503);
  }
}

export async function exportArtifactRequest(request: Request, exportId: string, operation: "download" | "download-grants"): Promise<Response> {
  if (request.method !== "GET" && !validMutation(request)) return failure(403);
  if (request.headers.has("range")) return failure(422);
  try {
    const id = exportId.toLowerCase();
    requireCondition(validId(id), 422);
    const transport = new FileTransport(request);
    if (request.method === "GET" && operation === "download") return await downloadExport(transport, id);
    if (request.method !== "POST" || operation !== "download-grants") return failure(403);
    requireCondition(!new URL(request.url).search, 422);
    const body = await boundedBody(request);
    requireCondition(body, 422);
    const command = parseExportCommand(body, false);
    const result = await transport.json({ method: "POST", path: `/v1/exports/${id}/download-grants`, purpose: "EXPORT_GRANT_ISSUE", body });
    requireCondition(typeof result.bearer === "string" && BEARER.test(result.bearer) &&
      result.artifact === command.artifact && validId(result.artifact_id) && typeof result.expires_at === "string" &&
      result.download_route === `/api/exports/${id}/download?artifact=${command.artifact}`, 503);
    return success({ bearer: result.bearer, expires_at: result.expires_at, artifact: result.artifact,
      artifact_id: result.artifact_id, download_route: result.download_route, revision: result.revision }, 201);
  } catch (error) {
    return error instanceof Response ? error : failure(503);
  }
}
