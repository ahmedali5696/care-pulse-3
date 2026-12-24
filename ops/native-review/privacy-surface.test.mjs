// Dummy-secret witnesses: refused capture material must be absent from the
// sanitized reply and from its exact JSON serialization, which is what the
// session writes into the private staging archive. Both roles are covered:
// a session must refuse its peer role's credential before serialization, not
// only its own.
import assert from "node:assert/strict";
import test from "node:test";
import {
  collectSessionSecrets,
  sanitizeAriaSnapshot,
  sanitizeMetricsUrl,
  sanitizePrivacySurface,
  visibleSecretKind,
} from "./lib/privacy-surface.mjs";

const own = { email: "dummy-owner@example.invalid", password: "Dummy-Secret-Value-123" };
const peer = { email: "dummy-receptionist@example.invalid", password: "Dummy-Peer-Value-789" };
const secrets = { credentials: [own, peer], marker: "20260101T000000Z-abcdef12-OWNER" };
const dummyToken = "dummy-proof-token-456";
const dummyValues = [own.email, own.password, peer.email, peer.password, secrets.marker];

test("refused proof link and visible credential never reach serialization", () => {
  const sanitized = sanitizePrivacySurface({
    url: `http://127.0.0.1:3000/auth/reset-password?token=${dummyToken}`,
    path: "/auth/reset-password",
    text: `Reset for ${own.email} with ${own.password} ${secrets.marker}`,
    passwordPresent: true,
    emailPresent: true,
  }, secrets);
  const serialized = JSON.stringify(sanitized);
  for (const refused of [...dummyValues, dummyToken, "reset-password?token", "Reset for"]) {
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
  assert.equal(visibleSecretKind(`x${own.password}y`, secrets), null);
  assert.equal(visibleSecretKind(` ${own.password} `, secrets), "password");
  assert.equal(visibleSecretKind(`x${peer.password}y`, secrets), null);
  assert.equal(visibleSecretKind(` ${peer.password} `, secrets), "password");
});

test("either role's credential is refused in an ARIA snapshot before serialization", () => {
  for (const [text, kind] of [
    [`- text: ${own.email}`, "email"],
    [`- text: ${own.password}`, "password"],
    [`- text: ${peer.email}`, "email"],
    [`- text: ${peer.password}`, "password"],
    ["- text: Authorization: Bearer dummy", "authorization header"],
  ]) {
    const refused = sanitizeAriaSnapshot(text, secrets);
    assert.deepEqual(refused, { snapshot: null, snapshotRefused: kind });
    const serialized = JSON.stringify(refused);
    for (const value of [...dummyValues, text]) {
      assert.equal(serialized.includes(value), false, `serialized reply leaked ${value}`);
    }
  }
  const clean = "- heading \"Reception\" [level=1]";
  assert.deepEqual(sanitizeAriaSnapshot(clean, secrets), { snapshot: clean });
});

test("privacy surface flags peer-visible credential material", () => {
  const base = {
    url: "http://127.0.0.1:3000/reception",
    path: "/reception",
    passwordPresent: false,
    emailPresent: false,
  };
  assert.equal(
    sanitizePrivacySurface({ ...base, text: `signed in as ${peer.email}` }, secrets).visibleSecretKind,
    "email",
  );
  assert.equal(
    sanitizePrivacySurface({ ...base, text: `value ${peer.password} shown` }, secrets).visibleSecretKind,
    "password",
  );
});

test("session secrets require both roles and fail closed when any value is missing", () => {
  const env = {
    CP_NR_EMAIL: own.email,
    CP_NR_PASSWORD: own.password,
    CP_NR_PEER_EMAIL: peer.email,
    CP_NR_PEER_PASSWORD: peer.password,
  };
  assert.deepEqual(collectSessionSecrets(env, secrets.marker), secrets);
  for (const name of Object.keys(env)) {
    const incomplete = { ...env };
    delete incomplete[name];
    assert.throws(() => collectSessionSecrets(incomplete, secrets.marker), new RegExp(name));
    assert.throws(
      () => collectSessionSecrets({ ...env, [name]: "" }, secrets.marker),
      new RegExp(name),
    );
  }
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
