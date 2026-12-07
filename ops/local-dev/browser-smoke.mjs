import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import { existsSync } from "node:fs";
import { createRequire } from "node:module";
import { setTimeout as delay } from "node:timers/promises";

const origin = "http://127.0.0.1:3000";
const mailOrigin = "http://127.0.0.1:8025";
const recipient = "first-owner@example.invalid";
const require = createRequire(new URL("../../apps/web/package.json", import.meta.url));
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

// Disable diagnostics before loading Playwright: call logs may contain credentials.
for (const name of ["DEBUG", "DEBUG_FILE", "PWDEBUG", "NODE_DEBUG", "NODE_DEBUG_NATIVE"]) {
  delete process.env[name];
}

async function mailJson(path) {
  const response = await fetch(mailOrigin + path, {
    redirect: "error", signal: AbortSignal.timeout(5_000), cache: "no-store",
  });
  assert.equal(response.status, 200);
  return response.json();
}

async function messages(kind) {
  const mailbox = await mailJson("/api/v1/messages");
  assert(Array.isArray(mailbox.messages));
  const subject = "[SYNTHETIC ONLY] CarePulse " + (kind === "invite" ? "invitation" : "reset");
  return mailbox.messages.filter((message) =>
    message.Subject === subject &&
    message.To.some((address) => address.Address === recipient));
}

async function delivery(kind) {
  const deadline = Date.now() + 45_000;
  do {
    const matching = await messages(kind);
    assert(matching.length <= 1);
    if (matching.length === 1) {
      const message = await mailJson("/api/v1/message/" + encodeURIComponent(matching[0].ID));
      const path = kind === "invite" ? "/auth/invite-accept" : "/auth/reset";
      const links = message.Text.match(/https?:\/\/[^\s<>]+\/auth\/(?:invite-accept|reset)#[^\s<>]+/g) ?? [];
      assert.equal(links.length, 1);
      const link = new URL(links[0]);
      assert(link.origin === origin && link.pathname === path && !link.search && !link.username && !link.password && link.hash);
      return link;
    }
    await delay(500);
  } while (Date.now() < deadline);
  throw new Error("Synthetic delivery unavailable");
}

function password() {
  return "Synthetic!" + randomBytes(24).toString("base64url");
}

async function submit(page, label, path, expectedStatus = 200) {
  const [response] = await Promise.all([
    page.waitForResponse((reply) =>
      reply.request().method() === "POST" && new URL(reply.url()).origin === origin &&
      new URL(reply.url()).pathname === path),
    page.getByRole("button", { name: label, exact: true }).click(),
  ]);
  assert.equal(response.status(), expectedStatus);
}

async function openProof(page, link) {
  await page.goto(link.href);
  await page.locator("main form button[type=submit]").waitFor({ state: "visible" });
  await page.waitForFunction(() => !location.hash && !location.search && !("__carepulseTakeAuthFragment" in window));
}

async function activate(page, invitation, credential) {
  await openProof(page, invitation);
  await page.getByLabel("Full name", { exact: true }).fill("Synthetic Local First Owner");
  await page.getByLabel("Password", { exact: true }).fill(credential);
  await submit(page, "Activate account", "/api/auth/invite-accept");
  await page.getByText("Your account is active. You can now sign in.", { exact: true }).waitFor();
}

async function login(page, credential, expectedStatus = 200) {
  await page.goto("/auth/login");
  await page.getByRole("heading", { name: "Sign in to your clinic" }).waitFor();
  await page.getByLabel("Email address", { exact: true }).fill(recipient);
  await page.getByLabel("Password", { exact: true }).fill(credential);
  await submit(page, "Sign in", "/api/auth/login", expectedStatus);
}

async function workspace(page, organization) {
  await page.getByRole("heading", { name: "Workspace", exact: true }).waitFor();
  assert(await page.evaluate(async (expectedOrganization) => {
    const response = await fetch("/api/session", { credentials: "same-origin", cache: "no-store" });
    if (response.status !== 200) return false;
    const session = (await response.json()).data;
    return session?.role === "DOCTOR_OWNER" && session.organization_id === expectedOrganization &&
      typeof session.session_marker === "string" && /^[0-9a-f]{64}$/.test(session.session_marker);
  }, organization));
}

async function sessionMarker(page) {
  const marker = await page.evaluate(async () => {
    const response = await fetch("/api/session", { credentials: "same-origin", cache: "no-store" });
    return response.ok ? (await response.json()).data?.session_marker : null;
  });
  assert(typeof marker === "string" && /^[0-9a-f]{64}$/.test(marker));
  return marker;
}

async function requestReset(page) {
  await page.goto("/auth/recovery");
  await page.getByLabel("Email address", { exact: true }).fill(recipient);
  await submit(page, "Request reset link", "/api/auth/reset-request");
  await page.getByText("If the account is eligible, a reset link will be sent. Check your inbox.", { exact: true }).waitFor();
}

async function resetPassword(page, link, credential) {
  await openProof(page, link);
  await page.getByLabel("New password", { exact: true }).fill(credential);
  await submit(page, "Reset password", "/api/auth/reset-complete");
  await page.getByText("Password reset confirmed. Sign in with your new password.", { exact: true }).waitFor();
}

async function revokedSession(page, cookies, marker) {
  await page.context().addCookies(cookies);
  for (const path of ["/api/session", "/api/patients"]) {
    const status = await page.evaluate(async ({ apiPath, marker }) => (await fetch(apiPath, {
      credentials: "same-origin", redirect: "manual", cache: "no-store", signal: AbortSignal.timeout(5_000),
      ...(apiPath === "/api/patients" ? { headers: { "X-CarePulse-Expected-Session": marker } } : {}),
    })).status, { apiPath: path, marker });
    assert.equal(status, 401);
  }
  await page.reload();
  await page.getByRole("heading", { name: "Sign in to your clinic" }).waitFor();
  assert.equal(await page.getByRole("heading", { name: "Workspace", exact: true }).count(), 0);
}

async function denyOldPassword(page, credential) {
  await login(page, credential, 401);
  await page.getByText("Unable to sign in. Check your credentials or contact your clinic.", { exact: true }).waitFor();
  assert.equal(await page.evaluate(async () => (await fetch("/api/session", { cache: "no-store" })).status), 401);
}

async function localContext(browser) {
  const context = await browser.newContext({
    baseURL: origin, locale: "en-US", serviceWorkers: "block",
  });
  context.setDefaultTimeout(15_000);
  context.setDefaultNavigationTimeout(15_000);
  await context.route("**/*", (route) =>
    new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
  return context;
}

async function step(label, verify) {
  try {
    const evidence = await verify();
    console.log("PASS " + label);
    return evidence;
  } catch {
    // Error objects can include Playwright call logs, credentials or URLs.
    console.error("FAIL " + label);
    throw new Error("Smoke checkpoint failed");
  }
}

async function main() {
  assert.equal(process.platform, "win32");
  const { chromium } = require("@playwright/test");
  const invitation = await step("fresh synthetic invitation", async () => {
    assert.equal((await messages("reset")).length, 0);
    return delivery("invite");
  });
  const organization = new URLSearchParams(invitation.hash.slice(1)).get("organization_id");
  assert(uuid.test(organization ?? ""));
  const initialPassword = password();
  const changedPassword = password();
  const browser = await step("local Chromium launch", () => chromium.launch({
    headless: true,
    args: ["--host-resolver-rules=MAP 127.0.0.1:3000 127.0.0.1:13000"],
    ...(existsSync(chromium.executablePath()) ? {} : { channel: "chrome" }),
  }));
  try {
    const ownerContext = await localContext(browser);
    const recoveryContext = await localContext(browser);
    const owner = await ownerContext.newPage();
    const recovery = await recoveryContext.newPage();
    await step("rendered invitation activation", () => activate(owner, invitation, initialPassword));
    await step("first login and authenticated Workspace", async () => {
      await login(owner, initialPassword);
      await workspace(owner, organization);
    });
    const cookies = await ownerContext.cookies(origin);
    const marker = await sessionMarker(owner);
    assert(cookies.some((cookie) => cookie.name.endsWith("session_token")));
    await step("rendered reset request", () => requestReset(recovery));
    const reset = await step("actual synthetic reset email", async () => {
      const link = await delivery("reset");
      assert.equal(new URLSearchParams(link.hash.slice(1)).get("organization_id"), organization);
      return link;
    });
    await step("rendered password reset", () => resetPassword(recovery, reset, changedPassword));
    await step("old session revoked", () => revokedSession(owner, cookies, marker));
    await step("old password denied", () => denyOldPassword(recovery, initialPassword));
    await step("new password and authenticated Workspace", async () => {
      await login(recovery, changedPassword);
      await workspace(recovery, organization);
    });
  } finally {
    await browser.close();
  }
}

try {
  await main();
  console.log("PASS NATIVE_BROWSER_SMOKE");
} catch {
  console.error("FAIL NATIVE_BROWSER_SMOKE (last PASS identifies the completed checkpoint)");
  process.exitCode = 1;
}
