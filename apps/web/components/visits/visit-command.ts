"use client";

import {
  ApiError, createCommand, type ApiEnvelope, type bindProtectedRequest,
} from "../../lib/api";
import { useGuardedCommand } from "../appointments/guarded-command";
import type { GuardedEvidence } from "../appointments/guarded-recovery";
import { useProtectedSession } from "../clinic-shell";
import { DeniedTargetError, readVisitDetail, type VisitDetail } from "./visit-model";

type ProtectedRequest = ReturnType<typeof bindProtectedRequest>;
export type VisitCommandOptions<T> = {
  validate: (data: T) => T;
  /** Current-state facts the confirmed receipt must still match. */
  verifyCurrent?: (current: VisitDetail, receipt: T) => boolean;
  /**
   * Readback against a different authorized record when the Visit read
   * cannot observe the settled state (confirmed-claim extension).
   */
  verifyReadback?: (receipt: T, signal: AbortSignal, request: ProtectedRequest) => Promise<boolean>;
  /** One settlement decision used by attached and detached recovery. */
  verifyEvidence?: (receipt: T, signal: AbortSignal, request: ProtectedRequest) => Promise<GuardedEvidence>;
  /** Exact selection re-establishment before an unknown-outcome replay. */
  reconcileSelection?: (signal: AbortSignal, request: ProtectedRequest) => Promise<void>;
  onConfirmed: (receipt: T, evidence: GuardedEvidence) => void;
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
        if (options.reconcileSelection) {
          await options.reconcileSelection(signal, request);
          return;
        }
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
        if (options.verifyEvidence) return await options.verifyEvidence(receipt, signal, request);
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
        // Receipt readback repeats the full linkage identity used at entry:
        // a coherent Visit ID on a different Appointment/Patient/Doctor or
        // original date can never publish protected evidence. Linkage
        // incompatibility is definitive (clears protected state through the
        // guarded definitive path); a receipt mismatch with intact linkage
        // stays unresolved for ordinary recovery.
        if (current.appointment_id !== visit.appointment_id ||
            current.patient_id !== visit.patient_id ||
            current.doctor_staff_id !== visit.doctor_staff_id ||
            current.service_date !== visit.service_date) {
          throw new DeniedTargetError();
        }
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
      onDefinitiveError: error => {
        // Definitive identity denial refreshes through the page loader,
        // which clears protected state when the mismatch persists.
        if (error instanceof DeniedTargetError) options.onConflict?.();
        else options.onDefinitiveError(error);
      },
    });
  }

  return { pending: guarded.pending, unknown: guarded.unknown, send, reconcile: guarded.reconcile };
}
