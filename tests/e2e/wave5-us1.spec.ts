import { execFileSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Locator, type Page } from "@playwright/test";

const origin = "http://127.0.0.1:3000";
const repository = resolve(__dirname, "../..");
const ownerEmail = "wave5-owner@example.invalid";
const receptionistEmail = "wave5-receptionist@example.invalid";
const expiredEmail = "wave5-expired@example.invalid";
const initialPassword = "CarePulse-Synthetic-W5-Only!384920";
const changedPassword = "CarePulse-Synthetic-W5-Changed!672381";
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const genericInviteFailure = "Unable to activate this invitation. It may be invalid, expired or already used.";
const recoveryAcknowledgment = "If the account is eligible, a reset link will be sent. Check your inbox.";

function projectName(): string {
  const project = process.env.CP_CI_PROJECT ?? "";
  if (process.env.CI !== "true" || !/^carepulse-ci-[0-9]+-[0-9]+$/.test(project) ||
      process.env.COMPOSE_PROJECT_NAME !== project) throw new Error("U-01 requires disposable Compose CI");
  return project;
}

function compose(profile: "test" | "sender", args: string[]): string {
  try {
    return execFileSync("docker", ["compose", "-p", projectName(), "--profile", profile, "run", "--rm", "--no-deps", "-T", ...args], {
      cwd: repository, encoding: "utf8", timeout: 30_000, maxBuffer: 64 * 1024,
      stdio: ["ignore", "pipe", "pipe"],
    }).trim();
  } catch {
    throw new Error("Disposable U-01 fixture process failed");
  }
}

function fixture(...args: string[]): string {
  const migration = process.env.CP_MIGRATION_SECRET_FILE;
  const config = process.env.CP_WAVE5_COMPOSE_CONFIG_PATH;
  if (!migration || !config) throw new Error("Missing private U-01 fixture inputs");
  return compose("test", [
    "-e", "CI=true", "-e", `CP_CI_PROJECT=${projectName()}`,
    "-e", `COMPOSE_PROJECT_NAME=${projectName()}`,
    "-e", "CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json",
    "-v", `${migration}:/run/secrets/migration_password:ro`,
    "-v", `${config}:/tmp/foundation-compose.json:ro`,
    "test", "python", "tests/e2e/wave5-us1-fixture.py", ...args,
  ]);
}

function clearSourceThrottle() {
  if (fixture("clear-source") !== "SOURCE_RESET") throw new Error("Synthetic source isolation unavailable");
}

function deliver(organization: string, recipient: string, kind: "invite" | "reset"): string {
  if (!uuid.test(organization)) throw new Error("Invalid fixture organization");
  if (compose("sender", ["sender", "--organization-id", organization]) !== "SENT") {
    throw new Error("Synthetic delivery not confirmed");
  }
  return compose("test", ["test", "python", "tests/e2e/extract_mailpit_invitation.py", "--recipient", recipient, "--kind", kind]);
}

function privateOwnerLink(): string {
  const file = process.env.CP_WAVE5_INVITE_LINK_FILE;
  if (!file || process.env.CP_WAVE5_OWNER_EMAIL !== ownerEmail) throw new Error("Missing U-01 Owner invitation");
  return readFileSync(file, "utf8").trim();
}

async function openProof(page: Page, privateLink: string, path: "/auth/invite-accept" | "/auth/reset") {
  // Navigate only to the clean path; a real delivery fragment is introduced before
  // hydration, never in Playwright navigation arguments, reports or screenshots.
  try {
    const link = new URL(privateLink);
    if (link.origin !== origin || link.pathname !== path || link.search || !link.hash) throw new Error("Invalid delivery");
    await page.addInitScript(({ route, fragment }) => {
      if (location.pathname === route) history.replaceState(history.state, "", route + fragment);
    }, { route: path, fragment: link.hash });
    await page.goto(path);
  } catch {
    throw new Error("Private synthetic delivery could not be opened");
  }
  await expect.poll(() => page.evaluate(() => location.hash === "" && location.search === "")).toBe(true);
}

async function assertCleanProofUrl(page: Page) {
  // Keep assertion failures boolean-only; the delivered proof must never enter test output.
  expect(await page.evaluate(() => {
    const historyState = JSON.stringify(history.state) ?? "";
    return !location.hash && !location.search &&
      !historyState.includes("non-secret-url-regression-marker") &&
      !historyState.includes("proof_reference=") && !historyState.includes("proof=") &&
      !("__carepulseTakeAuthFragment" in window);
  })).toBe(true);
}

async function switchProofLocale(page: Page, locale: "ar" | "en") {
  const language = page.getByRole("button", { name: locale === "ar" ? "العربية" : "English", exact: true });
  await language.click();
  await expect(page.locator("html")).toHaveAttribute("lang", locale);
  await expect(language).toBeEnabled();
  await assertCleanProofUrl(page);
}

async function directProofNavigationRegression(page: Page) {
  // December 5 rendered-review incident: a direct fragment navigation was scrubbed,
  // but a locale refresh restored it. Exercise the real initial URL with a non-secret marker.
  for (const path of ["/auth/invite-accept", "/auth/reset"]) {
    await page.goto(`${path}#non-secret-url-regression-marker`);
    await expect(page.locator("main [role=alert]")).toBeVisible();
    await expect(page).toHaveTitle(path.endsWith("invite-accept") ? "Accept your CarePulse invitation | CarePulse" : "Set a new password | CarePulse");
    await assertCleanProofUrl(page);
    await switchProofLocale(page, "ar");
    await expect(page).toHaveTitle(path.endsWith("invite-accept") ? "قبول دعوتك إلى CarePulse | CarePulse" : "تعيين كلمة مرور جديدة | CarePulse");
    await switchProofLocale(page, "en");
    await expect(page.locator("main [role=alert]")).toBeVisible();
    await expect(page.locator("main form")).toHaveCount(0);
    // A late fragment is not a new document delivery and must be rejected.
    await Promise.all([
      page.waitForEvent("load"),
      page.evaluate(() => { location.hash = "non-secret-url-regression-marker"; }),
    ]);
    await expect(page.locator("main [role=alert]")).toBeVisible();
    await assertCleanProofUrl(page);
    await expect(page.locator("main form")).toHaveCount(0);
  }
}

async function proofExitRegression(page: Page) {
  // Format-valid but deliberately nonexistent synthetic proofs: no credential or API mutation.
  const organization = "00000000-0000-4000-8000-000000000001";
  const variants = [
    { path: "/auth/invite-accept", reference: "00000000-0000-4000-8000-000000000002", proof: "A".repeat(43) },
    { path: "/auth/reset", reference: "0".repeat(64), proof: "A".repeat(24) },
  ];
  for (const { path, reference, proof } of variants) {
    const syntheticLink = `${path}#organization_id=${organization}&proof_reference=${reference}&proof=${proof}`;
    await page.goto("/auth/login");
    await page.goto(syntheticLink);
    await expect(page.locator("main form button[type=submit]")).toBeEnabled();
    await assertCleanProofUrl(page);
    // Even a retained document must lose its actionable form when pagehide fires.
    await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true })));
    await expect(page.locator("main [role=alert]")).toBeVisible();
    await expect(page.locator("main form")).toHaveCount(0);
    await page.goto("/auth/login");
    await page.goto(syntheticLink);
    await expect(page.locator("main form button[type=submit]")).toBeEnabled();
    await assertCleanProofUrl(page);
    await page.goto("/auth/login");
    await page.goBack();
    await expect(page.locator("main [role=alert]")).toBeVisible();
    await expect(page.locator("main form")).toHaveCount(0);
    await assertCleanProofUrl(page);
  }
}

async function fillCredential(field: Locator, credential: string) {
  try { await field.fill(credential); }
  catch { throw new Error("Credential field could not be populated"); }
}

async function submit(page: Page, button: Locator, route: string, status: number) {
  const [response] = await Promise.all([
    page.waitForResponse((reply) => reply.request().method() === "POST" && new URL(reply.url()).pathname === route),
    button.click(),
  ]);
  expect(response.status()).toBe(status);
}

async function invite(page: Page, name: string, status: 200 | 403) {
  await page.getByLabel("Full name", { exact: true }).fill(name);
  await fillCredential(page.getByLabel("Password", { exact: true }), initialPassword);
  await submit(page, page.getByRole("button", { name: "Activate account" }), "/api/auth/invite-accept", status);
  await expect(page.getByText(status === 200 ? "Your account is active. You can now sign in." : genericInviteFailure, { exact: true })).toBeVisible();
}

async function login(page: Page, email: string, credential: string) {
  await expect(page.getByRole("heading", { name: "Sign in to your clinic" })).toBeVisible();
  await expect(page).toHaveTitle("Sign in to your clinic | CarePulse");
  await page.getByLabel("Email address", { exact: true }).fill(email);
  await fillCredential(page.getByLabel("Password", { exact: true }), credential);
  await submit(page, page.getByRole("button", { name: "Sign in", exact: true }), "/api/auth/login", 200);
  await expect(page.getByRole("heading", { name: "Workspace", exact: true })).toBeVisible();
  await expect(page).toHaveTitle("Workspace | CarePulse");
}

async function readStatus(page: Page, path: string): Promise<number> {
  const marker = path === "/api/patients" ? (await currentSession(page)).session_marker : null;
  return page.evaluate(async ({ route, marker }) => (await fetch(route, {
    credentials: "same-origin", cache: "no-store",
    ...(marker ? { headers: { "X-CarePulse-Expected-Session": marker } } : {}),
  })).status, { route: path, marker });
}

type OldSession = { cookie: string; marker: string };

async function oldCookie(page: Page): Promise<OldSession> {
  const marker = (await currentSession(page)).session_marker;
  const cookies = await page.context().cookies(origin);
  if (!cookies.some((cookie) => cookie.name.endsWith("session_token"))) throw new Error("Missing authenticated session cookie");
  return { cookie: cookies.map((cookie) => `${cookie.name}=${cookie.value}`).join("; "), marker };
}

async function deniedOldCookie({ cookie, marker }: OldSession) {
  const statuses = await Promise.all(["/api/session", "/api/patients"].map(async (path) => {
    try {
      return (await fetch(origin + path, { headers: { cookie, ...(path === "/api/patients" ? { "X-CarePulse-Expected-Session": marker } : {}) }, redirect: "manual", cache: "no-store" })).status;
    } catch { throw new Error("Old-session witness unavailable"); }
  }));
  expect(statuses).toEqual([401, 401]);
}

async function focusAndDeny(page: Page) {
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await page.bringToFront();
  await expect(page.getByRole("heading", { name: "Sign in to your clinic" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Workspace", exact: true })).toHaveCount(0);
}

type Staff = { id: string; revision: number; security_revision: number; operational_manager: boolean };
type Session = { id: string; organization_id: string; role: "DOCTOR_OWNER" | "RECEPTIONIST"; operational_manager: boolean; revision: number; session_marker: string };

async function currentSession(page: Page): Promise<Session> {
  const session = await page.evaluate(async () => {
    const response = await fetch("/api/session", { credentials: "same-origin", cache: "no-store" });
    return { status: response.status, session: (await response.json()).data };
  });
  expect(session.status).toBe(200);
  expect(typeof session.session?.session_marker === "string" && /^[0-9a-f]{64}$/.test(session.session.session_marker)).toBe(true);
  return session.session as Session;
}

async function sameAccountReplacement(page: Page, original: Session) {
  const held = Promise.withResolvers<void>();
  const release = Promise.withResolvers<void>();
  const patientList = (url: URL) => url.pathname === "/api/patients";
  await page.route(patientList, async route => {
    try {
      // Hold an actual response authorized under A, then deliver it after B replaces the cookie.
      const response = await route.fetch();
      if (response.status() !== 200 || (await route.request().headerValue("x-carepulse-expected-session")) !== original.session_marker) {
        throw new Error("Original patient read was not authorized");
      }
      held.resolve();
      await release.promise;
      await route.fulfill({ response });
    } catch {
      held.reject(new Error("Controlled patient response unavailable"));
      await route.abort().catch(() => {});
    }
  }, { times: 1 });
  try {
    await Promise.all([
      page.getByRole("link", { name: "Open patient directory", exact: true }).click(),
      held.promise,
    ]);
    const status = await page.evaluate(async ({ email, password }) => (await fetch("/api/auth/login", {
      method: "POST", credentials: "same-origin", cache: "no-store",
      headers: { "Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest" },
      body: JSON.stringify({ email, password }),
    })).status, { email: ownerEmail, password: initialPassword });
    expect(status).toBe(200);
    const replacement = await currentSession(page);
    expect(replacement.id === original.id && replacement.organization_id === original.organization_id &&
      replacement.role === original.role && replacement.revision === original.revision &&
      replacement.operational_manager === original.operational_manager &&
      replacement.session_marker !== original.session_marker).toBe(true);
    release.resolve();
    // The response belongs to A; a fresh continuity check must reject it without exposing the list.
    await expect(page.getByRole("heading", { name: "Sign in to your clinic" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Register patient", exact: true })).toHaveCount(0);
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Workspace", exact: true })).toBeVisible();
    expect((await currentSession(page)).session_marker === replacement.session_marker).toBe(true);
  } finally {
    release.resolve();
    await page.unroute(patientList);
  }
}

async function staffRequest(page: Page, path: string, method: "GET" | "POST" | "PATCH", options: { body?: object; key?: string; status?: number } = {}): Promise<Staff> {
  const answer = await page.evaluate(async ({ route, verb, body, key }) => {
    const headers: Record<string, string> = { "X-Requested-With": "XMLHttpRequest" };
    if (body) headers["Content-Type"] = "application/json";
    if (key) headers["Idempotency-Key"] = key;
    const response = await fetch(route, {
      method: verb, headers, credentials: "same-origin", cache: "no-store",
      ...(body ? { body: JSON.stringify(body) } : {}),
    });
    return { status: response.status, staff: (await response.json()).data };
  }, { route: path, verb: method, body: options.body, key: options.key });
  expect(answer.status).toBe(options.status ?? 200);
  if (!answer.staff || !uuid.test(answer.staff.id) || !Number.isSafeInteger(answer.staff.revision) ||
      !Number.isSafeInteger(answer.staff.security_revision)) throw new Error("Unexpected synthetic staff projection");
  return answer.staff as Staff;
}

function revisions(staff: Staff) {
  return { reason: "Synthetic U-01 acceptance", expected_revision: staff.revision, expected_security_revision: staff.security_revision };
}

function createReceptionist(owner: Page, email: string) {
  return staffRequest(owner, "/api/staff/receptionists", "POST", {
    body: { email, name: "Synthetic U-01 Receptionist", reason: "Synthetic U-01 acceptance" }, key: randomUUID(), status: 201,
  });
}

async function ownerInvitation(page: Page, privateLink: string) {
  await openProof(page, privateLink, "/auth/invite-accept");
  await expect(page.locator("html")).toHaveAttribute("lang", "ar");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  const arabicName = page.getByLabel("الاسم الكامل", { exact: true });
  await page.getByRole("button", { name: "تفعيل الحساب" }).click();
  await expect(arabicName).toBeFocused();
  await expect(arabicName).toHaveAttribute("aria-invalid", "true");
  await expect(arabicName).toHaveAccessibleDescription("أدخل الاسم الكامل.");
  await arabicName.fill("مالك عيادة تجريبي");
  await fillCredential(page.getByLabel("كلمة المرور", { exact: true }), initialPassword);
  await switchProofLocale(page, "en");
  await expect(page.locator("html")).toHaveAttribute("dir", "ltr");
  const name = page.getByLabel("Full name", { exact: true });
  const password = page.getByLabel("Password", { exact: true });
  await expect(name).toHaveValue("مالك عيادة تجريبي");
  expect(await password.evaluate((input, expected) => (input as HTMLInputElement).value === expected, initialPassword)).toBe(true);
  await name.focus();
  await page.keyboard.press("Tab");
  await expect(password).toBeFocused();
  await submit(page, page.getByRole("button", { name: "Activate account" }), "/api/auth/invite-accept", 200);
  await expect(page.getByText("Your account is active. You can now sign in.", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Back to sign in" }).click();
}

async function delegation(owner: Page, reception: Page, staffId: string) {
  const route = `/api/staff/receptionists/${staffId}`;
  const ordinaryCookie = await oldCookie(reception);
  const current = await staffRequest(owner, route, "GET");
  const granted = await staffRequest(owner, `${route}/permissions`, "PATCH", { body: { ...revisions(current), operational_manager: true } });
  expect(granted.operational_manager).toBe(true);
  await deniedOldCookie(ordinaryCookie);
  await focusAndDeny(reception);
  await expect(reception.getByLabel("Service date", { exact: true })).toHaveCount(0);
  await login(reception, receptionistEmail, initialPassword);
  await expect(reception.getByText("Receptionist · Operational manager", { exact: true }).first()).toBeVisible();
  expect((await currentSession(reception)).operational_manager).toBe(true);
  expect(await readStatus(reception, "/api/patients")).toBe(200);
  expect(await readStatus(reception, "/api/settings/queue")).toBe(200);
  const managerCookie = await oldCookie(reception);
  const revoked = await staffRequest(owner, `${route}/permissions`, "PATCH", { body: { ...revisions(granted), operational_manager: false } });
  expect(revoked.operational_manager).toBe(false);
  await deniedOldCookie(managerCookie);
  await focusAndDeny(reception);
  await login(reception, receptionistEmail, initialPassword);
  await expect(reception.getByText("Receptionist", { exact: true }).first()).toBeVisible();
  await expect(reception.getByText("Receptionist · Operational manager", { exact: true })).toHaveCount(0);
  expect((await currentSession(reception)).operational_manager).toBe(false);
  expect(await readStatus(reception, "/api/patients")).toBe(200);
  expect(await readStatus(reception, "/api/settings/queue")).toBe(403);
  const beforeLogout = await oldCookie(reception);
  await submit(reception, reception.getByRole("button", { name: "Sign out", exact: true }), "/api/auth/logout", 200);
  await expect(reception.getByRole("heading", { name: "Sign in to your clinic" })).toBeVisible();
  await deniedOldCookie(beforeLogout);
}

async function recoveryRequest(page: Page, email: string) {
  await page.goto("/auth/recovery");
  await expect(page).toHaveTitle("Recover account access | CarePulse");
  await expect(page.getByText(/Receptionists: contact your clinic owner for help regaining access\./)).toBeVisible();
  const field = page.getByLabel("Email address", { exact: true });
  await field.fill("not-an-email");
  await page.getByRole("button", { name: "Request reset link" }).click();
  await expect(field).toBeFocused();
  await expect(field).toHaveAccessibleDescription("Enter a valid email address, such as name@example.com.");
  await field.fill(email);
  await submit(page, page.getByRole("button", { name: "Request reset link" }), "/api/auth/reset-request", 200);
  await expect(page.getByText(recoveryAcknowledgment, { exact: true })).toBeVisible();
}

async function narrowNavigation(page: Page) {
  const original = page.viewportSize();
  await page.setViewportSize({ width: 320, height: 844 });
  try {
    const nav = page.getByRole("navigation", { name: "Clinic navigation" });
    await nav.getByRole("link", { name: "Appointments", exact: true }).click();
    const active = nav.getByRole("link", { name: "Appointments", exact: true });
    await expect(active).toHaveAttribute("aria-current", "page");
    await expect(page.getByRole("heading", { name: "Appointments", exact: true })).toBeVisible();
    expect(await active.evaluate(link => {
      const label = link.querySelector("span")!;
      const bounds = link.getBoundingClientRect();
      const range = document.createRange();
      range.selectNodeContents(label);
      return Array.from(range.getClientRects()).every(rect => rect.left >= bounds.left && rect.right <= bounds.right) &&
        document.documentElement.scrollWidth === document.documentElement.clientWidth;
    })).toBe(true);
    await expect(page.getByRole("button", { name: "Sign out", exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "English", exact: true })).toBeVisible();
    await nav.getByRole("link", { name: "Workspace", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Workspace", exact: true })).toBeVisible();
  } finally {
    if (original) await page.setViewportSize(original);
  }
}

test("localized authentication preserves intent and enforces live session authority", async ({ browser }) => {
  test.setTimeout(120_000);
  projectName();
  const unsupported = await browser.newContext({ baseURL: origin, locale: "fr-FR" });
  const ownerContext = await browser.newContext({ baseURL: origin, locale: "ar-EG" });
  const receptionistContext = await browser.newContext({ baseURL: origin, locale: "en-US" });
  const noScript = await browser.newContext({ baseURL: origin, locale: "en-US", javaScriptEnabled: false });
  try {
    const unhydrated = await noScript.newPage();
    await unhydrated.goto("/auth/login");
    await expect(unhydrated.locator("form")).toHaveAttribute("method", "post");
    await expect(unhydrated.getByLabel("Email address", { exact: true })).toBeDisabled();
    await expect(unhydrated.getByLabel("Password", { exact: true })).toBeDisabled();
    await expect(unhydrated.getByRole("button", { name: "Sign in", exact: true })).toBeDisabled();
    await noScript.close();
    const publicPage = await unsupported.newPage();
    await publicPage.goto("/");
    await expect(publicPage.getByRole("heading", { name: "Sign in to your clinic" })).toBeVisible();
    await expect(publicPage.locator("html")).toHaveAttribute("lang", "en");
    await expect(publicPage.locator("html")).toHaveAttribute("dir", "ltr");
    await expect(publicPage).toHaveTitle("Sign in to your clinic | CarePulse");
    await switchProofLocale(publicPage, "ar");
    await expect(publicPage).toHaveTitle("تسجيل الدخول إلى العيادة | CarePulse");
    await publicPage.getByLabel("البريد الإلكتروني", { exact: true }).fill("t035-unknown@example.invalid");
    await fillCredential(publicPage.getByLabel("كلمة المرور", { exact: true }), initialPassword);
    await submit(publicPage, publicPage.getByRole("button", { name: "تسجيل الدخول", exact: true }), "/api/auth/login", 401);
    await expect(publicPage.locator("main [role=alert]")).toBeVisible();
    await expect(publicPage).toHaveTitle("تسجيل الدخول إلى العيادة | CarePulse");
    await switchProofLocale(publicPage, "en");
    await expect(publicPage).toHaveTitle("Sign in to your clinic | CarePulse");
    await publicPage.goto("/reconciliation");
    await expect(publicPage.getByRole("heading", { name: "Sign in to your clinic" })).toBeVisible();
    await expect(publicPage.getByLabel("Service date", { exact: true })).toHaveCount(0);
    await directProofNavigationRegression(publicPage);
    await proofExitRegression(publicPage);
    const owner = await ownerContext.newPage();
    const ownerLink = privateOwnerLink();
    await ownerInvitation(owner, ownerLink);
    const replay = await receptionistContext.newPage();
    await openProof(replay, ownerLink, "/auth/invite-accept");
    await invite(replay, "Synthetic replay", 403);
    await replay.close();
    clearSourceThrottle();
    await login(owner, ownerEmail, initialPassword);
    const ownerSession = await currentSession(owner);
    expect(ownerSession.role).toBe("DOCTOR_OWNER");
    expect(ownerSession.operational_manager).toBe(false);

    await ownerContext.setOffline(true);
    try {
      await expect(owner.getByText("Your session could not be verified. Reconnect or try again.", { exact: true })).toBeVisible();
      await expect(owner.getByRole("heading", { name: "Workspace", exact: true })).toBeHidden();
    } finally { await ownerContext.setOffline(false); }
    await expect(owner.getByRole("heading", { name: "Workspace", exact: true })).toBeVisible();
    await sameAccountReplacement(owner, ownerSession);
    clearSourceThrottle(); // Isolate the delegation journey from the additional replacement login.

    const expired = await createReceptionist(owner, expiredEmail);
    const expiredPage = await receptionistContext.newPage();
    await openProof(expiredPage, fixture("expired-invite", ownerSession.organization_id, ownerSession.id, expired.id, expiredEmail), "/auth/invite-accept");
    await invite(expiredPage, "Synthetic expired invitation", 403);
    await expiredPage.close();

    const receptionist = await createReceptionist(owner, receptionistEmail);
    await staffRequest(owner, `/api/staff/receptionists/${receptionist.id}/invite`, "POST", { body: revisions(receptionist) });
    const reception = await receptionistContext.newPage();
    await openProof(reception, deliver(ownerSession.organization_id, receptionistEmail, "invite"), "/auth/invite-accept");
    await invite(reception, "Synthetic U-01 Receptionist", 200);
    await reception.getByRole("link", { name: "Back to sign in" }).click();
    await login(reception, receptionistEmail, initialPassword);
    expect((await currentSession(reception)).operational_manager).toBe(false);
    await narrowNavigation(reception);
    await reception.getByRole("link", { name: "Open day reconciliation" }).click();
    const serviceDate = reception.getByLabel("Service date", { exact: true });
    await expect(serviceDate).toBeVisible();
    await serviceDate.fill("2026-10-23");
    await expect(serviceDate).toHaveValue("2026-10-23");
    await delegation(owner, reception, receptionist.id);

    clearSourceThrottle();
    const priorOwner = await oldCookie(owner);
    await recoveryRequest(publicPage, "wave5-missing@example.invalid");
    await recoveryRequest(publicPage, ownerEmail);
    const reset = await unsupported.newPage();
    await openProof(reset, deliver(ownerSession.organization_id, ownerEmail, "reset"), "/auth/reset");
    await fillCredential(reset.getByLabel("New password", { exact: true }), changedPassword);
    await switchProofLocale(reset, "ar");
    await switchProofLocale(reset, "en");
    expect(await reset.getByLabel("New password", { exact: true }).evaluate((input, expected) => (input as HTMLInputElement).value === expected, changedPassword)).toBe(true);
    await submit(reset, reset.getByRole("button", { name: "Reset password", exact: true }), "/api/auth/reset-complete", 200);
    await expect(reset.getByText("Password reset confirmed. Sign in with your new password.", { exact: true })).toBeVisible();
    await deniedOldCookie(priorOwner);
    await focusAndDeny(owner);
    await login(owner, ownerEmail, changedPassword);
    expect((await currentSession(owner)).role).toBe("DOCTOR_OWNER");
  } finally {
    await Promise.all([unsupported.close(), ownerContext.close(), receptionistContext.close(), noScript.close()]);
  }
});
