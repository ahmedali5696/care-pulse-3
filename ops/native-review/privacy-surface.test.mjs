// Dummy-secret witnesses: refused capture material must be absent from the
// sanitized reply and from its exact JSON serialization, which is what the
// session writes into the private staging archive.
import assert from "node:assert/strict";
import test from "node:test";
import {
  sanitizeMetricsUrl,
  sanitizePrivacySurface,
  visibleSecretKind,
} from "./lib/privacy-surface.mjs";

const secrets = {
  email: "dummy-owner@example.invalid",
  password: "Dummy-Secret-Value-123",
  marker: "20260101T000000Z-abcdef12-OWNER",
};
const dummyToken = "dummy-proof-token-456";

test("refused proof link and visible credential never reach serialization", () => {
  const sanitized = sanitizePrivacySurface({
    url: `http://127.0.0.1:3000/auth/reset-password?token=${dummyToken}`,
    path: "/auth/reset-password",
    text: `Reset for ${secrets.email} with ${secrets.password} ${secrets.marker}`,
    passwordPresent: true,
    emailPresent: true,
  }, secrets);
  const serialized = JSON.stringify(sanitized);
  for (const refused of [secrets.email, secrets.password, secrets.marker, dummyToken,
    "reset-password?token", "Reset for"]) {
    assert.equal(serialized.includes(refused), false, `serialized reply leaked ${refused}`);
  }
  assert.equal(sanitized.passwordPresent, true);
  assert.equal(sanitized.emailPresent, true);
  assert.equal(sanitized.authPath, true);
  assert.equal(sanitized.inviteOrResetPath, true);
  assert.equal(sanitized.tokenParamPresent, true);
  assert.equal(sanitized.visibleSecretKind, "password");
  assert.equal(sanitized.pathClass, "invite-or-reset");
});

test("clean reception surface passes with no flags", () => {
  const sanitized = sanitizePrivacySurface({
    url: "http://127.0.0.1:3000/reception",
    path: "/reception",
    text: "Reception queue MAIN lane",
    passwordPresent: false,
    emailPresent: false,
  }, secrets);
  assert.deepEqual(sanitized, {
    passwordPresent: false,
    emailPresent: false,
    authPath: false,
    inviteOrResetPath: false,
    tokenParamPresent: false,
    visibleSecretKind: null,
    pathClass: "other",
  });
});

test("visible generic leaks are classified without retaining the text", () => {
  assert.equal(visibleSecretKind("Authorization: Bearer dummy", secrets), "authorization header");
  assert.equal(visibleSecretKind("__Host-session=dummy", secrets), "session cookie");
  assert.equal(
    visibleSecretKind("open http://127.0.0.1:3000/invite/dummy", secrets),
    "invitation or reset link",
  );
  assert.equal(visibleSecretKind("phone 01012345678", secrets), null);
});

test("password matching requires token bounds", () => {
  assert.equal(visibleSecretKind(`x${secrets.password}y`, secrets), null);
  assert.equal(visibleSecretKind(` ${secrets.password} `, secrets), "password");
});

test("metrics URL drops query and withholds proof paths", () => {
  assert.equal(
    sanitizeMetricsUrl(`http://127.0.0.1:3000/reception?token=${dummyToken}`),
    "http://127.0.0.1:3000/reception",
  );
  assert.equal(
    sanitizeMetricsUrl(`http://127.0.0.1:3000/invite/${dummyToken}`),
    "http://127.0.0.1:3000/[withheld]",
  );
});
