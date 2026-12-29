"use client";

import {
  ApiError, createCommand, type ApiEnvelope, type bindProtectedRequest,
} from "../../lib/api";
import { useGuardedCommand } from "../appointments/guarded-command";
import { useProtectedSession } from "../clinic-shell";
import { readVisitDetail, type VisitDetail } from "./visit-model";

export type VisitCommandOptions<T> = {
  validate: (data: T) => T;
  /** Current-state facts the confirmed receipt must still match. */
  verifyCurrent?: (current: VisitDetail, receipt: T) => boolean;
  /**
   * Readback against a different authorized record when the Visit read
   * cannot observe the settled state (confirmed-claim extension).
   */
  verifyReadback?: (
    receipt: T, signal: AbortSignal,
    request: ReturnType<typeof bindProtectedRequest>,
  ) => Promise<boolean>;
  onConfirmed: (receipt: T) => void;
  onConflict?: () => void;
  onDefinitiveError: (error: unknown) => void;
};

/**
 * Guarded Visit write: capture target/body/key before dispatch, reconcile
 * against a fresh authorized Visit read before exact replay, and verify the
 * settled state by readback. Authority loss is handled by the shell scope
 * and the BFF session-marker precondition on every Visit pair.
 */
export function useVisitCommand<T>(visit: VisitDetail) {
  const { session } = useProtectedSession();
  const guarded = useGuardedCommand<T>();
  const doctor = session.role === "DOCTOR_OWNER";

  function send(
    method: "POST" | "PATCH", path: string, body: object, options: VisitCommandOptions<T>,
  ) {
    const command = { ...createCommand(path, body), method };
    guarded.send(command, {
      validate: options.validate,
      reconcile: async (signal, request) => {
        const { data } = await request<ApiEnvelope<unknown>>(
          `/api/visits/${visit.visit_id}`, { signal });
        const current = readVisitDetail(data, visit.visit_id, doctor);
        if (current.appointment_id !== visit.appointment_id ||
            current.patient_id !== visit.patient_id ||
            current.doctor_staff_id !== visit.doctor_staff_id ||
            current.service_date !== visit.service_date) {
          throw new ApiError(409, "STALE_REVISION");
        }
      },
      verify: async (receipt, signal, request) => {
        if (options.verifyReadback) {
          if (!await options.verifyReadback(receipt, signal, request)) {
            throw new ApiError(503, "UNAVAILABLE");
          }
          return {
            kind: "visit" as const, visitId: visit.visit_id,
            status: visit.status, serviceDate: visit.service_date,
          };
        }
        const { data } = await request<ApiEnvelope<unknown>>(
          `/api/visits/${visit.visit_id}`, { signal });
        const current = readVisitDetail(data, visit.visit_id, doctor);
        if (!options.verifyCurrent?.(current, receipt)) {
          throw new ApiError(503, "UNAVAILABLE");
        }
        return {
          kind: "visit" as const, visitId: current.visit_id,
          status: current.status, serviceDate: current.service_date,
        };
      },
      onConfirmed: options.onConfirmed,
      onConflict: options.onConflict,
      onDefinitiveError: options.onDefinitiveError,
    });
  }

  return { pending: guarded.pending, unknown: guarded.unknown, send, reconcile: guarded.reconcile };
}
