"use client";

import {
  ApiError, createCommand, type ApiEnvelope, type bindProtectedRequest,
} from "../../lib/api";
import { useGuardedCommand } from "../appointments/guarded-command";
import type { GuardedEvidence } from "../appointments/guarded-recovery";
import { useProtectedSession } from "../clinic-shell";
import {
  DeniedTargetError, guardAllowsDispatch, guardAllowsReplay, readVisitDetail, visitTargetKey,
  type VisitDetail, type VisitSnapshotGuard,
} from "./visit-model";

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
/** Definitive identity/authorization denial: never unknown-outcome recovery. */
export function isDefinitiveVisitError(error: unknown): boolean {
  return error instanceof DeniedTargetError ||
    (error instanceof ApiError && [401, 403, 404].includes(error.status));
}

export function useVisitCommand<T>(
  visit: VisitDetail, guard?: VisitSnapshotGuard, onDefinitiveDenial?: () => void,
) {
  const { session } = useProtectedSession();
  const guarded = useGuardedCommand<T>();
  const doctor = session.role === "DOCTOR_OWNER";

  function send(
    method: "POST" | "PATCH", path: string, body: object, options: VisitCommandOptions<T>,
  ) {
    // Synchronous dispatch fence: a refresh that began (generation step)
    // or a definitive clear since render blocks the obsolete command
    // before any recovery entry or network dispatch exists.
    if (guard && !guardAllowsDispatch(guard, guard.generation)) return;
    const targetKey = visitTargetKey(visit);
    // Replay fence: checked synchronously after reconciliation and again
    // immediately before the exact write. It evaluates the CURRENT recovery
    // generation, authority and target, so a coherent refresh of the same
    // target may replay while an obsolete or retargeted one is suppressed.
    const assertReplayAllowed = () => {
      if (guard && !guardAllowsReplay(guard, targetKey)) {
        throw new ApiError(409, "STALE_REVISION");
      }
    };
    const command = { ...createCommand(path, body), method };
    guarded.send(command, {
      validate: options.validate,
      classifyDefinitive: isDefinitiveVisitError,
      beforeReplay: assertReplayAllowed,
      reconcile: async (signal, request) => {
        if (options.reconcileSelection) {
          await options.reconcileSelection(signal, request);
          assertReplayAllowed();
          return;
        }
        const { data } = await request<ApiEnvelope<unknown>>(
          `/api/visits/${visit.visit_id}`, { signal });
        const current = readVisitDetail(data, visit.visit_id, doctor);
        if (current.appointment_id !== visit.appointment_id ||
            current.patient_id !== visit.patient_id ||
            current.doctor_staff_id !== visit.doctor_staff_id ||
            current.service_date !== visit.service_date) {
          throw new DeniedTargetError();
        }
        assertReplayAllowed();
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
        // Definitive linkage/authorization denial (primary dispatch,
        // receipt readback, reconcile or pre-replay) clears protected
        // state synchronously at the page, on every path.
        if (isDefinitiveVisitError(error)) {
          options.onConflict?.();
          if (onDefinitiveDenial) onDefinitiveDenial();
          else options.onDefinitiveError(error);
        } else options.onDefinitiveError(error);
      },
    });
  }

  return { pending: guarded.pending, unknown: guarded.unknown, send, reconcile: guarded.reconcile };
}
