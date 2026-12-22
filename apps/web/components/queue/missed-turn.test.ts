import assert from "node:assert/strict";
import { test } from "node:test";
import { missedTurn } from "./missed-turn.ts";

const lane = (cursor: number) => ({ routine_cursor: cursor }) as never;
const entry = (booking: number, classification = "ROUTINE") =>
  ({ booking_number: booking, classification }) as never;

test("a Routine row behind the current cursor is a current missed turn", () => {
  assert.equal(missedTurn(entry(3), lane(5)), true);
});

test("a Routine row ahead of the cursor is not missed", () => {
  assert.equal(missedTurn(entry(6), lane(5)), false);
});

test("a fresh day without a cursor never marks a row", () => {
  assert.equal(missedTurn(entry(1), lane(0)), false);
});

test("non-Routine lanes never use the Routine cursor", () => {
  assert.equal(missedTurn(entry(3, "URGENT"), lane(5)), false);
  assert.equal(missedTurn(entry(3, "EMERGENCY"), lane(5)), false);
});
