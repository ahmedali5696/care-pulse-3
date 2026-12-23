export type VisitIdentity = {
  visit_id: string;
  appointment_id: string;
  patient_id: string;
};

// A Visit summary is only trustworthy for the exact receipt that produced it:
// a Visit read that resolves to another Appointment or Patient is not a
// displayable summary of this admission.
export function matchesVisitIdentity(value: unknown, expected: VisitIdentity): boolean {
  if (value === null || typeof value !== "object" || Array.isArray(value)) return false;
  const summary = value as Record<string, unknown>;
  return summary.visit_id === expected.visit_id &&
    summary.appointment_id === expected.appointment_id &&
    summary.patient_id === expected.patient_id;
}
