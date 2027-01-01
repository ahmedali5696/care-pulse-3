import assert from "node:assert/strict";
import { test } from "node:test";
import { createGuardedRecovery, type GuardedReadback } from "./guarded-recovery.ts";
import type { AppointmentDetail } from "./booking-model";
import type { bindProtectedRequest } from "../../lib/api";
import { MalformedReceiptError } from "../visits/visit-model.ts";
import { reconcileControl } from "../queue/control-reconciliation.ts";

test("detached recovery preserves exact command, rejects mismatched readback and retains the validated receipt", async () => {
  const appointment: AppointmentDetail = {
    id: "00000000-0000-4000-8000-000000000001", patient_id: "00000000-0000-4000-8000-000000000002",
    doctor_staff_id: "00000000-0000-4000-8000-000000000003", service_date: "2026-12-16",
    status: "Booked", service_type: "NEW_EXAMINATION", classification: "ROUTINE", lane: "MAIN",
    booking_mode: "OPEN", starts_at: null, ends_at: null, number: 3, revision: 2,
    base_egp: "100.00", net_egp: "100.00", creation_standard_base_egp: "100.00",
    discount_type: "NONE", discount_value: "0.00", discount_reason: null, is_free: false, pricing_version: 1,
  };
  const detailPath = "/api/appointments/" + appointment.id;
  const command = { path: detailPath + "/reschedule", key: "synthetic-original-key", method: "POST" as const,
    body: { service_date: appointment.service_date, expected_appointment_revision: 1, reason: "Synthetic move" } };
  const receipt = { appointment_id: appointment.id, appointment_revision: 2, status: "Booked", number: 3, service_date: appointment.service_date };
  type Receipt = typeof receipt;
  type Request = ReturnType<typeof bindProtectedRequest>;
  let current = { ...appointment, status: "Cancelled", revision: 3 };
  let preflightFails = true;
  let reads = 0;
  let posts = 0;
  const readback: GuardedReadback<Receipt> = {
    validate: candidate => { assert.deepEqual(candidate, receipt); return candidate; },
    reconcile: async (signal, request) => { await request(detailPath, { signal }); },
    verify: async (confirmed, signal, request) => {
      const { data } = await request<{ data: AppointmentDetail }>(detailPath, { signal });
      assert.equal(data.id, confirmed.appointment_id);
      assert.equal(data.status, confirmed.status);
      assert.equal(data.revision, confirmed.appointment_revision);
      assert.equal(data.number, confirmed.number);
      assert.equal(data.service_date, confirmed.service_date);
      return { kind: "appointment", detail: data };
    },
  };
  const detached = createGuardedRecovery(command, readback);
  const abandoned = new AbortController();
  abandoned.abort();
  const attempt = new AbortController();
  const request: Request = async <T>(path: string, options?: Parameters<Request>[1]) => {
    assert.equal(options?.signal, attempt.signal);
    if (options?.method === "POST") {
      posts++;
      assert.equal(path, command.path);
      assert.deepEqual(options.body, command.body);
      assert.equal(options.idempotencyKey, command.key);
      return { data: receipt } as T;
    }
    assert.equal(path, detailPath);
    reads++;
    if (preflightFails) throw new Error("preflight unavailable");
    return { data: current } as T;
  };
  await assert.rejects(detached.recover(request, abandoned.signal), { name: "AbortError" });
  await assert.rejects(detached.recover(request, attempt.signal), /preflight unavailable/);
  assert.equal(posts, 0);
  preflightFails = false;
  await assert.rejects(detached.recover(request, attempt.signal), assert.AssertionError);
  assert.equal(posts, 1);
  current = appointment;
  assert.deepEqual(await detached.recover(request, attempt.signal), { kind: "appointment", detail: appointment });
  assert.equal(posts, 1);
  assert.equal(reads, 4);
  const alreadyConfirmed = createGuardedRecovery(command, readback);
  alreadyConfirmed.remember(receipt);
  assert.deepEqual(await alreadyConfirmed.recover(request, attempt.signal), { kind: "appointment", detail: appointment });
  assert.equal(posts, 1);
  assert.equal(reads, 5);
});

test("detached recovery fences replay after reconciliation and before the exact write", async () => {
  const command = {
    path: "/api/visits/00000000-0000-4000-8000-000000000001/complete",
    key: "synthetic-original-key", method: "POST" as const, body: { examination_occurred: true },
  };
  type Receipt = { ok: boolean; event_id: string };
  type Request = ReturnType<typeof bindProtectedRequest>;
  const calls: string[] = [];
  const request: Request = async <T>(path: string, options?: Parameters<Request>[1]) => {
    calls.push(`${options?.method ?? "GET"} ${path}`);
    return { data: { ok: true, event_id: "event" } } as T;
  };
  const readback: GuardedReadback<Receipt> = {
    validate: candidate => candidate,
    reconcile: async (signal, request) => {
      await request("/api/visits/00000000-0000-4000-8000-000000000001", { signal });
    },
    beforeReplay: () => {
      calls.push("fence");
      throw new Error("stale generation");
    },
    verify: async () => {
      throw new Error("verification must not run after a blocked replay");
    },
  };
  const detached = createGuardedRecovery(command, readback);
  await assert.rejects(
    detached.recover(request, new AbortController().signal),
    /stale generation/,
  );
  assert.deepEqual(calls, [
    "GET /api/visits/00000000-0000-4000-8000-000000000001",
    "fence",
  ]);
});

test("detached recovery treats a rejected receipt as malformed and remembers nothing", async () => {
  const command = {
    path: "/api/visits/00000000-0000-4000-8000-000000000001/extend-followup",
    key: "synthetic-original-key", method: "POST" as const, body: { reason: "Synthetic" },
  };
  type Receipt = { ok: boolean };
  type Request = ReturnType<typeof bindProtectedRequest>;
  let posts = 0;
  let acceptsReceipt = false;
  const request: Request = async <T>(path: string, options?: Parameters<Request>[1]) => {
    if (options?.method === "POST") { posts++; return { data: { ok: true } } as T; }
    return { data: { ok: true } } as T;
  };
  const readback: GuardedReadback<Receipt> = {
    validate: candidate => {
      if (!acceptsReceipt) throw new Error("receipt shape rejected");
      return candidate;
    },
    reconcile: async (signal, request) => { await request(command.path, { signal }); },
    verify: async confirmed => {
      assert.deepEqual(confirmed, { ok: true });
      return { kind: "visit", visitId: "visit", status: "Completed", serviceDate: "2026-12-29" };
    },
  };
  const detached = createGuardedRecovery(command, readback);
  const signal = new AbortController().signal;
  await assert.rejects(detached.recover(request, signal), MalformedReceiptError);
  assert.equal(posts, 1);
  // Nothing was remembered: a later attempt reconciles and replays the exact
  // original command instead of verifying a receipt that never validated.
  acceptsReceipt = true;
  assert.deepEqual(await detached.recover(request, signal),
    { kind: "visit", visitId: "visit", status: "Completed", serviceDate: "2026-12-29" });
  assert.equal(posts, 2);
});

test("control recovery keeps the committed transition and reports a newer authorized state", () => {
  const paused = { paused: true, control_revision: 5 };
  const resumed = { paused: false, control_revision: 6 };
  assert.deepEqual(reconcileControl({ paused: true, control_revision: 4 }, paused, paused),
    { committed: paused, current: paused });
  // A real intervening authorized resume after the Pause receipt.
  assert.deepEqual(reconcileControl({ paused: true, control_revision: 4 }, paused, resumed),
    { committed: paused, current: resumed });
  // The opposite transition after a newer intervening Pause.
  const newerPause = { paused: true, control_revision: 7 };
  assert.deepEqual(reconcileControl({ paused: false, control_revision: 5 }, resumed, newerPause),
    { committed: resumed, current: newerPause });
  // A receipt that does not prove the requested transition keeps the obligation open.
  assert.equal(reconcileControl({ paused: false, control_revision: 4 }, paused, paused), null);
  // Older or inconsistent readback is never accepted as reconciled.
  assert.equal(reconcileControl({ paused: true, control_revision: 5 }, paused, { paused: true, control_revision: 4 }), null);
  assert.equal(reconcileControl({ paused: true, control_revision: 4 }, paused, { paused: false, control_revision: 5 }), null);
});
