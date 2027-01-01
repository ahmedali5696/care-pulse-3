import type { ApiEnvelope, Command, bindProtectedRequest } from "../../lib/api";
import { MalformedReceiptError } from "../visits/visit-model.ts";
import type { AppointmentDetail, BookingReceipt } from "./booking-model";

type ProtectedRequest = ReturnType<typeof bindProtectedRequest>;
export type GuardedEvidence =
  | { kind: "booking"; receipt: BookingReceipt }
  | { kind: "appointment"; detail: AppointmentDetail }
  | { kind: "visit"; visitId: string; status: string; serviceDate: string }
  | { kind: "extension-historical"; visitId: string; status: string; serviceDate: string }
  | {
      kind: "queue"; date: string; lane: "MAIN" | "EMERGENCY";
      queueDayRevision: number; visitId?: string;
      committed?: { paused: boolean; control_revision: number };
      current?: { paused: boolean; control_revision: number };
    };
export type GuardedReadback<T> = {
  validate: (data: T) => T;
  verify: (receipt: T, signal: AbortSignal, request: ProtectedRequest) => Promise<GuardedEvidence>;
  reconcile: (signal: AbortSignal, request: ProtectedRequest) => Promise<void>;
  /** Synchronous fence evaluated after reconciliation and immediately before replay. */
  beforeReplay?: () => void;
};
export type DetachedGuardedRecovery = (request: ProtectedRequest, signal: AbortSignal) => Promise<GuardedEvidence>;

export function createGuardedRecovery<T>(command: Command & { method: "POST" | "PATCH" }, { validate, verify, reconcile, beforeReplay }: GuardedReadback<T>) {
  let receipt: T | undefined;
  return {
    remember(confirmed: T) { receipt = confirmed; },
    async recover(request: ProtectedRequest, signal: AbortSignal): Promise<GuardedEvidence> {
      signal.throwIfAborted();
      if (receipt === undefined) {
        await reconcile(signal, request);
        signal.throwIfAborted();
        beforeReplay?.();
        signal.throwIfAborted();
        const { data } = await request<ApiEnvelope<T>>(command.path, {
          method: command.method, body: command.body, idempotencyKey: command.key, signal,
        });
        signal.throwIfAborted();
        // Any receipt-validation failure is a malformed receipt: the outcome
        // stays unresolved and no receipt is remembered for read-only proof.
        try { receipt = validate(data); } catch { throw new MalformedReceiptError(); }
      }
      const evidence = await verify(receipt, signal, request);
      signal.throwIfAborted();
      return evidence;
    },
  };
}
