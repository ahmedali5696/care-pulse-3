/**
 * Session-bound verified entry context for the Visit workspace.
 *
 * Held only in protected in-memory state: never in the URL, durable browser
 * storage, history state or logs. The destination still reauthorizes with a
 * fresh session-bound Visit read and verifies every supplied expectation
 * before composing identity or enabling actions; a marker mismatch (session
 * replacement, logout, authority loss) discards the context whole.
 */
export type VisitHandoff = {
  sessionMarker: string;
  visitId: string;
  appointmentId?: string;
  patientId?: string;
  doctorStaffId?: string;
  serviceDate?: string;
  patientName?: string;
  bookingNumber?: number;
  lane?: string;
  /** Confirmed Follow-up Appointment selected in Patient History (T013). */
  confirmedAppointmentId?: string;
  /** Exact Claim ID captured from the authorized Appointment detail. */
  confirmedClaimId?: string;
  /** Frozen approved deadline captured with the selected claim. */
  confirmedApprovedDeadline?: string;
  /** Confirmed server Cairo date, when an authorized read supplied one. */
  authoritativeCairoDate?: string;
};

let pending: VisitHandoff | null = null;

export function rememberVisitHandoff(handoff: VisitHandoff): void {
  pending = { ...handoff };
}

export function takeVisitHandoff(visitId: string, sessionMarker: string): VisitHandoff | null {
  // Consumed on first take: the destination page retains its verified copy
  // across its own refreshes, so a later direct entry must reselect through
  // admission or Patient History instead of reusing stale identity/selection.
  const candidate = pending;
  pending = null;
  if (!candidate || candidate.sessionMarker !== sessionMarker) return null;
  return candidate.visitId === visitId ? candidate : null;
}

export function clearVisitHandoff(): void {
  pending = null;
}
