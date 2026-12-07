import assert from "node:assert/strict";
import { createHash, createHmac } from "node:crypto";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { canonicalPath, canonicalQuery, signRequest } from "./signing.ts";
import { boundedBody } from "./proxy.ts";
import { matchesSessionMarker, sessionMarker, type CurrentActor } from "./session.ts";
import { parseSession, sameAuthority } from "../lib/api.ts";

const syntheticActor: CurrentActor = {
  userId: "synthetic-user", organizationId: "synthetic-organization", staffId: "synthetic-staff",
  sessionId: "synthetic-session", securityRevision: 3, staffRevision: 7,
  role: "RECEPTIONIST", operationalManager: false,
};
const syntheticAuthSecret = "synthetic-session-continuity-test-key";

test("session continuity marker follows the ordered HMAC contract and changes with authority", () => {
  const expected = createHmac("sha256", syntheticAuthSecret).update(
    '["carepulse:session-continuity:v1","synthetic-organization","synthetic-staff","synthetic-session",3,7,"RECEPTIONIST",false]',
    "utf8",
  ).digest("hex");
  assert.ok(sessionMarker(syntheticActor, syntheticAuthSecret) === expected);
  assert.ok(matchesSessionMarker(expected, { ...syntheticActor }, syntheticAuthSecret));
  const changes: Partial<CurrentActor>[] = [
    { organizationId: "other-organization" }, { staffId: "other-staff" }, { sessionId: "other-session" },
    { securityRevision: 4 }, { staffRevision: 8 }, { role: "DOCTOR_OWNER" }, { operationalManager: true },
  ];
  for (const change of changes) {
    assert.ok(!matchesSessionMarker(expected, { ...syntheticActor, ...change }, syntheticAuthSecret));
  }
  assert.ok(!matchesSessionMarker(expected, syntheticActor, "rotated-synthetic-test-key"));
});

test("session continuity rejects missing, malformed, combined and forged expectations", () => {
  const expected = sessionMarker(syntheticActor, syntheticAuthSecret);
  const duplicate = new Headers({ "X-CarePulse-Expected-Session": expected });
  duplicate.append("X-CarePulse-Expected-Session", expected);
  for (const invalid of [null, "", expected.slice(1), expected + "\n", "G".repeat(64),
    expected.toUpperCase(), duplicate.get("X-CarePulse-Expected-Session"), "0".repeat(64)]) {
    assert.ok(!matchesSessionMarker(invalid, syntheticActor, syntheticAuthSecret));
  }
});

test("protected client rejects predecessor projections and never adopts replacement authority", () => {
  const predecessor = { id: "00000000-0000-4000-8000-000000000001", organization_id: "00000000-0000-4000-8000-000000000002",
    role: "RECEPTIONIST", revision: 7, operational_manager: false };
  for (const marker of [undefined, null, "invalid", "A".repeat(64)]) {
    assert.throws(() => parseSession({ data: { ...predecessor, session_marker: marker } }), { status: 503, code: "UNAVAILABLE" });
  }
  const current = parseSession({ data: { ...predecessor, session_marker: "a".repeat(64) } });
  assert.ok(sameAuthority(current, { ...current }));
  assert.ok(!sameAuthority(current, { ...current, session_marker: "b".repeat(64) }));
  assert.ok(!sameAuthority(current, { ...current, revision: 8 }));
});

test("BFF accepts one MiB and rejects declared or streamed oversize", async () => {
  const limit = 1_048_576;
  assert.equal((await boundedBody(new Request("http://localhost", {
    method: "POST", body: new Uint8Array(limit),
  })))?.byteLength, limit);

  let pulled = 0;
  const declared = new Request("http://localhost", {
    method: "POST", body: "unused", headers: { "content-length": String(limit + 1) },
  });
  assert.equal(await boundedBody(declared), null);
  assert.equal(declared.bodyUsed, false);

  const streamed = new ReadableStream<Uint8Array>({
    pull(controller) {
      pulled++;
      controller.enqueue(new Uint8Array(524_289));
      if (pulled === 2) controller.close();
    },
  });
  const request = new Request("http://localhost", {
    method: "POST", body: streamed, duplex: "half",
  } as RequestInit & { duplex: string });
  assert.equal(await boundedBody(request), null);
  assert.equal(pulled, 2);
});

type GoldenVector = {
  name: string;
  raw_path: string;
  raw_query: string;
  raw_body: string;
  canonical_fields: string[];
  signature: string;
};

const fixture = JSON.parse(readFileSync(
  new URL("../../../tests/fixtures/signing-vectors.json", import.meta.url), "utf8",
)) as { test_only_key: string; vectors: GoldenVector[] };

for (const vector of fixture.vectors) {
  test(`Python signing vector: ${vector.name}`, () => {
    const fields = vector.canonical_fields;
    const body = Buffer.from(vector.raw_body, "utf8");
    const originalBody = Buffer.from(body);
    const signed = signRequest({
      method: fields[3], rawPath: vector.raw_path, rawQuery: vector.raw_query, body,
      organizationId: fields[7], staffId: fields[8], sessionId: fields[9], role: fields[10],
      securityRevision: Number(fields[11]), timestamp: Number(fields[12]), nonce: fields[13],
      purpose: fields[14], idempotencyKey: fields[15], keyId: fields[1],
      serviceKey: fixture.test_only_key,
      dbIdentityKeyId: "synthetic-db-v1", dbIdentityKey: Buffer.alloc(32, 65),
    });

    assert.equal(canonicalPath(vector.raw_path), fields[4]);
    assert.equal(canonicalQuery(vector.raw_query), fields[5]);
    assert.equal(signed.path, fields[4]);
    assert.equal(signed.query, fields[5]);
    assert.deepEqual(signed.fields, fields);
    assert.deepEqual(body, originalBody);
    assert.equal(signed.fields[6], createHash("sha256").update(originalBody).digest("hex"));

    const canonicalBytes = Buffer.from(JSON.stringify(fields), "utf8");
    assert.equal(createHmac("sha256", fixture.test_only_key)
      .update(canonicalBytes).digest("hex"), vector.signature);
    assert.equal(signed.signature, vector.signature);

    for (const [header, fieldIndex] of Object.entries({
      "Protocol-Version": 0, "Key-Id": 1, Service: 2, "Organization-Id": 7,
      "Staff-Id": 8, "Session-Id": 9, Role: 10, "Security-Revision": 11,
      Timestamp: 12, Nonce: 13, Purpose: 14, "Idempotency-Key": 15,
    })) {
      assert.equal(signed.headers.get(`X-CarePulse-${header}`), fields[fieldIndex]);
    }
    assert.equal(signed.headers.get("X-CarePulse-Signature"), vector.signature);
    assert.equal(signed.headers.get("X-CarePulse-Service-Key"), fixture.test_only_key);
    assert.equal(signed.headers.get("X-CarePulse-Db-Key-Id"), "synthetic-db-v1");
    assert.equal(signed.headers.get("X-CarePulse-Db-Proof"), createHmac("sha256", Buffer.alloc(32, 65))
      .update(Buffer.concat([Buffer.from("carepulse-db-context-v1\0synthetic-db-v1\0"), canonicalBytes])).digest("hex"));
    assert.equal(signed.headers.has("Cookie"), false);
    assert.equal(signed.headers.has("Authorization"), false);
  });
}

test("canonical request targets reject ambiguous encodings", () => {
  for (const path of ["/v1/%2Fadmin", "/v1/%5Cadmin", "/v1/%2E%2E/patients", "/v1//patients", "/v1/%25ab"]) {
    assert.throws(() => canonicalPath(path));
  }
  for (const query of ["tag=%ZZ", "tag=%FF", "tag=a&&tag=b"]) {
    assert.throws(() => canonicalQuery(query));
  }
});
