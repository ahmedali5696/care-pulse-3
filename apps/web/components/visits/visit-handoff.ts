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
  /** Confirmed server Cairo date, when an authorized read supplied one. */
  authoritativeCairoDate?: string;
};

let pending: VisitHandoff | null = null;

export function rememberVisitHandoff(handoff: VisitHandoff): void {
  pending = { ...handoff };
}

export function takeVisitHandoff(visitId: string, sessionMarker: string): VisitHandoff | null {
  const candidate = pending;
  if (!candidate) return null;
  if (candidate.sessionMarker !== sessionMarker) {
    pending = null;
    return null;
  }
  return candidate.visitId === visitId ? candidate : null;
}

export function clearVisitHandoff(): void {
  pending = null;
}
