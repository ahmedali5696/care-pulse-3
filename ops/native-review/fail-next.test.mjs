// Isolated regression for the 2026-12-26 native-run session exits: the old
// handler unrouted itself before fulfilling, which forwarded the POST and
// then threw "Route is already handled!" inside the route callback, killing
// the session driver. These tests drive the actual installed Playwright
// handler through the supported Windows transport mapping (origin 3000
// mapped to a disposable loopback port) against a receipt-store server:
// exactly one durable effect, an identical idempotent retry, no redirect
// following during forwarding, and no fallthrough to foreign origins.
// The loopback server enforces the actual BFF request-security contract so
// forwarded mutations keep normal browser request semantics.
import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { createFailNextHandler } from "./lib/fail-next.mjs";

const require = createRequire(new URL("../../apps/web/package.json", import.meta.url));
const { chromium } = require("@playwright/test");
const ORIGIN = "http://127.0.0.1:3000";

function readBody(request) {
  return new Promise(resolve => {
    const chunks = [];
    request.on("data", chunk => chunks.push(chunk));
    request.on("end", () => resolve(Buffer.concat(chunks).toString("utf8")));
  });
}

function requestSecurityProblem(request) {
  const origin = request.headers.origin;
  const host = request.headers.host;
  const from = request.headers["sec-fetch-site"];
  if (!origin || !host || request.headers["x-requested-with"] !== "XMLHttpRequest" ||
      (from !== undefined && from !== "same-origin")) return "missing";
  try {
    const source = new URL(origin);
    if (source.origin !== origin || source.host !== host || source.protocol !== new URL(ORIGIN).protocol) return "mismatch";
  } catch { return "invalid"; }
  return null;
}

async function startServer() {
  const state = { effects: 0, requests: [], receipts: new Map(), getHits: 0, placementHits: 0, targetHits: 0, securityRejects: [] };
  const server = createServer(async (request, response) => {
    const url = new URL(request.url, ORIGIN);
    const json = (status, value) => { response.writeHead(status, { "content-type": "application/json" }); response.end(JSON.stringify(value)); };
    if (request.method === "POST" && (url.pathname === "/api/queue/pause" || url.pathname === "/api/queue/placement")) {
      const problem = requestSecurityProblem(request);
      if (problem) { state.securityRejects.push({ path: url.pathname, problem, host: request.headers.host, origin: request.headers.origin }); json(403, { error: "forbidden" }); return; }
    }
    if (url.pathname === "/reception") { response.writeHead(200, { "content-type": "text/html" }); response.end("<title>CarePulse</title>ok"); return; }
    if (url.pathname === "/target") { state.targetHits++; json(200, { target: true }); return; }
    if (request.method === "GET" && url.pathname === "/api/queue/pause") { state.getHits++; json(200, { data: { paused: true } }); return; }
    if (request.method === "POST" && url.pathname === "/api/queue/placement") {
      state.placementHits++; response.writeHead(302, { location: "/target" }); response.end(); return;
    }
    if (request.method === "POST" && url.pathname === "/api/queue/pause") {
      const recorded = {
        body: await readBody(request),
        key: request.headers["idempotency-key"],
        marker: request.headers["x-carepulse-expected-session"],
        host: request.headers.host,
        origin: request.headers.origin,
        requestedWith: request.headers["x-requested-with"],
        secFetchSite: request.headers["sec-fetch-site"],
      };
      state.requests.push(recorded);
      if (recorded.key === "dummy-conflict-key") { json(409, { error: "conflict" }); return; }
      let receipt = state.receipts.get(recorded.key);
      let replay = true;
      if (!receipt) {
        state.effects++;
        receipt = { data: { paused: true, control_revision: 7 } };
        state.receipts.set(recorded.key, receipt);
        replay = false;
      }
      json(200, { ...receipt, replay });
      return;
    }
    json(404, {});
  });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  return { server, state, port: server.address().port };
}

async function launchMappedPage(port) {
  const browser = await chromium.launch({
    headless: true,
    args: [`--host-resolver-rules=MAP 127.0.0.1:3000 127.0.0.1:${port}`],
  });
  const context = await browser.newContext();
  // Same registration order as session.mjs: allowlist first, failNext second.
  await context.route("**/*", route =>
    [ORIGIN].includes(new URL(route.request().url()).origin) ? route.continue() : route.abort());
  const page = await context.newPage();
  await page.goto(ORIGIN + "/reception");
  return { browser, page };
}

const pauseCommand = {
  method: "POST",
  headers: {
    "content-type": "application/json",
    "idempotency-key": "dummy-idempotency-key-1",
    "x-carepulse-expected-session": "dummy-session-marker",
    "x-requested-with": "XMLHttpRequest",
  },
  body: JSON.stringify({ paused: true, expected_control_revision: 6 }),
};

test("first reply is replaced after exactly one forward; identical retry replays without a second effect", { timeout: 90_000 }, async () => {
  const { server, state, port } = await startServer();
  const evil = createServer((request, response) => { response.writeHead(200); response.end("{}"); });
  await new Promise(resolve => evil.listen(0, "127.0.0.1", resolve));
  const { browser, page } = await launchMappedPage(port);
  try {
    const events = [];
    await page.route("**/api/queue/pause", createFailNextHandler({
      method: "POST", origin: ORIGIN, fetchOrigin: `http://127.0.0.1:${port}`, onEvent: event => events.push(event),
    }));

    // Foreign origin falls through to the allowlist abort and stays armed.
    const evilResult = await page.evaluate(async evilPort => {
      try {
        const response = await fetch(`http://127.0.0.1:${evilPort}/api/queue/pause`, { method: "POST" });
        return response.status;
      } catch { return "blocked"; }
    }, evil.address().port);
    assert.equal(evilResult, "blocked");

    // Wrong method falls through untouched.
    const getResult = await page.evaluate(async () => {
      const response = await fetch("/api/queue/pause");
      return { status: response.status, json: await response.json() };
    });
    assert.equal(getResult.status, 200);
    assert.equal(state.getHits, 1);

    const send = () => page.evaluate(async command => {
      const response = await fetch("/api/queue/pause", command);
      return { status: response.status, json: await response.json() };
    }, pauseCommand);

    const first = await send();
    assert.equal(first.status, 502);
    assert.equal(state.effects, 1);

    const retry = await send();
    assert.equal(retry.status, 200);
    assert.equal(retry.json.replay, true);
    assert.equal(retry.json.data.control_revision, 7);
    assert.equal(state.effects, 1);
    assert.equal(state.requests.length, 2);
    assert.deepEqual(
      (({ secFetchSite, ...rest }) => rest)(state.requests[1]),
      (({ secFetchSite, ...rest }) => rest)(state.requests[0]),
    );
    assert.deepEqual(state.securityRejects, []);
    assert.equal(state.requests[0].host, "127.0.0.1:3000");
    assert.equal(state.requests[0].origin, ORIGIN);
    assert.equal(state.requests[0].requestedWith, "XMLHttpRequest");
    assert.deepEqual(events.map(event => event.stage), ["forward-begin", "forwarded", "replaced"]);
    assert.equal(events[1].status, 200);
  } finally {
    await browser.close();
    server.close();
    evil.close();
  }
});

test("non-successful original reply passes through instead of simulating loss", { timeout: 90_000 }, async () => {
  const { server, state, port } = await startServer();
  const { browser, page } = await launchMappedPage(port);
  try {
    const events = [];
    await page.route("**/api/queue/pause", createFailNextHandler({
      method: "POST", origin: ORIGIN, fetchOrigin: `http://127.0.0.1:${port}`, onEvent: event => events.push(event),
    }));
    const result = await page.evaluate(async command => {
      const response = await fetch("/api/queue/pause", command);
      return { status: response.status, json: await response.json() };
    }, {
      method: "POST",
      headers: { ...pauseCommand.headers, "idempotency-key": "dummy-conflict-key" },
      body: pauseCommand.body,
    });
    assert.equal(result.status, 409);
    assert.equal(state.effects, 0);
    assert.deepEqual(state.securityRejects, []);
    assert.deepEqual(events.map(event => event.stage), ["forward-begin", "forwarded", "passed-through"]);
    assert.equal(events[1].status, 409);
  } finally {
    await browser.close();
    server.close();
  }
});

test("forwarding fetches a redirect without following it", { timeout: 90_000 }, async () => {
  const { server, state, port } = await startServer();
  const { browser, page } = await launchMappedPage(port);
  try {
    await page.route("**/api/queue/placement", createFailNextHandler({
      method: "POST", origin: ORIGIN, fetchOrigin: `http://127.0.0.1:${port}`,
    }));
    const result = await page.evaluate(async () => {
      const response = await fetch("/api/queue/placement", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-requested-with": "XMLHttpRequest",
          "idempotency-key": "dummy-idempotency-key-placement",
          "x-carepulse-expected-session": "dummy-session-marker",
        },
        body: "{}",
        redirect: "manual",
      });
      return response.type;
    });
    assert.equal(result, "opaqueredirect");
    assert.equal(state.placementHits, 1);
    assert.equal(state.targetHits, 0);
    assert.deepEqual(state.securityRejects, []);
  } finally {
    await browser.close();
    server.close();
  }
});

test("a failed forward aborts without a synthetic reply and disarms instead of throwing", async () => {
  const events = [];
  const handler = createFailNextHandler({
    method: "POST", origin: ORIGIN, fetchOrigin: "http://127.0.0.1:13000", onEvent: event => events.push(event),
  });
  let fulfilled = null;
  let abortedWith = null;
  let fetchCalls = 0;
  let fetchOptions = null;
  let fallbackCalls = 0;
  const route = {
    request: () => ({
      method: () => "POST",
      url: () => ORIGIN + "/api/queue/pause",
      headers: () => ({ "content-type": "application/json", "x-requested-with": "XMLHttpRequest", origin: ORIGIN }),
    }),
    fetch: async options => { fetchCalls++; fetchOptions = options; throw new Error("connection reset"); },
    fulfill: async options => { fulfilled = options; },
    abort: async errorCode => { abortedWith = errorCode; },
    fallback: async () => { fallbackCalls++; },
  };
  await handler(route);
  assert.equal(fulfilled, null);
  assert.equal(abortedWith, "failed");
  assert.equal(fetchOptions.maxRetries, 0);
  assert.equal(fetchOptions.maxRedirects, 0);
  assert.equal(new URL(fetchOptions.url).port, "13000");
  assert.equal(new URL(fetchOptions.url).pathname, "/api/queue/pause");
  assert.equal(fetchOptions.headers.host, "127.0.0.1:3000");
  assert.equal(fetchOptions.headers.origin, ORIGIN);
  assert.equal(fetchOptions.headers["x-requested-with"], "XMLHttpRequest");
  await handler(route);
  assert.equal(fetchCalls, 1);
  assert.equal(fallbackCalls, 1);
  assert.deepEqual(events.map(event => event.stage), ["forward-begin", "forward-failed", "aborted"]);
});
