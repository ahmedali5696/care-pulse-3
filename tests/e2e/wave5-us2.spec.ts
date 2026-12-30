import { execFileSync } from "node:child_process";
import { randomBytes, randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Page, type Request as PlaywrightRequest, type Response as PlaywrightResponse, type Route } from "@playwright/test";
import type { ReadPatient } from "../../apps/web/components/patients/patient-model";
import { holdMutationDispatch, persistedHistoryReturn } from "./session-continuity";
import { captureNativeMatrix } from "./native-evidence";

const origin = "http://127.0.0.1:3000";
const repository = resolve(__dirname, "../..");
const ownerEmail = "wave5-us2-owner@example.invalid";
const staffEmail = "wave5-us2-receptionist@example.invalid";
const sharedPhone = "01012345678";
const firstName = "Synthetic Family One";
const secondName = "Synthetic Family Two";

// Keep failure checkpoints useful after browser teardown without logging request data.
async function observeAwait<T>(stage: string, run: () => Promise<T>): Promise<T> {
  const started = performance.now();
  console.log("US2_AWAIT begin " + stage);
  const completed = await run();
  console.log("US2_AWAIT end " + stage + " ms=" + Math.round(performance.now() - started));
  return completed;
}

function disposableProject() {
  const project = process.env.CP_CI_PROJECT ?? "";
  if (process.env.CI !== "true" || !/^carepulse-ci-[0-9]+-[0-9]+$/.test(project) ||
      process.env.COMPOSE_PROJECT_NAME !== project) throw new Error("U-02 requires disposable Compose CI");
  return project;
}

function compose(profile: "test" | "sender", args: string[]) {
  try {
    return execFileSync("docker", ["compose", "-p", disposableProject(), "--profile", profile, "run", "--rm", "--no-deps", "-T", ...args], {
      cwd: repository, encoding: "utf8", timeout: 30_000, maxBuffer: 64 * 1024,
      stdio: ["ignore", "pipe", "pipe"],
    }).trim();
  } catch { throw new Error("Disposable U-02 fixture process failed"); }
}

function clearSourceThrottle() {
  const migration = process.env.CP_MIGRATION_SECRET_FILE;
  const config = process.env.CP_WAVE5_COMPOSE_CONFIG_PATH;
  if (!migration || !config) throw new Error("Missing private U-02 fixture inputs");
  const reset = compose("test", ["-e", "CI=true", "-e", "CP_CI_PROJECT=" + disposableProject(),
    "-e", "COMPOSE_PROJECT_NAME=" + disposableProject(), "-e", "CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json",
    "-v", migration + ":/run/secrets/migration_password:ro", "-v", config + ":/tmp/foundation-compose.json:ro",
    "test", "python", "tests/e2e/wave5-us1-fixture.py", "clear-source"]);
  if (reset !== "SOURCE_RESET") throw new Error("Synthetic source isolation unavailable");
}

type Session = { id: string; organization_id: string; role: string; operational_manager: boolean; revision: number; session_marker: string };
type Staff = { id: string; revision: number; security_revision: number; operational_manager: boolean };
type Envelope<T> = { data: T; revision: number };

async function request<T>(page: Page, path: string, method: "GET" | "POST" | "PATCH" = "GET", body?: object, expected = 200): Promise<Envelope<T>> {
  const reply = await observeAwait("bff-request", () => page.evaluate(async ({ path, method, body, key }) => {
    const headers: Record<string, string> = { "X-Requested-With": "XMLHttpRequest" };
    const route = new URL(path, location.origin).pathname;
    if ((route === "/api/queue" || route.startsWith("/api/queue/")) ||
        (route === "/api/patients" && ["GET", "POST"].includes(method)) ||
        (/^\/api\/patients\/[^/]+$/.test(route) && ["GET", "PATCH"].includes(method)) ||
        (/^\/api\/patients\/[^/]+\/(archive|unarchive)$/.test(route) && method === "POST") ||
        (route === "/api/appointments" && ["GET", "POST"].includes(method)) ||
        (method === "GET" && (/^\/api\/(appointments|visits)\/[^/]+$/.test(route) || ["/api/settings/pricing", "/api/slots"].includes(route))) ||
        (method === "PATCH" && /^\/api\/visits\/[^/]+$/.test(route)) ||
        (method === "POST" && /^\/api\/visits\/[^/]+\/(complete|cancel-exceptional|extend-followup)$/.test(route))) {
      const session = await fetch("/api/session", { cache: "no-store" });
      if (session.status !== 200) throw new Error("Synthetic session discovery failed");
      const marker = (await session.json()).data.session_marker;
      if (typeof marker !== "string" || !/^[0-9a-f]{64}$/.test(marker)) throw new Error("Invalid session projection");
      headers["X-CarePulse-Expected-Session"] = marker;
    }
    if (body) headers["Content-Type"] = "application/json";
    if (method !== "GET") headers["Idempotency-Key"] = key;
    const response = await fetch(path, { method, headers, credentials: "same-origin", cache: "no-store",
      ...(body ? { body: JSON.stringify(body) } : {}) });
    return { status: response.status, payload: await response.json() };
  }, { path, method, body, key: randomUUID() }));
  expect(reply.status).toBe(expected);
  return reply.payload as Envelope<T>;
}

async function activate(page: Page, link: string, email: string, password: string) {
  // Delivery material stays in memory; no proof-bearing navigation or assertion output.
  try {
    const url = new URL(link);
    if (url.origin !== origin || url.pathname !== "/auth/invite-accept" || url.search || !url.hash) throw new Error();
    const params = new URLSearchParams(url.hash.slice(1));
    const intent = { organization_id: params.get("organization_id"), invitation_id: params.get("proof_reference"),
      proof: params.get("proof"), name: "Synthetic U-02 staff", password };
    if (!intent.organization_id || !intent.invitation_id || !intent.proof) throw new Error();
    await page.goto("/auth/login");
    await request(page, "/api/auth/invite-accept", "POST", intent);
    await request(page, "/api/auth/login", "POST", { email, password });
    await page.goto("/patients");
    await expect(page.getByRole("heading", { name: "Patient directory" })).toBeVisible();
  } catch { throw new Error("Synthetic U-02 activation/login failed"); }
}

async function inviteReceptionist(owner: Page, reception: Page, password: string) {
  const session = (await request<Session>(owner, "/api/session")).data;
  const { data: staff } = await request<Staff>(owner, "/api/staff/receptionists", "POST",
    { email: staffEmail, name: "Synthetic U-02 Receptionist", reason: "Synthetic U-02 acceptance" }, 201);
  await request(owner, "/api/staff/receptionists/" + staff.id + "/invite", "POST", {
    reason: "Synthetic U-02 acceptance", expected_revision: staff.revision, expected_security_revision: staff.security_revision,
  });
  if (!/^[0-9a-f-]{36}$/i.test(session.organization_id) ||
      compose("sender", ["sender", "--organization-id", session.organization_id]) !== "SENT") {
    throw new Error("Synthetic Receptionist delivery unavailable");
  }
  const link = compose("test", ["test", "python", "tests/e2e/extract_mailpit_invitation.py", "--recipient", staffEmail, "--kind", "invite"]);
  clearSourceThrottle();
  await activate(reception, link, staffEmail, password);
  const actor = (await request<Session>(reception, "/api/session")).data;
  expect(actor.role).toBe("RECEPTIONIST");
  expect(actor.operational_manager).toBe(false);
  return staff.id;
}

async function registrationForm(page: Page, name: string, evidence: "declared" | "birth") {
  await page.getByRole("button", { name: "Register patient", exact: true }).click();
  const form = page.locator("form").filter({ has: page.getByRole("heading", { name: "Patient registration" }) });
  const [first, second, third] = name.split(" ");
  await form.getByLabel("First name", { exact: true }).fill(first);
  await form.getByLabel("Second name", { exact: true }).fill(second);
  await form.getByLabel("Third name", { exact: true }).fill(third);
  await form.getByLabel("Entered phone (optional)", { exact: true }).fill(sharedPhone);
  if (evidence === "declared") {
    await form.getByLabel("Use declared age").check();
    await form.getByLabel("Declared age (years)").fill("31");
    await form.getByLabel("Age reference date").fill("2026-01-01");
  } else {
    await form.getByLabel("Date of birth", { exact: true }).fill("1990-01-01");
  }
  return form;
}

async function registerPatient(page: Page, name: string, evidence: "declared" | "birth") {
  const form = await registrationForm(page, name, evidence);
  const firstField = form.getByLabel("First name", { exact: true });
  await firstField.fill("");
  await form.getByRole("button", { name: "Register patient", exact: true }).click();
  await expect(firstField).toBeFocused();
  await expect(firstField).toHaveAttribute("aria-invalid", "true");
  await expect(firstField).toHaveAccessibleDescription(/Complete this required field/);
  await firstField.fill(name.split(" ")[0]);
  const phoneField = form.getByLabel("Entered phone (optional)", { exact: true });
  await expect(phoneField).not.toHaveAttribute("required", "");
  await expect(phoneField).toHaveAttribute("dir", "ltr");
  if (evidence === "birth") {
    const birth = form.getByLabel("Date of birth", { exact: true });
    await birth.fill("2999-01-01");
    await form.getByRole("button", { name: "Register patient", exact: true }).click();
    await expect(birth).toBeFocused();
    await expect(birth).toHaveAccessibleDescription(/Enter a date that is not in the future/);
    await birth.fill("1990-01-01");
    const declared = form.getByLabel("Declared age (years)", { exact: true });
    const reference = form.getByLabel("Age reference date", { exact: true });
    await form.getByLabel("Use declared age").check();
    await expect(birth).toHaveCount(0);
    await declared.fill("31");
    await reference.fill("2026-01-01");
    await form.getByLabel("Use date of birth").check();
    await expect(birth).toHaveValue("1990-01-01");
    await expect(declared).toHaveCount(0);
    await expect(reference).toHaveCount(0);
    await form.getByLabel("Use declared age").check();
    await expect(declared).toHaveValue("31");
    await expect(reference).toHaveValue("2026-01-01");
    await form.getByLabel("Use date of birth").check();
    await expect(birth).toHaveValue("1990-01-01");
  }
  const [response] = await Promise.all([
    observeAwait("register-response", () => page.waitForResponse(reply => new URL(reply.url()).pathname === "/api/patients" && reply.request().method() === "POST")),
    form.getByRole("button", { name: "Register patient", exact: true }).click(),
  ]);
  expect(response.status()).toBe(201);
  const { data: patient } = await response.json() as Envelope<ReadPatient>;
  if (evidence === "birth") {
    const chosen = { date_of_birth: "1990-01-01", declared_age: null, age_reference_date: null };
    expect(response.request().postDataJSON()).toMatchObject(chosen);
    expect(patient).toMatchObject(chosen);
  }
  await expect(page.getByText("Patient registered: " + name, { exact: true })).toBeVisible();
  return patient;
}

async function assertPrivateState(page: Page, protectedValues: string[]) {
  expect(await observeAwait("browser-privacy-read", () => page.evaluate(async values => {
    const variants = values.flatMap(value => [value, encodeURIComponent(value), new URLSearchParams({ q: value }).toString().slice(2)]);
    const clean = (content: string) => variants.every(value => !content.includes(value));
    if (!clean(JSON.stringify(history.state) + location.href + JSON.stringify(localStorage) + JSON.stringify(sessionStorage))) return false;
    for (const key of await caches.keys()) {
      if (!clean(key)) return false;
      const cache = await caches.open(key);
      for (const request of await cache.keys()) {
        const response = await cache.match(request);
        if (!clean(request.url + JSON.stringify(Array.from(request.headers)))) return false;
        if (!response || !clean(JSON.stringify(Array.from(response.headers)) + await response.text())) return false;
      }
    }
    return true;
  }, protectedValues))).toBe(true);
}

async function lostRegistrationAcrossHistory(page: Page) {
  await page.getByRole("link", { name: "CarePulse", exact: true }).click();
  await expect(page).toHaveURL(origin + "/");
  await page.getByRole("link", { name: "Open day reconciliation", exact: true }).click();
  await expect(page).toHaveURL(origin + "/reconciliation");
  await page.getByRole("navigation", { name: "Clinic navigation" }).getByRole("link", { name: "Patients", exact: true }).click();
  await expect(page).toHaveURL(origin + "/patients");
  const form = await registrationForm(page, firstName, "declared");
  await form.getByLabel("Use date of birth").check();
  await form.getByLabel("Date of birth", { exact: true }).fill("1990-01-01");
  await form.getByLabel("Use declared age").check();
  await expect(form.getByLabel("Declared age (years)", { exact: true })).toHaveValue("31");
  await expect(form.getByLabel("Age reference date", { exact: true })).toHaveValue("2026-01-01");
  await expect(form.getByLabel("Date of birth", { exact: true })).toHaveCount(0);
  const path = origin + "/api/patients";
  let original: { body: string | null; key: string; marker: string; patient: ReadPatient } | undefined;
  let replayMatched = false;
  await page.route(path, async route => {
    if (route.request().method() !== "POST") return route.continue();
    const request = route.request();
    const key = await request.headerValue("Idempotency-Key");
    const marker = await request.headerValue("X-CarePulse-Expected-Session");
    const response = await observeAwait("registration-transport", () => route.fetch());
    if (response.status() !== 201 || !key || !marker) { await route.fulfill({ response }); return; }
    expect(response.headers()["cache-control"]).toContain("no-store");
    const { data: patient } = await response.json() as Envelope<ReadPatient>;
    if (!original) {
      original = { body: request.postData(), key, marker, patient };
      await route.abort();
    } else {
      replayMatched = original.body === request.postData() && original.key === key && original.marker === marker && original.patient.id === patient.id;
      await route.fulfill({ response });
    }
  });
  try {
    await form.getByRole("button", { name: "Register patient", exact: true }).click();
    await expect(page.getByRole("button", { name: "Reconcile original registration" })).toBeVisible();
    await expect(form.getByRole("button", { name: "Cancel registration" })).toHaveCount(0);
    await expect(form.getByLabel("First name", { exact: true })).toBeDisabled();
    await expect(page.getByLabel("Search by phone", { exact: true })).toBeDisabled();
    const brand = page.getByRole("link", { name: "CarePulse", exact: true });
    await brand.focus();
    await page.keyboard.press("Enter");
    const recovery = page.getByRole("region", { name: "Unresolved clinic request" });
    await expect(recovery).toBeFocused();
    await expect(page).toHaveURL(origin + "/patients");
    await page.getByRole("button", { name: "العربية", exact: true }).click();
    await expect(page.locator("html")).toHaveAttribute("lang", "en");
    for (const [direction, destination] of [["back", "/reconciliation"], ["back", "/"], ["forward", "/reconciliation"], ["forward", "/patients"]] as const) {
      if (direction === "back") await observeAwait("registration-history-back", () => page.goBack());
      else await observeAwait("registration-history-forward", () => page.goForward());
      await expect(page).toHaveURL(origin + destination);
      await expect(recovery.getByRole("button", { name: "Check original request" })).toBeVisible();
      if (!original) throw new Error("Original committed registration unavailable");
      await assertPrivateState(page, [original.marker, original.key, firstName, JSON.stringify(original.patient.name_parts), sharedPhone]);
    }
    await recovery.getByRole("button", { name: "Check original request" }).focus();
    await page.keyboard.press("Enter");
    await expect(recovery.getByText("The original request has a verified result.")).toBeVisible();
    expect(replayMatched).toBe(true);
    if (!original) throw new Error("Original committed registration unavailable");
    expect(JSON.parse(original.body ?? "{}")).toMatchObject({ date_of_birth: null, declared_age: "31", age_reference_date: "2026-01-01" });
    expect(original.patient).toMatchObject({ date_of_birth: null, age_reference_date: "2026-01-01" });
    await assertPrivateState(page, [original.marker, original.key, firstName, JSON.stringify(original.patient.name_parts), sharedPhone]);
    await recovery.getByRole("button", { name: "Review complete — continue" }).click();
    await expect(recovery).toHaveCount(0);
    await brand.click();
    await expect(page).toHaveURL(origin + "/");
    await page.getByRole("link", { name: "Open patient directory" }).click();
    await expect(page).toHaveURL(origin + "/patients");
    const patients = (await request<{ items: ReadPatient[] }>(page, "/api/patients?phone=" + sharedPhone)).data.items;
    expect(patients.map(patient => patient.id)).toEqual([original.patient.id]);
    return original.patient;
  } finally { await page.unroute(path); }
}

async function replacementBeforeRegistration(page: Page, password: string) {
  await page.goto("/patients");
  const original = (await request<Session>(page, "/api/session")).data;
  const family = await familySearch(page);
  expect(family.length).toBeGreaterThan(0);
  const row = choosePatient(page, family[0]);
  const form = await registrationForm(page, "Synthetic Replacement Denied", "birth");
  const gate = await holdMutationDispatch(page, "/api/patients");
  try {
    await form.getByRole("button", { name: "Register patient", exact: true }).click();
    await observeAwait("replacement-dispatch-held", () => gate.wait());
    await expect(row).toHaveAttribute("aria-disabled", "true");
    await row.focus();
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(origin + "/patients");
    await expect(page.getByRole("region", { name: "Unresolved clinic request" })).toBeFocused();
    await page.getByRole("navigation", { name: "Clinic navigation" }).getByRole("link", { name: "Appointments", exact: true }).click();
    await expect(page).toHaveURL(origin + "/patients");
    await expect(form.getByRole("button", { name: "Cancel registration" })).toBeDisabled();
    clearSourceThrottle();
    await request(page, "/api/auth/login", "POST", { email: ownerEmail, password });
    const replacement = (await request<Session>(page, "/api/session")).data;
    expect(replacement.id === original.id && replacement.organization_id === original.organization_id &&
      replacement.revision === original.revision && replacement.session_marker !== original.session_marker).toBe(true);
    const denial = observeAwait("replacement-denial-response", () => page.waitForResponse(reply => new URL(reply.url()).pathname === "/api/patients" && reply.request().method() === "POST"));
    await gate.release();
    const response = await denial;
    expect(response.status()).toBe(401);
    expect((await response.request().headerValue("X-CarePulse-Expected-Session")) === original.session_marker).toBe(true);
    await expect(page.getByRole("heading", { name: "Sign in to your clinic" })).toBeVisible();
    await page.goto("/patients");
    const current = (await request<{ items: ReadPatient[] }>(page, "/api/patients?phone=" + sharedPhone)).data;
    expect(current.items.some(patient => patient.name_parts.join(" ") === "Synthetic Replacement Denied")).toBe(false);
    await expect(page.getByRole("region", { name: "Unresolved clinic request" })).toHaveCount(0);
  } finally { await gate.release().catch(() => {}); }
}

async function fullDocumentExitClearsRegistration(page: Page) {
  await page.goto("/patients");
  const name = "Synthetic Document Exit";
  const form = await registrationForm(page, name, "birth");
  const path = origin + "/api/patients";
  let committed: ReadPatient | undefined;
  let mutations = 0;
  await page.route(path, async route => {
    if (route.request().method() !== "POST") return route.continue();
    mutations++;
    const response = await observeAwait("document-exit-transport", () => route.fetch());
    if (response.status() !== 201) return route.fulfill({ response });
    committed = (await response.json() as Envelope<ReadPatient>).data;
    await route.abort();
  });
  try {
    await form.getByRole("button", { name: "Register patient", exact: true }).click();
    await expect(page.getByRole("button", { name: "Reconcile original registration" })).toBeVisible();
    await page.unroute(path);
    await observeAwait("document-exit-native-history", () => persistedHistoryReturn(page));
    await expect(page.getByRole("region", { name: "Unresolved clinic request" })).toHaveCount(0);
    await expect(page.getByRole("heading", { name: "Patient registration" })).toHaveCount(0);
    await observeAwait("document-exit-reload", () => page.reload());
    await expect(page.getByRole("button", { name: "Register patient", exact: true })).toBeEnabled();
    await expect(page.getByRole("region", { name: "Unresolved clinic request" })).toHaveCount(0);
    await expect(page.getByRole("heading", { name: "Patient registration" })).toHaveCount(0);
    const current = (await request<{ items: ReadPatient[] }>(page, "/api/patients?phone=" + sharedPhone)).data.items;
    if (!committed) throw new Error("Committed registration unavailable");
    expect(current.filter(patient => patient.name_parts.join(" ") === name).map(patient => patient.id)).toEqual([committed.id]);
    expect(mutations).toBe(1);
  } finally { await page.unroute(path); }
}

async function documentExitRevokedBackDenial(owner: Page, reception: Page, staffId: string, password: string) {
  const control = (await request<Session>(reception, "/api/session")).data;
  expect(control.operational_manager).toBe(true);
  await reception.goto("/patients");
  await reception.goto("/");
  await reception.goBack();
  await expect(reception.getByRole("heading", { name: "Patient directory" })).toBeVisible();
  const retained = (await request<Session>(reception, "/api/session")).data;
  expect(retained.id === control.id && retained.session_marker === control.session_marker,
    "session identity and marker retained").toBe(true);
  await expect(reception.getByRole("button", { name: "Register patient", exact: true })).toBeEnabled();
  await reception.goto("/patients");
  await reception.goto("/");
  const path = "/api/staff/receptionists/" + staffId;
  const { data: staff } = await request<Staff>(owner, path);
  await request(owner, path + "/permissions", "PATCH", {
    reason: "Synthetic U-02 document-exit revocation", expected_revision: staff.revision,
    expected_security_revision: staff.security_revision, operational_manager: false,
  });
  const denial = await reception.evaluate(async () => {
    const session = await fetch("/api/session", { cache: "no-store" });
    const patients = await fetch("/api/patients?archived=false&limit=25", { cache: "no-store" });
    return [session.status, patients.status];
  });
  expect(denial).toEqual([401, 401]);
  await reception.goBack();
  await expect(reception.getByRole("heading", { name: "Sign in to your clinic" })).toBeVisible();
  await expect(reception.getByRole("region", { name: "Unresolved clinic request" })).toHaveCount(0);
  await expect(reception.getByRole("heading", { name: "Patient registration" })).toHaveCount(0);
  clearSourceThrottle();
  await reception.goto("/auth/login");
  await request(reception, "/api/auth/login", "POST", { email: staffEmail, password });
  const restored = (await request<Session>(reception, "/api/session")).data;
  expect(restored.role).toBe("RECEPTIONIST");
  expect(restored.operational_manager).toBe(false);
  await reception.goto("/patients");
  await expect(reception.getByRole("heading", { name: "Patient directory" })).toBeVisible();
}

// Retain the actual completed fetch until the test orders a subsequent UI/session transition.
type ResponseGate = { patient?: ReadPatient; status?: number; release: () => Promise<void> };
type ResponseGateWindow = Window & { __patientResponseGate?: ResponseGate };

async function holdPatientResponse(page: Page, path: string, method: "POST" | "PATCH") {
  await page.evaluate(({ path, method }) => {
    const host = window as ResponseGateWindow;
    if (host.__patientResponseGate) throw new Error("Patient response gate already installed");
    const nativeFetch = window.fetch;
    const { promise, resolve } = Promise.withResolvers<void>();
    const delivered = Promise.withResolvers<void>();
    const gate: ResponseGate = { release: async () => {
      window.fetch = nativeFetch;
      delete host.__patientResponseGate;
      resolve();
      if (gate.status !== undefined) await delivered.promise;
    } };
    host.__patientResponseGate = gate;
    window.fetch = async (input, init) => {
      const url = new URL(input instanceof Request ? input.url : String(input), location.origin);
      if (url.pathname !== path || init?.method !== method) return nativeFetch.call(window, input, init);
      window.fetch = nativeFetch;
      const response = await nativeFetch.call(window, input, init);
      if (response.ok) gate.patient = (await response.clone().json() as Envelope<ReadPatient>).data;
      gate.status = response.status;
      await promise;
      delivered.resolve();
      return response;
    };
  }, { path, method });
  return {
    committed: async (status: number) => {
      await observeAwait("patient-response-committed", () => page.waitForFunction(() => (window as ResponseGateWindow).__patientResponseGate?.status !== undefined));
      const witness = await page.evaluate(() => {
        const gate = (window as ResponseGateWindow).__patientResponseGate;
        return { status: gate?.status, patient: gate?.patient };
      });
      expect(witness.status).toBe(status);
      if (!witness.patient) throw new Error("Missing committed patient witness");
      return witness.patient;
    },
    release: async () => {
      expect(await observeAwait("patient-response-release", () => page.evaluate(async () => {
        const gate = (window as ResponseGateWindow).__patientResponseGate;
        if (!gate) return false;
        await gate.release();
        return true;
      }))).toBe(true);
    },
  };
}

async function lateRegistrationAfterReplacement(page: Page, password: string) {
  const original = (await request<Session>(page, "/api/session")).data;
  const name = "Synthetic Late Replacement";
  const form = await registrationForm(page, name, "birth");
  const gate = await holdPatientResponse(page, "/api/patients", "POST");
  let committed: ReadPatient;
  let originalKey: string;
  try {
    const [sent] = await Promise.all([
      observeAwait("late-replacement-request", () => page.waitForRequest(outgoing => new URL(outgoing.url()).pathname === "/api/patients" && outgoing.method() === "POST")),
      form.getByRole("button", { name: "Register patient", exact: true }).click(),
    ]);
    const key = await sent.headerValue("Idempotency-Key");
    if (!key) throw new Error("Original registration key unavailable");
    originalKey = key;
    expect((await sent.headerValue("X-CarePulse-Expected-Session")) === original.session_marker).toBe(true);
    committed = await gate.committed(201);
    clearSourceThrottle();
    await request(page, "/api/auth/login", "POST", { email: ownerEmail, password });
    const replacement = (await request<Session>(page, "/api/session")).data;
    expect(replacement.id === original.id && replacement.organization_id === original.organization_id &&
      replacement.role === original.role && replacement.operational_manager === original.operational_manager &&
      replacement.revision === original.revision && replacement.session_marker !== original.session_marker).toBe(true);
  } finally { await gate.release(); }
  await expect(page.getByRole("heading", { name: "Sign in to your clinic" })).toBeVisible();
  await expect(page.locator("#clinic-content")).toHaveCount(0);
  await expect(page.getByText("Patient registered: " + name, { exact: true })).toHaveCount(0);
  await assertPrivateState(page, [original.session_marker, originalKey, name, JSON.stringify(committed.name_parts)]);
  await page.goto("/patients");
  await expect(page.getByRole("heading", { name: "Patient directory" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Unresolved clinic request" })).toHaveCount(0);
  const current = (await request<{ items: ReadPatient[] }>(page, "/api/patients?phone=" + sharedPhone)).data.items;
  expect(current.filter(patient => patient.name_parts.join(" ") === name).map(patient => patient.id)).toEqual([committed.id]);
  await assertPrivateState(page, [original.session_marker, originalKey, name, JSON.stringify(committed.name_parts)]);
}

async function lateRegistrationAfterFailedLogout(page: Page, observer: Page) {
  await page.goto("/patients");
  const original = (await request<Session>(page, "/api/session")).data;
  const name = "Synthetic Late Logout";
  const form = await registrationForm(page, name, "birth");
  const gate = await holdPatientResponse(page, "/api/patients", "POST");
  let committed: ReadPatient;
  let originalKey: string;
  let logoutStatus: number | undefined;
  await page.route(origin + "/api/auth/logout", async route => {
    const response = await observeAwait("logout-transport", () => route.fetch());
    logoutStatus = response.status();
    await route.abort();
  });
  try {
    const [sent] = await Promise.all([
      observeAwait("late-logout-request", () => page.waitForRequest(outgoing => new URL(outgoing.url()).pathname === "/api/patients" && outgoing.method() === "POST")),
      form.getByRole("button", { name: "Register patient", exact: true }).click(),
    ]);
    const key = await sent.headerValue("Idempotency-Key");
    if (!key) throw new Error("Original registration key unavailable");
    originalKey = key;
    expect((await sent.headerValue("X-CarePulse-Expected-Session")) === original.session_marker).toBe(true);
    committed = await gate.committed(201);
    await page.getByRole("button", { name: "Sign out", exact: true }).click();
    await expect(page.getByRole("main").getByRole("alert")).toHaveText("Sign-out could not be confirmed. Try again.");
    expect(logoutStatus).toBe(200);
  } finally {
    await gate.release();
    await page.unroute(origin + "/api/auth/logout");
  }
  await expect(page.getByRole("main").getByRole("alert")).toHaveText("Sign-out could not be confirmed. Try again.");
  await expect(page.locator("#clinic-content")).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Unresolved clinic request" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Patient registration" })).toHaveCount(0);
  await expect(page.getByText("Patient registered: " + name, { exact: true })).toHaveCount(0);
  expect(await page.evaluate(() => !document.activeElement?.closest("#clinic-content"))).toBe(true);
  await assertPrivateState(page, [original.session_marker, originalKey, name, JSON.stringify(committed.name_parts), sharedPhone]);
  await request(page, "/api/session", "GET", undefined, 401);
  const current = (await request<{ items: ReadPatient[] }>(observer, "/api/patients?phone=" + sharedPhone)).data.items;
  expect(current.filter(patient => patient.name_parts.join(" ") === name).map(patient => patient.id)).toEqual([committed.id]);
}

async function familySearch(page: Page, archived = false) {
  await page.getByLabel("Search by phone", { exact: true }).fill(sharedPhone);
  await page.getByRole("combobox", { name: "Record status", exact: true }).selectOption(String(archived));
  const [response] = await Promise.all([
    observeAwait("family-search-response", () => page.waitForResponse(reply => new URL(reply.url()).pathname === "/api/patients" && reply.request().method() === "GET" &&
      new URL(reply.url()).searchParams.get("phone") === sharedPhone &&
      new URL(reply.url()).searchParams.get("archived") === String(archived))),
    page.getByRole("button", { name: "Search", exact: true }).click(),
  ]);
  expect(response.status()).toBe(200);
  const payload = await response.json() as Envelope<{ items: ReadPatient[] }>;
  return payload.data.items;
}

function choosePatient(page: Page, patient: ReadPatient) {
  return page.getByRole("link", { name: "Open patient " + patient.name_parts.join(" ") + ", record " + patient.id, exact: true });
}

function patientMessages(locale: "en" | "ar") {
  return JSON.parse(readFileSync(resolve(repository, "apps/web/i18n/messages", locale + ".json"), "utf8")) as Record<"patientRegistry" | "patientHistory" | "patientForm" | "patientLifecycle" | "patientDetail", Record<string, string>>;
}

async function emptyDirectoryProof(page: Page) {
  const actor = (await request<Session>(page, "/api/session")).data;
  expect(actor.role === "DOCTOR_OWNER" || (actor.role === "RECEPTIONIST" && !actor.operational_manager)).toBe(true);
  const role = actor.role === "DOCTOR_OWNER" ? "owner" : "receptionist";
  for (const archived of [false, true]) {
    const current = await request<{ items: ReadPatient[]; next_cursor: string | null }>(page, "/api/patients?archived=" + archived);
    expect(current.data.items.length === 0 && current.data.next_cursor === null).toBe(true);
  }
  for (const locale of ["en", "ar"] as const) {
    await switchPatientLocale(page, locale);
    await emptyDirectoryLocale(page, { locale, role });
  }
  await switchPatientLocale(page, "en");
}

async function emptyDirectoryLocale(page: Page, proof: { locale: "en" | "ar"; role: string }) {
  const { patientRegistry: labels, patientForm: formLabels } = patientMessages(proof.locale);
  const results = page.getByRole("region", { name: labels.results, exact: true });
  await expect(results.getByRole("status")).toHaveText(labels.emptyDirectory);
  await expect(page.getByLabel(labels.searchName, { exact: true })).toHaveValue("");
  await expect(page.getByLabel(labels.searchPhone, { exact: true })).toHaveValue("");
  await expect(page.getByRole("combobox", { name: labels.recordStatus, exact: true })).toHaveValue("false");
  await expect(results.getByRole("button", { name: labels.clearFilters, exact: true })).toHaveCount(0);
  const register = results.getByRole("button", { name: labels.registerFirst, exact: true });
  await register.focus();
  await captureNativeMatrix(page, "empty-directory-" + proof.role);
  await page.keyboard.press("Enter");
  const registration = page.getByRole("region", { name: labels.register, exact: true });
  await expect(registration).toBeFocused();
  await expect(registration.getByRole("heading", { name: formLabels.createTitle, exact: true })).toBeVisible();
  for (const field of ["preliminary_medical_history", "chronic_illnesses", "drug_allergies", "food_allergies", "prior_examination_notes", "preliminary_test_information"]) {
    await expect(registration.getByRole("textbox", { name: formLabels[field], exact: true })).toBeEditable();
  }
  await registration.getByRole("textbox", { name: formLabels.preliminary_test_information, exact: true }).focus();
  await page.keyboard.press("Tab");
  await expect(registration.getByRole("button", { name: formLabels.register, exact: true })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(registration.getByRole("button", { name: formLabels.cancel, exact: true })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(registration).toHaveCount(0);
  await expect(register).toBeFocused();
}

async function switchPatientLocale(page: Page, locale: "en" | "ar") {
  if (await page.locator("html").getAttribute("lang") !== locale) {
    await page.locator(`.locale-switcher button[lang="${locale}"]`).click();
  }
  await expect(page.locator("html")).toHaveAttribute("lang", locale);
  await expect(page.locator(".locale-switcher")).toHaveAttribute("aria-busy", "false");
}

async function registryPaginationProof(page: Page) {
  const name = "Synthetic Paging";
  for (let index = 0; index < 26; index++) {
    await request<ReadPatient>(page, "/api/patients", "POST", {
      name_parts: ["Synthetic", "Paging", String(index)], date_of_birth: "1990-01-01",
    }, 201);
  }
  await page.goto("/patients");
  for (const locale of ["en", "ar"] as const) {
    await switchPatientLocale(page, locale);
    await page.goto("/patients");
    const labels = patientMessages(locale).patientRegistry;
    const region = page.getByRole("region", { name: labels.results, exact: true });
    const rows = region.getByRole("listitem");
    const status = region.getByRole("status");
    const previous = region.getByRole("button", { name: labels.previousPage, exact: true });
    const next = region.getByRole("button", { name: labels.nextPage, exact: true });
    const pageCount = (count: number) => labels.pageCount.replace("{count, number}", new Intl.NumberFormat(locale).format(count));
    await expect(status).toContainText(labels.choosePatient);
    await page.evaluate(() => document.fonts.ready.then(() => true));
    const controls = [page.getByLabel(labels.searchName, { exact: true }), page.getByLabel(labels.searchPhone, { exact: true }),
      page.getByRole("combobox", { name: labels.recordStatus, exact: true }), page.getByRole("button", { name: labels.search, exact: true })];
    const bounds = await Promise.all(controls.map(control => control.evaluate(element => {
      const { width, height } = element.getBoundingClientRect();
      return { width, height };
    })));
    expect(bounds.every(box => box.width >= 44 && box.height >= 44)).toBe(true);
    expect(Math.max(...bounds.map(box => box.height)) - Math.min(...bounds.map(box => box.height))).toBeLessThanOrEqual(1);
    await page.getByLabel(labels.searchName, { exact: true }).fill(name);
    const pageRead = (url: URL) => url.pathname === "/api/patients" && url.searchParams.get("name") === name;
    const paginationRead = (request: PlaywrightRequest) => {
      const url = new URL(request.url());
      return request.method() === "GET" && url.origin === origin && pageRead(url);
    };
    let abortHandlerCount = 0;
    let handlerCount = 0;
    let routeRegistered = false;
    let gateReleased = false;
    let gateEnteredBeforeRelease = false;
    let responseBeforeRelease = false;
    const cursorRequests: PlaywrightRequest[] = [];
    const firstResponses: PlaywrightResponse[] = [];
    const cursorResponses: PlaywrightResponse[] = [];
    const finishedReads = new Set<PlaywrightRequest>();
    let handledRequest: PlaywrightRequest | null = null;
    const observeRequest = (request: PlaywrightRequest) => {
      if (paginationRead(request) && new URL(request.url()).searchParams.has("cursor")) cursorRequests.push(request);
    };
    const observeResponse = (response: PlaywrightResponse) => {
      if (!paginationRead(response.request())) return;
      if (new URL(response.url()).searchParams.has("cursor")) {
        cursorResponses.push(response);
        if (!gateReleased) responseBeforeRelease = true;
      } else firstResponses.push(response);
    };
    const observeFinished = (request: PlaywrightRequest) => {
      if (paginationRead(request)) finishedReads.add(request);
    };
    page.on("request", observeRequest);
    page.on("response", observeResponse);
    page.on("requestfinished", observeFinished);
    let requestedCursor: string | null = null;
    let first: (string | null)[] = [];
    let selectedHref: string | null = null;
    try {
      await page.route(pageRead, route => {
        abortHandlerCount++;
        return route.abort();
      }, { times: 1 });
      await page.getByRole("button", { name: labels.search, exact: true }).click();
      await expect(status).toHaveText(labels.unavailable);
      const retry = region.getByRole("button", { name: labels.retry, exact: true });
      await retry.focus();
      await page.keyboard.press("Enter");
      await expect(region.getByRole("heading", { name: labels.results, exact: true })).toBeFocused();
      await expect(rows).toHaveCount(25);
      await expect(status).toContainText(labels.choosePatient);
      await expect(status).toContainText(pageCount(25));
      first = await rows.getByRole("link").evaluateAll(links => links.map(link => link.getAttribute("href")));
      await expect(previous).toBeDisabled();
      await previous.focus();
      await page.keyboard.press("Tab");
      await expect(next).toBeFocused();
      expect(firstResponses).toHaveLength(1);
      const firstCursor = ((await firstResponses[0].json()).data as { next_cursor: string | null }).next_cursor;
      expect(firstCursor).toBeTruthy();
      let release!: () => void;
      const loadingGate = new Promise<void>(resolve => { release = resolve; });
      const cursorRead = (url: URL) => pageRead(url) && url.searchParams.has("cursor");
      const cursorRoute = async (route: Route) => {
        handlerCount++;
        gateEnteredBeforeRelease = !gateReleased;
        handledRequest = route.request();
        requestedCursor = new URL(route.request().url()).searchParams.get("cursor");
        await loadingGate;
        await route.continue();
      };
      // Gate every cursor request, not just the first: a duplicate or replacement
      // request must be counted here instead of rendering page two uncaptured.
      await page.route(cursorRead, cursorRoute);
      routeRegistered = true;
      try {
        await page.keyboard.press("Enter");
        await expect(status).toHaveText(labels.loading);
        await expect(next).toBeFocused();
        await expect(next).toBeDisabled();
        // Loading renders before the fetch is dispatched; only handler entry
        // proves the cursor request is captured, so release after observing it.
        await expect.poll(() => handlerCount, { message: `US2_PAGINATION ${locale} cursor-handler-entered` }).toBe(1);
        expect(requestedCursor).toBe(firstCursor);
      } finally { gateReleased = true; release(); }
      await expect(rows).toHaveCount(1);
      await expect(status).toContainText(pageCount(1));
      await expect(next).toBeFocused();
      await expect(next).toBeDisabled();
      expect(handlerCount).toBe(1);
      expect(cursorRequests).toHaveLength(1);
      expect(requestedCursor).toBe(firstCursor);
      await page.unroute(cursorRead, cursorRoute);
      expect(first).not.toContain(await rows.getByRole("link").getAttribute("href"));
      await page.keyboard.press("Tab");
      await expect(rows.getByRole("link")).toBeFocused();
      selectedHref = await rows.getByRole("link").getAttribute("href");
      expect(selectedHref).toBeTruthy();
    } finally {
      page.off("request", observeRequest);
      page.off("response", observeResponse);
      page.off("requestfinished", observeFinished);
      const observedCursor = cursorRequests.length === 1 ? new URL(cursorRequests[0].url()).searchParams.get("cursor") : null;
      // Project only completed responses, including on an assertion failure.
      const readCompletedPage = async (responses: PlaywrightResponse[]) => {
        if (responses.length !== 1 || !finishedReads.has(responses[0].request())) return null;
        try {
          const body = (await responses[0].json()).data;
          return Array.isArray(body?.items) && (body.next_cursor === null || typeof body.next_cursor === "string") ? body : null;
        } catch { return null; }
      };
      const firstPage = await readCompletedPage(firstResponses);
      const secondPage = await readCompletedPage(cursorResponses);
      const observations = {
        "abort-handler-count": abortHandlerCount,
        "first-response-count": firstResponses.length,
        "first-response-readable": firstPage !== null,
        "route-registered": routeRegistered,
        "request-count": cursorRequests.length,
        "handler-count": handlerCount,
        "cursor-present": Boolean(observedCursor),
        "cursor-matches-first-response": Boolean(observedCursor) && observedCursor === firstPage?.next_cursor,
        "handler-cursor-matches-request": Boolean(requestedCursor) && requestedCursor === observedCursor && handledRequest === cursorRequests[0],
        "gate-released": gateReleased,
        "gate-entered-before-release": gateEnteredBeforeRelease,
        "response-before-release": responseBeforeRelease,
        "response-count": cursorResponses.length,
        "response-ok": cursorResponses.length === 1 && cursorResponses[0].status() === 200,
        "response-item-count": secondPage?.items.length ?? 0,
        "response-terminal": secondPage?.next_cursor === null,
        "response-readable": secondPage !== null,
      };
      for (const [label, observation] of Object.entries(observations)) console.log(`US2_PAGINATION ${locale} ${label}=${observation}`);
    }
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(origin + selectedHref);
    const detail = patientMessages(locale).patientDetail;
    await expect(page.getByRole("heading", { name: detail.title, exact: true })).toBeVisible();
    const [returned] = await Promise.all([
      page.waitForResponse(reply => {
        const url = new URL(reply.url());
        return reply.request().method() === "GET" && url.origin === origin && pageRead(url) &&
          url.searchParams.get("cursor") === requestedCursor && url.searchParams.get("archived") === "false" &&
          url.searchParams.get("limit") === "25" && !url.searchParams.has("phone");
      }),
      page.getByRole("link", { name: detail.back, exact: true }).click(),
    ]);
    expect(returned.status()).toBe(200);
    expect(await returned.headerValue("cache-control")).toContain("no-store");
    await expect(page).toHaveURL(origin + "/patients");
    await expect(page.getByLabel(labels.searchName, { exact: true })).toHaveValue(name);
    await expect(rows).toHaveCount(1);
    await expect(rows.getByRole("link")).toHaveAttribute("href", selectedHref!);
    await expect(rows.getByRole("link")).toBeFocused();
    await assertPrivateState(page, [name, requestedCursor!]);
    await page.keyboard.press("Shift+Tab");
    await expect(next).toBeFocused();
    await page.keyboard.press("Shift+Tab");
    await expect(previous).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(rows).toHaveCount(25);
    await expect(previous).toBeFocused();
    expect(await rows.getByRole("link").evaluateAll(links => links.map(link => link.getAttribute("href")))).toEqual(first);
    await page.getByLabel(labels.searchName, { exact: true }).fill("Synthetic Absent T033");
    await page.getByLabel(labels.searchPhone, { exact: true }).fill(sharedPhone);
    await page.getByRole("combobox", { name: labels.recordStatus, exact: true }).selectOption("true");
    await page.getByRole("button", { name: labels.search, exact: true }).click();
    await expect(status).toHaveText(labels.empty);
    await expect(rows).toHaveCount(0);
    await expect(region.getByRole("button", { name: labels.registerFirst, exact: true })).toHaveCount(0);
    const clear = region.getByRole("button", { name: labels.clearFilters, exact: true });
    await clear.focus();
    await page.keyboard.press("Enter");
    await expect(region.getByRole("heading", { name: labels.results, exact: true })).toBeFocused();
    await expect(page.getByLabel(labels.searchName, { exact: true })).toHaveValue("");
    await expect(page.getByLabel(labels.searchPhone, { exact: true })).toHaveValue("");
    await expect(page.getByRole("combobox", { name: labels.recordStatus, exact: true })).toHaveValue("false");
    await expect(status).toContainText(labels.choosePatient);
    await expect(rows).toHaveCount(25);
    if (locale === "en") {
      await page.getByLabel(labels.searchName, { exact: true }).fill(name);
      await page.getByRole("button", { name: labels.search, exact: true }).click();
      await expect(status).toContainText(labels.choosePatient);
      await expect(rows).toHaveCount(25);
      await rows.getByRole("link").first().click();
      await expect(page.getByRole("heading", { name: detail.title, exact: true })).toBeVisible();
      await page.getByRole("link", { name: "CarePulse", exact: true }).click();
      await expect(page).toHaveURL(origin + "/");
      await page.getByRole("navigation", { name: "Clinic navigation" }).getByRole("link", { name: "Patients", exact: true }).click();
      await expect(page.getByLabel(labels.searchName, { exact: true })).toHaveValue("");
      await expect(page.getByLabel(labels.searchPhone, { exact: true })).toHaveValue("");
      await expect(status).toContainText(labels.choosePatient);
      await expect(previous).toBeDisabled();
      await assertPrivateState(page, [name, requestedCursor!]);
    }
  }
  await switchPatientLocale(page, "en");
}

async function saveEdit(page: Page, id: string, status: number) {
  const [response] = await Promise.all([
    observeAwait("edit-response", () => page.waitForResponse(reply => new URL(reply.url()).pathname === "/api/patients/" + id && reply.request().method() === "PATCH")),
    page.getByRole("button", { name: "Save changes", exact: true }).click(),
  ]);
  expect(response.status()).toBe(status);
  return response;
}

async function loseRevisionResponse(page: Page, path: string, method: "PATCH" | "POST", buttonName: string, notice: string) {
  const detailPath = method === "PATCH" ? path : path.slice(0, path.lastIndexOf("/"));
  const session = (await request<Session>(page, "/api/session")).data;
  const matches = (url: URL) => url.origin === origin && [path, detailPath].includes(url.pathname);
  const revisionField = method === "PATCH" ? "demographic_revision" : "lifecycle_revision";
  const refreshButton = method === "PATCH" ? "Refresh current record" : "Refresh patient status";
  let expectedRevision: number | undefined;
  let matchingMarker = false;
  let refreshLost = false;
  let mutations = 0;
  let committed: ReadPatient | undefined;
  await page.route(matches, async route => {
    const incoming = route.request();
    if (incoming.method() === "GET" && new URL(incoming.url()).pathname === detailPath && committed && !refreshLost) {
      refreshLost = true;
      await route.abort();
      return;
    }
    if (incoming.method() !== method || new URL(incoming.url()).pathname !== path) return route.continue();
    mutations++;
    expectedRevision = incoming.postDataJSON()["expected_" + revisionField];
    matchingMarker = (await incoming.headerValue("X-CarePulse-Expected-Session")) === session.session_marker;
    const response = await observeAwait("revision-transport", () => route.fetch());
    if (response.status() !== 200) { await route.fulfill({ response }); return; }
    committed = (await response.json() as Envelope<ReadPatient>).data;
    await route.abort();
  });
  try {
    await page.getByRole("button", { name: buttonName, exact: true }).click();
    const refresh = page.getByRole("button", { name: refreshButton, exact: true });
    await expect(refresh).toBeEnabled();
    expect(refreshLost).toBe(true);
    await expect(page.getByLabel("Reason", { exact: true })).toBeDisabled();
    const currentUrl = page.url();
    await page.getByRole("link", { name: "Back to patients" }).focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("region", { name: "Unresolved clinic request" })).toBeFocused();
    await expect(page).toHaveURL(currentUrl);
    await refresh.click();
    await expect(page.getByText(notice, { exact: true })).toBeVisible();
    expect(mutations).toBe(1);
    expect(matchingMarker).toBe(true);
    if (!committed) throw new Error("Missing committed revision witness");
    if (expectedRevision === undefined) throw new Error("Missing original revision expectation");
    expect(committed[revisionField]).toBe(expectedRevision + 1);
    return committed;
  } finally { await page.unroute(matches); }
}

async function conflictProof(owner: Page, reception: Page, patient: ReadPatient) {
  const declared = owner.getByLabel("Declared age (years)", { exact: true });
  const reference = owner.getByLabel("Age reference date", { exact: true });
  const birth = owner.getByLabel("Date of birth", { exact: true });
  await owner.getByLabel("Use date of birth").check();
  await birth.fill("1990-01-01");
  await owner.getByLabel("Use declared age").check();
  await expect(declared).toHaveValue(patient.declared_age!);
  await expect(reference).toHaveValue(patient.age_reference_date!);
  await expect(owner.getByRole("button", { name: "Save changes", exact: true })).toBeDisabled();
  await owner.getByRole("textbox", { name: "Drug allergies", exact: true }).fill("Synthetic preserved draft");
  await reception.goto("/patients/" + patient.id);
  await reception.getByRole("textbox", { name: "Food allergies", exact: true }).fill("Synthetic concurrent edit");
  await saveEdit(reception, patient.id, 200);
  const stale = await saveEdit(owner, patient.id, 409);
  expect(stale.request().postDataJSON()).toEqual({ drug_allergies: "Synthetic preserved draft", expected_demographic_revision: patient.demographic_revision });
  await expect(owner.getByRole("textbox", { name: "Drug allergies", exact: true })).toHaveValue("Synthetic preserved draft");
  await expect(owner.getByRole("textbox", { name: "Food allergies", exact: true })).toHaveValue("Synthetic concurrent edit");
  await expect(owner.getByRole("button", { name: "Save changes", exact: true })).toBeDisabled();
  await owner.getByLabel("Use date of birth").check();
  await expect(birth).toHaveValue("");
  await owner.getByLabel("Use declared age").check();
  await expect(declared).toHaveValue(patient.declared_age!);
  await expect(reference).toHaveValue(patient.age_reference_date!);
  const confirmation = owner.getByLabel("I have reviewed the current record and confirm these edits.");
  const save = owner.getByRole("button", { name: "Save changes", exact: true });
  await expect(confirmation).not.toBeChecked();
  await expect(confirmation).toHaveCSS("accent-color", "rgb(8, 122, 119)");
  await confirmation.focus();
  await owner.keyboard.press("Space");
  await expect(confirmation).toBeChecked();
  await expect(save).toBeEnabled();
  await owner.keyboard.press("Space");
  await expect(confirmation).not.toBeChecked();
  await expect(save).toBeDisabled();
  await confirmation.check();
  const committed = await loseRevisionResponse(owner, "/api/patients/" + patient.id, "PATCH", "Save changes",
    "The current record matches your intended changes. No further update was sent.");
  const current = (await request<ReadPatient>(owner, "/api/patients/" + patient.id)).data;
  expect(current.demographic_revision).toBe(committed.demographic_revision);
  expect(current.drug_allergies).toBe("Synthetic preserved draft");
  expect(current.food_allergies).toBe("Synthetic concurrent edit");
}

async function revisionAcrossPatientHistory(page: Page, observer: Page, first: ReadPatient, second: ReadPatient) {
  const path = "/api/patients/" + first.id;
  const before = (await request<ReadPatient>(page, path)).data;
  const session = (await request<Session>(page, "/api/session")).data;
  const intended = "Synthetic history-bound edit";
  const intervening = "Synthetic later authorized edit";
  const recovery = page.getByRole("region", { name: "Unresolved clinic request" });
  const allergies = page.getByRole("textbox", { name: "Drug allergies", exact: true });
  await expect(recovery).toHaveCount(0);
  await expect(allergies).toBeEditable();
  await allergies.fill(intended);
  await expect(allergies).toHaveValue(intended);
  await expect(page.getByRole("button", { name: "Save changes", exact: true })).toBeEnabled();
  const gate = await holdPatientResponse(page, path, "PATCH");
  let committed: ReadPatient;
  try {
    await page.getByRole("button", { name: "Save changes", exact: true }).click();
    committed = await gate.committed(200);
    await expect(page.getByRole("button", { name: "Archive patient", exact: true })).toBeDisabled();
    await expect(page.getByLabel("Reason", { exact: true })).toBeDisabled();
    await page.getByRole("link", { name: "Back to patients" }).focus();
    await page.keyboard.press("Enter");
    await expect(recovery).toBeFocused();
    await expect(page).toHaveURL(origin + "/patients/" + first.id);
    // These history entries were created by actual directory links in the scenario.
    for (const [delta, patient] of [[-2, second], [2, first]] as const) {
      await page.evaluate(step => history.go(step), delta);
      await expect(page).toHaveURL(origin + "/patients/" + patient.id);
      await expect(recovery.getByRole("button", { name: "Check original request" })).toBeVisible();
      await expect(page.getByText("Loading patient…", { exact: true })).toBeVisible();
      await expect(page.getByRole("heading", { name: patient.name_parts.join(" "), exact: true })).toHaveCount(0);
      await expect(page.getByRole("button", { name: "Save changes", exact: true })).toHaveCount(0);
      await assertPrivateState(page, [session.session_marker, intended]);
    }
  } finally { await gate.release(); }
  expect(committed.demographic_revision).toBe(before.demographic_revision + 1);
  expect(committed.drug_allergies).toBe(intended);
  const changed = (await request<ReadPatient>(observer, path, "PATCH", {
    expected_demographic_revision: committed.demographic_revision, drug_allergies: intervening,
  })).data;
  expect(changed.demographic_revision).toBe(committed.demographic_revision + 1);
  const [facts] = await Promise.all([
    observeAwait("current-facts-response", () => page.waitForResponse(reply => new URL(reply.url()).pathname === path && reply.request().method() === "GET")),
    recovery.getByRole("button", { name: "Check original request" }).click(),
  ]);
  expect(facts.status()).toBe(200);
  expect((await facts.request().headerValue("X-CarePulse-Expected-Session")) === session.session_marker).toBe(true);
  await expect(recovery.getByText("Current record verified. This does not prove who made the original change.", { exact: true })).toBeVisible();
  await expect(recovery.getByText("The current record differs from the requested change. Review these facts and deliberately confirm any new change using the current record.", { exact: true })).toBeVisible();
  await expect(recovery.getByText("Requested: " + intended, { exact: true })).toBeVisible();
  await expect(recovery.getByText("Current: " + intervening, { exact: true })).toBeVisible();
  await assertPrivateState(page, [session.session_marker, intended, intervening]);
  await recovery.getByRole("button", { name: "Review complete — continue" }).focus();
  await page.keyboard.press("Enter");
  await expect(recovery).toHaveCount(0);
  await expect(page.getByRole("heading", { name: firstName, exact: true })).toBeVisible();
  await expect(allergies).toHaveValue(intervening);
  await expect(page.getByRole("button", { name: "Save changes", exact: true })).toBeDisabled();
  const current = (await request<ReadPatient>(page, path)).data;
  expect(current.demographic_revision).toBe(changed.demographic_revision);
  expect(current.drug_allergies).toBe(intervening);
  await allergies.fill(intended);
  await saveEdit(page, first.id, 200);
  await expect(page.getByText("Patient changes saved.", { exact: true })).toBeVisible();
  const confirmed = (await request<ReadPatient>(page, path)).data;
  expect(confirmed.demographic_revision).toBe(changed.demographic_revision + 1);
  expect(confirmed.drug_allergies).toBe(intended);
  await page.evaluate(() => history.go(-2));
  await expect(page.getByRole("heading", { name: secondName, exact: true })).toBeVisible();
  await expect(allergies).toHaveValue(second.drug_allergies ?? "");
  await page.evaluate(() => history.go(2));
  await expect(page.getByRole("heading", { name: firstName, exact: true })).toBeVisible();
}

type Appointment = { id: string; patient_id: string; service_date: string; status: string; revision: number };
type Queue = { control_revision: number; capacity_policy_version: number; entries: {
  appointment_id: string; appointment_revision: number; queue_entry_revision: number;
}[] };
type Visit = { visit_id: string; appointment_id: string; patient_id: string; status: string; diagnosis?: string };
const narrative = "Synthetic Doctor-only U-02 diagnosis";

async function seedHistory(owner: Page, patientId: string) {
  const pricing = await request(owner, "/api/settings/pricing");
  const configured = await request(owner, "/api/settings/pricing", "PATCH", {
    standard_new_exam_egp: "100.00", expected_price_revision: pricing.revision, reason: "Synthetic U-02 history fixture",
  });
  const { data: appointment } = await request<Appointment>(owner, "/api/intake/emergency", "POST", {
    patient_id: patientId, physical_presence_confirmed: true,
    discount: { discount_type: "NONE", discount_value: "0", discount_reason: null },
    expected_base_egp: "100.00", expected_net_egp: "100.00", expected_price_revision: configured.revision,
  }, 201);
  const queue = await request<Queue>(owner, "/api/queue?date=" + appointment.service_date + "&lane=EMERGENCY");
  const mode = await request(owner, "/api/settings/admission");
  expect(queue.data.entries.length).toBe(1);
  const selected = queue.data.entries[0];
  expect(selected.appointment_id).toBe(appointment.id);
  const { data: admitted } = await request<Visit>(owner, "/api/queue/admit", "POST", {
    appointment_id: appointment.id, patient_id: patientId, date: appointment.service_date, lane: "EMERGENCY",
    expected_appointment_revision: selected.appointment_revision, expected_queue_day_revision: queue.revision,
    expected_control_revision: queue.data.control_revision, expected_capacity_revision: queue.data.capacity_policy_version,
    expected_admission_revision: mode.revision, expected_queue_entry_revision: selected.queue_entry_revision,
    expected_head_appointment_id: selected.appointment_id, physical_presence_confirmed: true,
  });
  expect(admitted.status).toBe("In Examination");
  const visitPath = "/api/visits/" + admitted.visit_id;
  const current = await request<Visit>(owner, visitPath);
  await request(owner, visitPath, "PATCH", { expected_visit_revision: current.revision, diagnosis: narrative });
  expect((await request<Visit>(owner, visitPath)).data.diagnosis).toBe(narrative);
  return { appointmentId: appointment.id, visitId: admitted.visit_id };
}

function assertNoNarrative(payload: unknown) {
  const body = JSON.stringify(payload);
  expect(body.includes(narrative)).toBe(false);
  for (const field of ["examination", "findings", "diagnosis", "medical_notes", "treatment", "tests", "recommendation"]) {
    expect(body.includes('"' + field + '":')).toBe(false);
  }
}

async function transition(page: Page, patientId: string, archived: boolean) {
  const action = archived ? "archive" : "unarchive";
  await page.getByLabel("Reason", { exact: true }).fill("Synthetic U-02 lifecycle proof");
  const [response] = await Promise.all([
    observeAwait("lifecycle-response", () => page.waitForResponse(reply => new URL(reply.url()).pathname === "/api/patients/" + patientId + "/" + action && reply.request().method() === "POST")),
    page.getByRole("button", { name: archived ? "Archive patient" : "Restore patient", exact: true }).click(),
  ]);
  expect(response.status()).toBe(200);
  const { data: patient } = await response.json() as Envelope<ReadPatient>;
  expect(patient.id).toBe(patientId);
  expect(patient.archived).toBe(archived);
  await expect(page.getByText("Patient status updated.", { exact: true })).toBeVisible();
}

async function archiveReasonProof(page: Page, patient: ReadPatient) {
  const lifecycle = page.getByRole("region", { name: "Patient lifecycle", exact: true });
  await expect(lifecycle.locator('bdi[dir="ltr"]')).toHaveText(patient.id);
  const reason = lifecycle.getByLabel("Reason", { exact: true });
  await expect(reason).toHaveAttribute("dir", "auto");
  await reason.fill("   ");
  await lifecycle.getByRole("button", { name: "Archive patient", exact: true }).click();
  await expect(reason).toBeFocused();
  await expect(reason).toHaveAttribute("aria-invalid", "true");
  await expect(reason).toHaveAccessibleDescription(/Enter a valid, nonblank reason/);
}

async function lostLifecycle(page: Page, patientId: string, archived: boolean) {
  const path = "/api/patients/" + patientId;
  await page.getByLabel("Reason", { exact: true }).fill("Synthetic T029 lifecycle recovery");
  const before = (await request<ReadPatient>(page, path)).data;
  const committed = await loseRevisionResponse(page, path + (archived ? "/archive" : "/unarchive"), "POST",
    archived ? "Archive patient" : "Restore patient",
    "The result of the previous request could not be confirmed. The current state has been refreshed; review it before taking another action.");
  const current = (await request<ReadPatient>(page, path)).data;
  expect(current).toMatchObject({ id: patientId, archived, lifecycle_revision: before.lifecycle_revision + 1 });
  expect(current.lifecycle_revision).toBe(committed.lifecycle_revision);
}

async function historyProof(page: Page, patientId: string, history: { appointmentId: string; visitId: string }) {
  // Leave the prior detail document before observing the new one: lifecycle saves refetch both resources.
  await page.goto("/patients");
  const [patientReply, listReply] = await Promise.all([
    observeAwait("history-patient-response", () => page.waitForResponse(reply => new URL(reply.url()).pathname === "/api/patients/" + patientId && reply.request().method() === "GET")),
    observeAwait("history-list-response", () => page.waitForResponse(reply => new URL(reply.url()).pathname === "/api/appointments" &&
      new URL(reply.url()).searchParams.get("patient_id") === patientId)),
    observeAwait("history-detail-navigation", () => page.goto("/patients/" + patientId)),
  ]);
  expect(patientReply.status()).toBe(200);
  const patientEnvelope = await patientReply.json() as Envelope<ReadPatient>;
  assertNoNarrative(patientEnvelope);
  expect(listReply.status()).toBe(200);
  const list = await listReply.json() as Envelope<{ items: (Appointment & { patient_name: string })[] }>;
  assertNoNarrative(list);
  expect(list.data.items.map(entry => [entry.id, entry.status])).toEqual([[history.appointmentId, "In Examination"]]);
  expect(list.data.items[0].patient_name).toBe(patientEnvelope.data.name_parts.join(" "));
  await page.getByRole("button", { name: "Go to appointment history", exact: true }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Appointment history", exact: true })).toBeFocused();
  const open = page.getByRole("button", { name: new RegExp("^Open appointment .*" + history.appointmentId + "$") });
  await open.focus();
  const [detailReply, visitReply] = await Promise.all([
    observeAwait("history-appointment-response", () => page.waitForResponse(reply => new URL(reply.url()).pathname === "/api/appointments/" + history.appointmentId)),
    observeAwait("history-visit-response", () => page.waitForResponse(reply => new URL(reply.url()).pathname === "/api/visits/" + history.visitId)),
    page.keyboard.press("Enter"),
  ]);
  expect(detailReply.status()).toBe(200);
  expect(visitReply.status()).toBe(200);
  const detail = await detailReply.json() as Envelope<Appointment & { history: unknown[]; decision_control: { source_visit_id: string } }>;
  const visit = await visitReply.json() as Envelope<Visit>;
  assertNoNarrative(detail);
  assertNoNarrative(visit);
  expect(detail.data).not.toHaveProperty("patient_name");
  expect(detail.data.history.length).toBeGreaterThan(0);
  expect(detail.data.decision_control.source_visit_id).toBe(history.visitId);
  expect(visit.data.appointment_id).toBe(history.appointmentId);
  expect(visit.data.patient_id).toBe(patientId);
  await expect(page.getByText("Verified linked visit ID:", { exact: false })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Recorded changes" })).toBeVisible();
  await expect(page.getByText(narrative, { exact: true })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Appointment details", exact: true })).toBeFocused();
  const facts = page.getByRole("region", { name: "Appointment details", exact: true }).locator("dl");
  await expect(facts).toContainText(history.appointmentId);
  const readback = await facts.innerText();
  expect(readback.indexOf("Service date")).toBeGreaterThanOrEqual(0);
  expect(readback.indexOf("Status")).toBeGreaterThanOrEqual(0);
  expect(readback.indexOf("Appointment ID")).toBeGreaterThan(readback.indexOf("Status"));
  expect(readback.indexOf("Appointment ID")).toBeGreaterThan(readback.indexOf("Service date"));
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Refresh details", exact: true })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Close details and return to appointment", exact: true })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(open).toBeFocused();
  await expect(page.getByRole("heading", { name: "Appointment details", exact: true })).toHaveCount(0);
  return detail.data.history;
}

async function arabicHistoryFocus(page: Page, appointmentId: string) {
  await switchPatientLocale(page, "ar");
  const { patientHistory: labels, patientDetail: detailLabels } = patientMessages("ar");
  await page.getByRole("button", { name: detailLabels.openHistory, exact: true }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: labels.title, exact: true })).toBeFocused();
  const row = page.getByRole("button", { name: new RegExp("^" + labels.openDetail + " .*" + appointmentId + "$") });
  await row.focus();
  await page.keyboard.press("Enter");
  const detail = page.getByRole("region", { name: labels.appointmentDetail, exact: true });
  await expect(detail.getByRole("heading", { name: labels.appointmentDetail, exact: true })).toBeFocused();
  await expect(detail.getByRole("heading", { name: labels.changes, exact: true })).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(detail.getByRole("button", { name: labels.refreshDetail, exact: true })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(detail.getByRole("button", { name: labels.closeDetail, exact: true })).toBeFocused();
  await page.keyboard.press("Shift+Tab");
  await expect(detail.getByRole("button", { name: labels.refreshDetail, exact: true })).toBeFocused();
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expect(row).toBeFocused();
  await expect(detail).toHaveCount(0);
  await switchPatientLocale(page, "en");
}

async function lifecycleProof(owner: Page, reception: Page, patient: ReadPatient, staffId: string, password: string) {
  const history = await seedHistory(owner, patient.id);
  const before = await historyProof(reception, patient.id, history);
  await arabicHistoryFocus(reception, history.appointmentId);
  await archiveReasonProof(owner, patient);
  await lostLifecycle(owner, patient.id, true);
  await reception.goto("/patients");
  expect((await familySearch(reception)).map(record => record.id)).not.toContain(patient.id);
  const archived = await familySearch(reception, true);
  expect(archived.map(record => record.id)).toEqual([patient.id]);
  await choosePatient(reception, patient).click();
  await expect(reception.getByText("This archived record is read-only for reception staff. The clinic owner can edit it.", { exact: true })).toBeVisible();
  expect(await historyProof(reception, patient.id, history)).toEqual(before);
  await lostLifecycle(reception, patient.id, false);
  await transition(reception, patient.id, true);
  await owner.goto("/patients/" + patient.id);
  await transition(owner, patient.id, false);
  const path = "/api/staff/receptionists/" + staffId;
  const { data: staff } = await request<Staff>(owner, path);
  await request(owner, path + "/permissions", "PATCH", { reason: "Synthetic U-02 Manager witness",
    expected_revision: staff.revision, expected_security_revision: staff.security_revision, operational_manager: true });
  clearSourceThrottle();
  await reception.goto("/auth/login");
  await request(reception, "/api/auth/login", "POST", { email: staffEmail, password });
  const manager = (await request<Session>(reception, "/api/session")).data;
  expect(manager.role).toBe("RECEPTIONIST");
  expect(manager.operational_manager).toBe(true);
  await reception.goto("/patients/" + patient.id);
  await transition(reception, patient.id, true);
  await transition(reception, patient.id, false);
  expect(await historyProof(reception, patient.id, history)).toEqual(before);
  await reception.getByRole("link", { name: "Back to patients" }).click();
  expect((await familySearch(reception)).map(record => record.id)).toContain(patient.id);
}

test("family registry preserves distinct identity, revision intent and role-safe lifecycle history", async ({ browser }) => {
  test.setTimeout(180_000);
  disposableProject();
  const file = process.env.CP_WAVE5_US2_INVITE_LINK_FILE;
  if (!file) throw new Error("Missing private U-02 Owner invitation");
  const password = "Synthetic!" + randomBytes(24).toString("base64url");
  const ownerContext = await observeAwait("owner-context", () => browser.newContext({ baseURL: origin, locale: "en-US" }));
  const receptionContext = await observeAwait("reception-context", () => browser.newContext({ baseURL: origin, locale: "en-US" }));
  try {
    const owner = await observeAwait("owner-page", () => ownerContext.newPage());
    const reception = await observeAwait("reception-page", () => receptionContext.newPage());
    clearSourceThrottle();
    await observeAwait("owner-activation", () => activate(owner, readFileSync(file, "utf8").trim(), ownerEmail, password));
    expect((await request<Session>(owner, "/api/session")).data.role).toBe("DOCTOR_OWNER");
    const staffId = await observeAwait("receptionist-invitation", () => inviteReceptionist(owner, reception, password));
    // The independent U-02 clinic is freshly provisioned and has no patient seed.
    await observeAwait("empty-directory-owner", () => emptyDirectoryProof(owner));
    await observeAwait("empty-directory-receptionist", () => emptyDirectoryProof(reception));
    const first = await observeAwait("registration-history-recovery", () => lostRegistrationAcrossHistory(owner));
    const second = await observeAwait("second-registration", () => registerPatient(owner, secondName, "birth"));
    expect(first.id).not.toBe(second.id);
    const family = await observeAwait("distinct-family-search", () => familySearch(owner));
    expect(family.map(patient => patient.id).sort()).toEqual([first.id, second.id].sort());
    for (const patient of family) {
      const row = owner.getByRole("listitem").filter({ has: choosePatient(owner, patient) });
      const patientName = patient.name_parts.join(" ");
      await expect(row.getByRole("heading", { name: patientName, exact: true })).toBeVisible();
      await expect(row).toContainText(patient.id);
      await expect(row).toContainText(patient.phone_raw!);
      await expect(row).toContainText(patient.phone_normalized!);
      const identity = await row.innerText();
      expect(identity.indexOf(patient.id)).toBeGreaterThan(identity.indexOf(patientName));
      expect(identity.indexOf(patient.id)).toBeGreaterThan(identity.indexOf(patient.phone_raw!));
      expect(identity.indexOf(patient.id)).toBeGreaterThan(identity.indexOf(patient.phone_normalized!));
    }
    await observeAwait("open-saved-patient", () => owner.getByRole("link", { name: "Open patient", exact: true }).click());
    await expect(owner).toHaveURL(origin + "/patients/" + second.id);
    await expect(owner.getByRole("heading", { name: secondName, exact: true })).toBeVisible();
    await observeAwait("back-to-family-directory", () => owner.getByRole("link", { name: "Back to patients" }).click());
    await familySearch(owner);
    await observeAwait("open-first-patient", () => choosePatient(owner, first).click());
    await expect(owner).toHaveURL(origin + "/patients/" + first.id);
    await expect(owner.getByRole("heading", { name: firstName, exact: true })).toBeVisible();
    await expect(owner.getByLabel("Use declared age")).toBeChecked();
    await expect(owner.getByLabel("Declared age (years)", { exact: true })).toHaveValue(first.declared_age!);
    await expect(owner.getByLabel("Date of birth", { exact: true })).toHaveCount(0);
    expect(first.date_of_birth).toBeNull();
    await observeAwait("revision-conflict", () => conflictProof(owner, reception, first));
    await observeAwait("revision-patient-history", () => revisionAcrossPatientHistory(owner, reception, first, second));
    await observeAwait("role-safe-lifecycle", () => lifecycleProof(owner, reception, first, staffId, password));
    await observeAwait("receptionist-second-patient", () => reception.goto("/patients/" + second.id));
    await expect(reception.getByRole("heading", { name: secondName, exact: true })).toBeVisible();
    await expect(reception.getByText("No appointments are recorded for this patient.", { exact: true })).toBeVisible();
    await observeAwait("registry-cursor-keyboard-retry", () => registryPaginationProof(owner));
    await observeAwait("replacement-before-registration", () => replacementBeforeRegistration(owner, password));
    await observeAwait("late-registration-replacement", () => lateRegistrationAfterReplacement(owner, password));
    await observeAwait("full-document-exit", () => fullDocumentExitClearsRegistration(owner));
    await observeAwait("document-exit-revoked-back", () => documentExitRevokedBackDenial(owner, reception, staffId, password));
    await observeAwait("late-registration-logout", () => lateRegistrationAfterFailedLogout(reception, owner));
  } finally {
    await observeAwait("context-cleanup", () => Promise.all([ownerContext.close(), receptionContext.close()]));
  }
});
