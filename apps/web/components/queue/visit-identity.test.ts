import assert from "node:assert/strict";
import { test } from "node:test";
import { matchesVisitIdentity } from "./visit-identity.ts";

const expected = {
  visit_id: "11111111-1111-1111-1111-111111111111",
  appointment_id: "22222222-2222-2222-2222-222222222222",
  patient_id: "33333333-3333-3333-3333-333333333333",
};

test("a Visit summary matching the committed receipt is accepted", () => {
  assert.equal(matchesVisitIdentity({ ...expected, status: "In Examination" }, expected), true);
});

test("a Visit summary for another Visit, Appointment or Patient is rejected", () => {
  for (const field of ["visit_id", "appointment_id", "patient_id"] as const) {
    assert.equal(
      matchesVisitIdentity({ ...expected, [field]: "44444444-4444-4444-4444-444444444444" }, expected),
      false,
      field,
    );
  }
});

test("a non-object Visit projection is rejected", () => {
  for (const value of [null, "visit", 7, []]) {
    assert.equal(matchesVisitIdentity(value, expected), false);
  }
});
