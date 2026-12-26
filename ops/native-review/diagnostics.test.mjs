// Privacy regression for exit diagnostics: error text is free-form and can
// carry URLs, headers or credentials (the 2026-12-26 review finding), so
// only allowlisted structured fields may ever be serialized.
import assert from "node:assert/strict";
import test from "node:test";
import { diagnosticEntry, safeErrorCode, safeErrorName } from "./lib/diagnostics.mjs";

const context = { at: "2026-12-26T19:00:00.000Z", role: "OWNER", pid: 4242 };
const secret = "Dummy-Secret-Value-123";

test("fatal diagnostics drop free-form messages and unknown fields", () => {
  const entry = diagnosticEntry({
    event: "unhandled-rejection",
    errorName: safeErrorName(new Error(`boom ${secret}`)),
    errorCode: safeErrorCode(Object.assign(new Error("x"), { code: "ECONNRESET" })),
    message: `failed for ${secret} at http://127.0.0.1:3000/x?token=${secret}`,
    headers: { authorization: `Bearer ${secret}` },
    body: secret,
  }, context);
  const serialized = JSON.stringify(entry);
  for (const refused of [secret, "message", "token=", "Bearer", "127.0.0.1"]) {
    assert.equal(serialized.includes(refused), false, `diagnostics leaked ${refused}`);
  }
  assert.deepEqual(entry, {
    at: context.at, role: "OWNER", pid: 4242,
    event: "unhandled-rejection", errorName: "Error", errorCode: "ECONNRESET",
  });
});

test("hostile error names and codes fall back to safe values", () => {
  assert.equal(safeErrorName({ name: `bad ${secret} name` }), "Error");
  assert.equal(safeErrorName({ name: "TypeError" }), "TypeError");
  assert.equal(safeErrorName({ name: "CustomError" }), "Error");
  assert.equal(safeErrorCode({ code: `leak ${secret}` }), null);
  assert.equal(safeErrorCode(new Error("x")), null);
});

test("allowlisted failNext stages and statuses survive unchanged", () => {
  assert.deepEqual(
    diagnosticEntry({ event: "failNext", stage: "forwarded", status: 200.9, method: "POST" }, context),
    { at: context.at, role: "OWNER", pid: 4242, event: "failNext", stage: "forwarded", status: 200, method: "POST" },
  );
  const hostile = diagnosticEntry({ event: "failNext", stage: `armed ${secret}`, status: "200" }, context);
  assert.equal("stage" in hostile, false);
  assert.equal("status" in hostile, false);
  const unenumerated = diagnosticEntry({ event: "invented-event", stage: "custom-stage", errorName: "CustomError" }, context);
  assert.equal("event" in unenumerated, false);
  assert.equal("stage" in unenumerated, false);
  assert.equal(unenumerated.errorName, undefined);
});
