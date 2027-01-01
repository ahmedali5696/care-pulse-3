import { execFileSync } from "node:child_process";
import { randomBytes, randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type BrowserContext, type Locator, type Page, type Route } from "@playwright/test";
import { persistedHistoryReturn } from "./session-continuity";

const origin = "http://127.0.0.1:3000";
const repository = resolve(__dirname, "../..");
const ownerEmail = "wave5-us6-owner@example.invalid";
const receptionEmail = "wave5-us6-receptionist@example.invalid";
const reason = "Synthetic U-06 acceptance";
const none = { discount_type: "NONE", discount_value: "0.00", discount_reason: null };

type Envelope<T> = { data: T; revision: number };
type Session = { id: string; organization_id: string; role: string; operational_manager: boolean; revision: number; session_marker: string };
type Patient = { id: string; name_parts: string[] };
type Appointment = {
  id: string; patient_id: string; service_date: string; status: string; classification: string;
  lane: string; number: number; revision: number; base_egp?: string; net_egp?: string;
  decision_control?: {
    source_visit_id: string; kind: string; can_revise: boolean; actor_role: string | null;
    source_decision_revision: number; visit_revision: number; followup_revision: number;
  } | null;
  followup_control?: {
    source_visit_id: string; claim_id: string; claim_revision: number;
    authorization_revision: number; source_decision_revision: number;
    visit_revision: number; followup_revision: number; can_extend: boolean;
    approved_deadline: string | null;
    current_extension: { extended_deadline: string } | null;
    extension_evidence: {
      approved_deadline: string; effective_deadline: string;
      latest_extension: { event_id: string; extended_deadline: string } | null;
    } | null;
  } | null;
  followup_qualification?: {
    price_quote: { base_egp: string; net_egp: string; price_revision: number };
    followup_revision: number; source_visit_id: string;
    source_decision_revision: number; visit_revision: number;
  };
};
type QueueEntry = {
  queue_entry_id: string; appointment_id: string; patient_id: string;
  appointment_revision: number; queue_entry_revision: number;
};
type Queue = {
  queue_day_revision: number; control_revision: number; capacity_policy_version: number;
  admission_policy_version: number; entries: QueueEntry[];
};
type Visit = {
  visit_id: string; appointment_id: string; status: string;
  diagnosis?: string | null; findings?: string | null;
  visit_revision?: number; appointment_revision?: number; claim_revision?: number | null;
  completion_attestation: { actor_role: string } | null;
};

function disposableProject() {
  const project = process.env.CP_CI_PROJECT ?? "";
  if (process.env.CI !== "true" || !/^carepulse-ci-[0-9]+-[0-9]+$/.test(project) ||
      process.env.COMPOSE_PROJECT_NAME !== project) throw new Error("U-06 requires disposable Compose CI");
  return project;
}

function compose(profile: "test" | "sender", args: string[]) {
  try {
    return execFileSync("docker", ["compose", "-p", disposableProject(), "--profile", profile, "run", "--rm", "--no-deps", "-T", ...args], {
      cwd: repository, encoding: "utf8", timeout: 30_000, maxBuffer: 64 * 1024, stdio: ["ignore", "pipe", "pipe"],
    }).trim();
  } catch { throw new Error("Disposable U-06 fixture process failed"); }
}

function privateFixture(args: string[]) {
  const migration = process.env.CP_MIGRATION_SECRET_FILE;
  const config = process.env.CP_WAVE5_COMPOSE_CONFIG_PATH;
  if (!migration || !config) throw new Error("Missing private U-06 fixture inputs");
  return compose("test", ["-e", "CI=true", "-e", "CP_CI_PROJECT=" + disposableProject(),
    "-e", "COMPOSE_PROJECT_NAME=" + disposableProject(), "-e", "CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json",
    "-v", migration + ":/run/secrets/migration_password:ro", "-v", config + ":/tmp/foundation-compose.json:ro",
    "test", "python", "tests/e2e/wave5-us1-fixture.py", ...args]);
}

async function request<T>(page: Page, path: string, method: "GET" | "POST" | "PATCH" = "GET", body?: object, expected = 200): Promise<Envelope<T>> {
  const reply = await page.evaluate(async ({ path, method, body, key }) => {
    const headers: Record<string, string> = { "X-Requested-With": "XMLHttpRequest" };
    const route = new URL(path, location.origin).pathname;
    if (route === "/api/queue" || route.startsWith("/api/queue/") ||
        (route === "/api/patients" && ["GET", "POST"].includes(method)) ||
        (/^\/api\/patients\/[^/]+$/.test(route) && ["GET", "PATCH"].includes(method)) ||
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
  }, { path, method, body, key: randomUUID() });
  expect(reply.status).toBe(expected);
  return reply.payload as Envelope<T>;
}

async function activate(page: Page, link: string, email: string, password: string) {
  try {
    const url = new URL(link);
    if (url.origin !== origin || url.pathname !== "/auth/invite-accept" || url.search || !url.hash) throw new Error();
    const params = new URLSearchParams(url.hash.slice(1));
    const intent = { organization_id: params.get("organization_id"), invitation_id: params.get("proof_reference"),
      proof: params.get("proof"), name: "Synthetic U-06 staff", password };
    if (!intent.organization_id || !intent.invitation_id || !intent.proof) throw new Error();
    if (privateFixture(["clear-source"]) !== "SOURCE_RESET") throw new Error();
    await page.goto("/auth/login");
    await request(page, "/api/auth/invite-accept", "POST", intent);
    await request(page, "/api/auth/login", "POST", { email, password });
    await page.goto("/reception");
    await expect(page.getByRole("heading", { name: "Reception queue", exact: true })).toBeVisible();
  } catch { throw new Error("Synthetic U-06 activation/login failed"); }
}

async function login(page: Page, email: string, password: string) {
  // A delegation change invalidates this page's session; the shell's
  // authority-loss handling replace()s to /auth/login on its own schedule,
  // which can interrupt an explicit goto to the same URL. Synchronize with
  // that redirect instead of racing it: only the exact interruption by a
  // navigation to /auth/login is recoverable, anything else still fails.
  if (new URL(page.url()).pathname !== "/auth/login") {
    try {
      await page.goto("/auth/login");
    } catch (error) {
      if (!String(error).includes(`interrupted by another navigation to "${origin}/auth/login"`)) throw error;
      await page.waitForURL(origin + "/auth/login");
    }
  }
  await page.waitForLoadState("load");
  await expect(page.getByRole("heading", { name: "Sign in to your clinic", exact: true })).toBeVisible();
  await request(page, "/api/auth/login", "POST", { email, password });
  await page.goto("/reception");
  await expect(page.getByRole("heading", { name: "Reception queue", exact: true })).toBeVisible();
}

// Explicit authority-loss witness after a delegation change (Manager grant
// or revoke) invalidates this page's session. The shell revalidates on
// focus/visibility/online/pathname/API-401 — there is no interval — so a
// focus event is the deterministic trigger; the redirect itself must still
// be the app's own replace() to /auth/login, never a test goto. Afterwards
// the old cookie must be denied by /api/session before any fresh login.
type SessionWireObservation = {
  headers: string[];
  handler: (route: Route) => Promise<void>;
};

// Install before the authority-changing request: the shell can learn of
// the loss via any post-loss API dispatch and redirect before a helper
// installed after the fact could observe the revalidation request.
async function observeSessionWire(page: Page): Promise<SessionWireObservation> {
  const headers: string[] = [];
  const handler = async (route: Route) => {
    if (route.request().url().endsWith("/api/session")) {
      headers.push(route.request().headers()["cookie"] ?? "");
    }
    await route.continue().catch(() => undefined);
  };
  await page.route("**/api/session", handler);
  return { headers, handler };
}

async function expectAuthorityLoss(page: Page, observed?: SessionWireObservation) {
  // C6/SC-11: confirm the old session cookie is present and unchanged in
  // the browser jar before re-login; compare in memory, report presence only.
  // Observe the actual Cookie on outgoing revalidation requests the shell
  // dispatches after authority loss: at least one must carry the
  // invalidated cookie unchanged. Compared in memory only; the value is
  // never printed, logged or asserted in output. Route interception is
  // used because it exposes the wire Cookie header (request events do not
  // reliably surface it for fetch), as the India phase proves.
  const wire = observed ?? await observeSessionWire(page);
  const wireCookieHeaders = wire.headers;
  const jarBefore = await page.context().cookies();
  const oldSessionCookie = jarBefore.find(entry => entry.name.endsWith("session_token"));
  expect(oldSessionCookie !== undefined, "old session cookie present before re-login").toBe(true);
  const sessionName = oldSessionCookie!.name;
  try {
    if (new URL(page.url()).pathname !== "/auth/login") {
      // If the redirect is already in flight this evaluate can lose its
      // context; waitForURL below is the assertion that still must hold.
      await page.bringToFront().catch(() => undefined);
      await page.evaluate(() => window.dispatchEvent(new Event("focus"))).catch(() => undefined);
    }
    await page.waitForURL(origin + "/auth/login");
  } finally {
    await page.unroute("**/api/session", wire.handler);
  }
  expect(wireCookieHeaders.length > 0,
    "revalidation request observed on the wire").toBe(true);
  expect(wireCookieHeaders.some(header => header.split("; ").some(pair =>
    pair === `${sessionName}=${oldSessionCookie!.value}`)),
  "outgoing request carried the invalidated session cookie").toBe(true);
  const denied = await request<unknown>(page, "/api/session", "GET", undefined, 401) as unknown as
    { error: { code: string } };
  expect(denied.error.code).toBe("UNAUTHENTICATED");
  const jarAfter = await page.context().cookies();
  expect(jarAfter.find(entry => entry.name.endsWith("session_token"))?.value === oldSessionCookie?.value,
    "old session cookie unchanged after denial").toBe(true);
}

async function inviteReceptionist(owner: Page, reception: Page, organization: string, password: string) {
  const { data: staff } = await request<{ id: string; revision: number; security_revision: number }>(
    owner, "/api/staff/receptionists", "POST", { email: receptionEmail, name: "Synthetic U-06 Receptionist", reason }, 201);
  await request(owner, "/api/staff/receptionists/" + staff.id + "/invite", "POST", {
    reason, expected_revision: staff.revision, expected_security_revision: staff.security_revision,
  });
  if (!/^[0-9a-f-]{36}$/i.test(organization) ||
      compose("sender", ["sender", "--organization-id", organization]) !== "SENT") throw new Error("Synthetic U-06 invitation unavailable");
  const link = compose("test", ["test", "python", "tests/e2e/extract_mailpit_invitation.py", "--recipient", receptionEmail, "--kind", "invite"]);
  await activate(reception, link, receptionEmail, password);
  const actor = (await request<Session>(reception, "/api/session")).data;
  expect(actor).toMatchObject({ organization_id: organization, role: "RECEPTIONIST", operational_manager: false });
  return staff.id;
}

async function pricing(page: Page) {
  const current = await request<{ price_revision: number }>(page, "/api/settings/pricing");
  const full = await request<{ followup_last_day_inclusive: number; followup_revision: number }>(page, "/api/settings/pricing");
  return request(page, "/api/settings/pricing", "PATCH", {
    standard_new_exam_egp: "100.00", preferential_followup_egp: "40.00",
    expected_price_revision: current.revision, reason,
    ...(full.data.followup_last_day_inclusive !== 7 ?
      { followup_last_day_inclusive: 7, expected_followup_revision: full.data.followup_revision } : {}),
  });
}

async function scheduleOpen(owner: Page) {
  const current = await request(owner, "/api/settings/schedule");
  const weekdays = [1, 2, 3, 4, 5, 6, 7];
  const config = {
    booking_mode: "OPEN", duration_minutes: null, holiday_booking_enabled: false, allow_overlap: false,
    no_show_cutoff: { enabled: false, local_time: null }, working_weekdays: weekdays,
    weekly_work_periods: weekdays.map(weekday => ({ weekday, starts_at: "00:00", ends_at: "23:59" })),
    weekly_breaks: [], weekly_manual_slots: [], open_override_dates: [], override_work_periods: [],
    manual_slots_by_date: {}, holidays: ["2035-01-01"],
  };
  const { data: preview } = await request<{ preview_id: string; revisions: { schedule: number; capacity: number | null } }>(
    owner, "/api/settings/schedule/preview", "POST", {
      expected_schedule_revision: current.revision, reason, config, overlap_capacity_confirmation: null,
    });
  await request(owner, "/api/settings/schedule/activate", "POST", {
    preview_id: preview.preview_id, expected_schedule_revision: preview.revisions.schedule,
    expected_capacity_revision: preview.revisions.capacity, reason,
  });
}

async function patient(owner: Page, suffix: string) {
  return (await request<Patient>(owner, "/api/patients", "POST", {
    name_parts: ["Synthetic", "US6", suffix], phone_raw: "01012345678", date_of_birth: "1990-01-01",
  }, 201)).data;
}

const nameOf = (record: Patient) => record.name_parts.join(" ");

function cairoToday() {
  const parts = new Intl.DateTimeFormat("en-GB", { timeZone: "Africa/Cairo", calendar: "gregory",
    numberingSystem: "latn", year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(new Date());
  const part = (type: string) => parts.find(entry => entry.type === type)?.value;
  return [part("year"), part("month"), part("day")].join("-");
}

function dayAfter(date: string, days: number) {
  const fixtureDate = new Date(date + "T12:00:00Z");
  fixtureDate.setUTCDate(fixtureDate.getUTCDate() + days);
  return fixtureDate.toISOString().slice(0, 10);
}

async function emergency(page: Page, record: Patient) {
  const priceRevision = (await request<{ price_revision: number }>(page, "/api/settings/pricing")).data.price_revision;
  return (await request<Appointment>(page, "/api/intake/emergency", "POST", {
    patient_id: record.id, physical_presence_confirmed: true, discount: none,
    expected_base_egp: "100.00", expected_net_egp: "100.00", expected_price_revision: priceRevision,
  }, 201)).data;
}

async function queueOf(page: Page, date: string, lane: "MAIN" | "EMERGENCY") {
  return (await request<Queue>(page, `/api/queue?date=${date}&lane=${lane}&limit=100&offset=0`)).data;
}

async function admitEmergency(page: Page, record: Patient) {
  const appointment = await emergency(page, record);
  const queue = await queueOf(page, appointment.service_date, "EMERGENCY");
  const selected = queue.entries.find(entry => entry.appointment_id === appointment.id);
  const head = queue.entries[0]?.appointment_id;
  if (!selected || !head) throw new Error("Synthetic queue entry missing");
  const admission = await request(page, "/api/settings/admission");
  const { data: admitted } = await request<{ visit_id: string; status: string }>(page, "/api/queue/admit", "POST", {
    appointment_id: appointment.id, patient_id: record.id, date: appointment.service_date, lane: "EMERGENCY",
    expected_appointment_revision: selected.appointment_revision,
    expected_queue_day_revision: queue.queue_day_revision,
    expected_control_revision: queue.control_revision,
    expected_capacity_revision: queue.capacity_policy_version,
    expected_admission_revision: admission.revision,
    expected_queue_entry_revision: selected.queue_entry_revision,
    expected_head_appointment_id: head,
    ...(head !== appointment.id ? { non_head_reason: "Synthetic U-06 admission" } : {}),
    physical_presence_confirmed: true,
  });
  expect(admitted.status).toBe("In Examination");
  return { appointment, visitId: admitted.visit_id };
}

async function followupBook(page: Page, sourceId: string, date: string) {
  const source = await request<Appointment>(page, "/api/appointments/" + sourceId + "?intended_service_date=" + date);
  const q = source.data.followup_qualification;
  if (!q) throw new Error("Synthetic Follow-up qualification missing");
  const slots = (await request<{ schedule_revision: number }>(page, "/api/slots?service_date=" + date)).data;
  return (await request<Appointment>(page, "/api/appointments", "POST", {
    patient_id: source.data.patient_id, service_date: date, requested_service_type: "FOLLOW_UP", discount: none,
    expected_base_egp: q.price_quote.base_egp, expected_net_egp: q.price_quote.net_egp,
    expected_price_revision: q.price_quote.price_revision, expected_schedule_revision: slots.schedule_revision,
    expected_followup_revision: q.followup_revision, source_visit_id: q.source_visit_id,
    expected_source_decision_revision: q.source_decision_revision, expected_visit_revision: q.visit_revision,
  }, 201)).data;
}

function laneRegion(page: Page, lane: "MAIN" | "EMERGENCY") {
  return page.getByRole("region", { name: lane === "MAIN" ? "MAIN lane" : "Emergency lane", exact: true });
}

async function openHistoryAppointment(page: Page, record: Patient, appointmentId: string) {
  await page.goto("/patients/" + record.id);
  await expect(page.getByRole("heading", { name: "Appointment history", exact: true })).toBeVisible();
  await page.getByRole("button", { name: new RegExp(appointmentId) }).click();
  await expect(page.getByRole("heading", { name: "Appointment details", exact: true })).toBeVisible();
}

function section(page: Page, heading: string): Locator {
  return page.locator("section", { has: page.getByRole("heading", { name: heading, exact: true }) });
}

// Programmatic submit through the real form handler (bypasses the disabled
// button only; every application-level lock still applies).
async function submitFormContaining(page: Page, buttonText: string) {
  await page.evaluate((text) => {
    const form = [...document.querySelectorAll("form")].find(item =>
      [...item.querySelectorAll("button")].some(button => button.textContent?.includes(text)));
    if (!form) throw new Error("Synthetic form missing");
    form.requestSubmit();
  }, buttonText);
}

test("visit workspace, terminal actions and Follow-up decisions stay role-safe and session-bound", async ({ browser }) => {
  test.setTimeout(420_000);
  disposableProject();
  const file = process.env.CP_WAVE5_US6_INVITE_LINK_FILE;
  if (!file) throw new Error("Missing private U-06 Owner invitation");
  const password = "Synthetic!" + randomBytes(24).toString("base64url");
  const ownerContext = await browser.newContext({ baseURL: origin, locale: "en-US" });
  const receptionContext = await browser.newContext({ baseURL: origin, locale: "en-US" });
  // The India phase's second authenticated Doctor session is retained for
  // the later concurrent-editor phase: a distinct native session (distinct
  // marker, TODO-043) without spending another identity-throttled login.
  let retainedDoctorContext: BrowserContext | null = null;
  let retainedDoctorPage: Page | null = null;
  let primaryError: unknown;
  try {
    const owner = await ownerContext.newPage();
    const reception = await receptionContext.newPage();
    await activate(owner, readFileSync(file, "utf8").trim(), ownerEmail, password);
    const session = (await request<Session>(owner, "/api/session")).data;
    expect(session.role).toBe("DOCTOR_OWNER");
    const staffId = await inviteReceptionist(owner, reception, session.organization_id, password);
    await pricing(owner);
    await scheduleOpen(owner);
    const today = cairoToday();

    console.log("US6_PHASE admission-handoff-operational-completion");
    const alpha = await patient(owner, "Alpha");
    const alphaAppointment = await emergency(reception, alpha);
    await reception.goto("/reception");
    const alphaRow = laneRegion(reception, "EMERGENCY").getByRole("listitem").filter({ hasText: nameOf(alpha) });
    await expect(alphaRow).toHaveCount(1);
    await alphaRow.getByRole("button", { name: "Admit" }).click();
    const admissionPanel = reception.getByRole("region", { name: "Admit patient", exact: true });
    await expect(admissionPanel).toBeVisible();
    const [admissionResponse] = await Promise.all([
      reception.waitForResponse(reply => reply.url().includes("/api/queue/admit") && reply.request().method() === "POST"),
      admissionPanel.getByRole("button", { name: "Confirm admission", exact: true }).click(),
    ]);
    expect(admissionResponse.status()).toBe(200);
    const alphaVisitId = (await admissionResponse.json() as Envelope<{ visit_id: string }>).data.visit_id;
    const openVisit = reception.getByRole("link", { name: "Open visit", exact: true });
    await expect(openVisit).toBeVisible();
    await openVisit.click();
    await expect(reception.getByRole("heading", { name: "Operational visit view", exact: true })).toBeVisible();
    await expect(reception.getByLabel("Diagnosis", { exact: true })).toHaveCount(0);
    await expect(reception.getByRole("heading", { name: "Exceptional cancellation", exact: true })).toHaveCount(0);
    const attestation = reception.getByLabel("I confirm the examination actually occurred.", { exact: true });
    await expect(attestation).not.toBeChecked();
    const completeDispatches: Array<{ attested: unknown; key: string | undefined }> = [];
    reception.on("request", outgoing => {
      if (outgoing.method() === "POST" && outgoing.url().includes(alphaVisitId + "/complete")) {
        completeDispatches.push({
          attested: outgoing.postDataJSON()?.examination_occurred,
          key: outgoing.headers()["idempotency-key"],
        });
      }
    });
    await reception.getByRole("button", { name: "Complete visit", exact: true }).click();
    await expect(reception.getByText("Confirm that the examination actually occurred before completing.", { exact: true })).toBeVisible();
    await expect(attestation).toBeFocused();
    expect(completeDispatches).toEqual([]);
    // False attestation is denied on the wire as well.
    const alphaVisit = await request<Visit>(reception, "/api/visits/" + alphaVisitId);
    const alphaDetail = await request<Appointment>(reception, "/api/appointments/" + alphaAppointment.id);
    await request(reception, "/api/visits/" + alphaVisitId + "/complete", "POST", {
      examination_occurred: false,
      expected_appointment_revision: alphaDetail.revision,
      expected_visit_revision: alphaVisit.revision,
    }, 422);
    expect(completeDispatches.map(dispatch => dispatch.attested)).toEqual([false]);
    await attestation.check();
    await reception.getByRole("button", { name: "Complete visit", exact: true }).click();
    await expect(reception.getByText("Visit completed and verified.", { exact: true }).first()).toBeVisible();
    await expect(section(reception, "Recorded outcome").getByText("Receptionist", { exact: true })).toBeVisible();
    // Exactly one attested dispatch, distinct from the denied false one.
    expect(completeDispatches.map(dispatch => dispatch.attested)).toEqual([false, true]);
    expect(new Set(completeDispatches.map(dispatch => dispatch.key)).size).toBe(2);
    expect(completeDispatches.every(dispatch => dispatch.key)).toBe(true);

    console.log("US6_PHASE doctor-correction-history-reopen");
    await owner.goto("/visits/" + alphaVisitId);
    await expect(owner.getByRole("heading", { name: "Correct clinical documentation", exact: true })).toBeVisible();
    await owner.getByLabel("Diagnosis", { exact: true }).fill("Synthetic U-06 diagnosis");
    await owner.getByRole("button", { name: "Save correction", exact: true }).click();
    await expect(owner.getByText("Clinical documentation saved and verified.", { exact: true })).toBeVisible();
    const corrected = (await request<Visit>(owner, "/api/visits/" + alphaVisitId)).data;
    expect(corrected).toMatchObject({ status: "Completed", diagnosis: "Synthetic U-06 diagnosis" });
    await openHistoryAppointment(owner, alpha, alphaAppointment.id);
    await owner.getByRole("link", { name: "Open visit", exact: true }).click();
    await expect(owner.getByRole("heading", { name: nameOf(alpha), exact: true })).toBeVisible();
    await expect(owner.getByText("Completed", { exact: true }).first()).toBeVisible();

    console.log("US6_PHASE source-decision-matrix");
    await reception.goto("/visits/" + alphaVisitId);
    const decision = section(reception, "Follow-up source decision");
    await expect(decision.getByText("No decision recorded", { exact: true }).first()).toBeVisible();
    await decision.getByLabel("Decision", { exact: true }).selectOption("OPTED_OUT");
    await decision.getByRole("button", { name: "Save source decision", exact: true }).click();
    await expect(decision.getByText("A reason is required for this decision.", { exact: true })).toBeVisible();
    await decision.getByLabel("Reason", { exact: true }).fill("Synthetic receptionist decision");
    await decision.getByRole("button", { name: "Save source decision", exact: true }).click();
    await expect(decision.getByText("Source decision saved and verified.", { exact: true })).toBeVisible();
    await expect(decision.locator("dd").filter({ hasText: /^Opted out$/ })).toBeVisible();
    // Receptionist revises a Receptionist-origin decision.
    await decision.getByLabel("Decision", { exact: true }).selectOption("DEFAULT");
    await decision.getByRole("button", { name: "Save source decision", exact: true }).click();
    await expect(decision.locator("dd").filter({ hasText: /^Clinic default$/ })).toBeVisible();
    // Doctor records a genuine restriction.
    await owner.goto("/visits/" + alphaVisitId);
    const ownerDecision = section(owner, "Follow-up source decision");
    await ownerDecision.getByLabel("Decision", { exact: true }).selectOption("DEADLINE");
    await ownerDecision.getByLabel("Deadline date (Cairo)", { exact: true }).fill(dayAfter(today, 7));
    await ownerDecision.getByLabel("Reason", { exact: true }).fill("Synthetic doctor restriction");
    await ownerDecision.getByRole("button", { name: "Save source decision", exact: true }).click();
    await expect(ownerDecision.getByText("Source decision saved and verified.", { exact: true })).toBeVisible();
    await reception.goto("/visits/" + alphaVisitId);
    const restricted = section(reception, "Follow-up source decision");
    await expect(restricted.locator("dd").filter({ hasText: "Doctor restriction" })).toBeVisible();
    await expect(restricted.getByText("You cannot revise this decision. Only the authenticated Doctor can revise a genuine Doctor restriction.", { exact: true })).toBeVisible();
    await expect(restricted.getByRole("button", { name: "Save source decision", exact: true })).toHaveCount(0);
    const restrictedDetail = (await request<Appointment>(reception, "/api/appointments/" + alphaAppointment.id)).data;
    expect(restrictedDetail.decision_control?.can_revise).toBe(false);
    await request(reception, "/api/visits/" + alphaVisitId, "PATCH", {
      followup_decision: { kind: "DEFAULT" },
      expected_visit_revision: restrictedDetail.decision_control!.visit_revision,
      expected_source_decision_revision: restrictedDetail.decision_control!.source_decision_revision,
      expected_followup_revision: restrictedDetail.decision_control!.followup_revision,
    }, 403);
    // Doctor revises the restriction back so a confirmed claim can be booked.
    await owner.goto("/visits/" + alphaVisitId);
    const doctorDecision = section(owner, "Follow-up source decision");
    await doctorDecision.getByLabel("Decision", { exact: true }).selectOption("DEFAULT");
    await doctorDecision.getByRole("button", { name: "Save source decision", exact: true }).click();
    await expect(doctorDecision.locator("dd").filter({ hasText: /^Clinic default$/ })).toBeVisible();

    console.log("US6_PHASE confirmed-extension-frozen-terms");
    const confirmed = await followupBook(reception, alphaAppointment.id, dayAfter(today, 1));
    const confirmedBefore = (await request<Appointment>(reception, "/api/appointments/" + confirmed.id)).data;
    const approvedDeadline = confirmedBefore.followup_control?.approved_deadline;
    expect(approvedDeadline).toBe(dayAfter(today, 7));
    await openHistoryAppointment(reception, alpha, confirmed.id);
    await reception.getByRole("link", { name: "Open source visit for confirmed Follow-up", exact: true }).click();
    const extension = section(reception, "Confirmed Follow-up extension");
    await expect(extension).toBeVisible();
    await extension.getByLabel("New deadline date (Cairo)", { exact: true }).fill(approvedDeadline!);
    await extension.getByLabel("Reason for extension", { exact: true }).fill("Synthetic extension");
    await extension.getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
    await expect(extension.getByText("Enter a later, non-shortening deadline date.", { exact: true })).toBeVisible();
    const extendedDeadline = dayAfter(approvedDeadline!, 3);
    await extension.getByLabel("New deadline date (Cairo)", { exact: true }).fill(extendedDeadline);
    await extension.getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
    await expect(extension.getByText("Follow-up extension saved and verified. Frozen terms are unchanged.", { exact: true })).toBeVisible();
    const confirmedAfter = (await request<Appointment>(reception, "/api/appointments/" + confirmed.id)).data;
    expect(confirmedAfter.followup_control?.approved_deadline).toBe(approvedDeadline);
    expect(confirmedAfter.followup_control?.current_extension?.extended_deadline).toBe(extendedDeadline);
    expect(confirmedAfter.base_egp).toBe(confirmedBefore.base_egp);
    expect(confirmedAfter.net_egp).toBe(confirmedBefore.net_egp);

    console.log("US6_PHASE unsaved-edit-gate");
    const bravo = await patient(owner, "Bravo");
    console.log("US6_GATE step=patient-ready");
    const bravoVisit = await admitEmergency(owner, bravo);
    console.log("US6_GATE step=admitted");
    await owner.goto("/visits/" + bravoVisit.visitId);
    console.log("US6_GATE step=navigated");
    await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
    console.log("US6_GATE step=heading-visible");
    let bravoCompletePosts = 0;
    owner.on("request", outgoing => {
      if (outgoing.method() === "POST" && outgoing.url().includes(bravoVisit.visitId + "/complete")) bravoCompletePosts += 1;
    });
    console.log("US6_GATE step=before-draft");
    await owner.getByLabel("Diagnosis", { exact: true }).fill("Synthetic gate draft");
    console.log("US6_GATE step=draft-filled");
    await owner.getByRole("button", { name: "Complete visit", exact: true }).click();
    await expect(owner.getByRole("heading", { name: "Unsaved clinical changes", exact: true })).toBeVisible();
    console.log("US6_GATE step=gate-open");
    expect(bravoCompletePosts).toBe(0);
    await owner.getByRole("button", { name: "Return to editing", exact: true }).click();
    await expect(owner.getByLabel("Diagnosis", { exact: true })).toHaveValue("Synthetic gate draft");
    await expect(owner.getByLabel("Examination", { exact: true })).toBeFocused();
    console.log("US6_GATE step=returned");
    await owner.getByRole("button", { name: "Complete visit", exact: true }).click();
    await owner.getByRole("button", { name: "Discard and continue", exact: true }).click();
    console.log("US6_GATE step=discarded");
    await expect(owner.getByRole("heading", { name: "Unsaved clinical changes", exact: true })).toHaveCount(0);
    await expect(owner.getByLabel("Diagnosis", { exact: true })).toHaveValue("");
    console.log("US6_GATE step=discard-settled");
    const bravoAttestation = owner.getByLabel("I confirm the examination actually occurred.", { exact: true });
    await expect(bravoAttestation).not.toBeChecked();
    expect(bravoCompletePosts).toBe(0);
    console.log("US6_GATE step=before-save-draft");
    await owner.getByLabel("Diagnosis", { exact: true }).fill("Synthetic gate saved");
    await owner.getByRole("button", { name: "Complete visit", exact: true }).click();
    await owner.getByRole("button", { name: "Save and continue", exact: true }).click();
    console.log("US6_GATE step=save-continue-clicked");
    await expect(owner.getByRole("heading", { name: "Unsaved clinical changes", exact: true })).toHaveCount(0);
    await expect(bravoAttestation).not.toBeChecked();
    expect(bravoCompletePosts).toBe(0);
    expect((await request<Visit>(owner, "/api/visits/" + bravoVisit.visitId)).data.diagnosis).toBe("Synthetic gate saved");
    console.log("US6_GATE step=save-verified");
    await bravoAttestation.check();
    await owner.getByRole("button", { name: "Complete visit", exact: true }).click();
    await expect(owner.getByText("Visit completed and verified.", { exact: true }).first()).toBeVisible();
    console.log("US6_GATE step=complete-verified");
    expect(bravoCompletePosts).toBe(1);

    console.log("US6_PHASE gate-save-unknown");
    const charlie = await patient(owner, "Charlie");
    const charlieVisit = await admitEmergency(owner, charlie);
    await owner.goto("/visits/" + charlieVisit.visitId);
    await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
    let patchAttempts = 0;
    await owner.route("**/api/visits/" + charlieVisit.visitId, async route => {
      if (route.request().method() !== "PATCH" || patchAttempts > 0) { await route.continue(); return; }
      patchAttempts += 1;
      await route.fulfill({ status: 502, contentType: "application/json",
        body: JSON.stringify({ error: { code: "UNAVAILABLE", message: "Synthetic loss", request_id: randomUUID() } }) });
    });
    let charlieCompletePosts = 0;
    owner.on("request", outgoing => {
      if (outgoing.method() === "POST" && outgoing.url().includes(charlieVisit.visitId + "/complete")) charlieCompletePosts += 1;
    });
    await owner.getByLabel("Diagnosis", { exact: true }).fill("Synthetic unknown save");
    await owner.getByRole("button", { name: "Complete visit", exact: true }).click();
    await owner.getByRole("button", { name: "Save and continue", exact: true }).click();
    await expect(owner.getByText("The outcome is not yet confirmed. Check the original request before making another change.", { exact: true })).toBeVisible();
    expect(charlieCompletePosts).toBe(0);
    await section(owner, "Clinical documentation").getByRole("button", { name: "Check original request", exact: true }).click();
    await expect(owner.getByRole("heading", { name: "Unsaved clinical changes", exact: true })).toHaveCount(0);
    expect(charlieCompletePosts).toBe(0);
    expect((await request<Visit>(owner, "/api/visits/" + charlieVisit.visitId)).data.diagnosis).toBe("Synthetic unknown save");
    await owner.unroute("**/api/visits/" + charlieVisit.visitId);
    const charlieAttestation = owner.getByLabel("I confirm the examination actually occurred.", { exact: true });
    await expect(charlieAttestation).not.toBeChecked();
    await charlieAttestation.check();
    await owner.getByRole("button", { name: "Complete visit", exact: true }).click();
    await expect(owner.getByText("Visit completed and verified.", { exact: true }).first()).toBeVisible();
    expect(charlieCompletePosts).toBe(1);

    console.log("US6_PHASE exceptional-cancellation");
    const delta = await patient(owner, "Delta");
    const deltaVisit = await admitEmergency(owner, delta);
    await owner.goto("/visits/" + deltaVisit.visitId);
    await expect(owner.getByRole("heading", { name: "Exceptional cancellation", exact: true })).toBeVisible();
    await owner.getByRole("button", { name: "Cancel visit exceptionally", exact: true }).click();
    await expect(owner.getByText("Enter the case-specific reason.", { exact: true })).toBeVisible();
    await owner.getByLabel("Reason for exceptional cancellation", { exact: true })
      .fill("Synthetic confirmed ended without examination");
    await owner.getByRole("button", { name: "Cancel visit exceptionally", exact: true }).click();
    await expect(owner.getByText("Visit exceptionally cancelled and verified. History is retained.", { exact: true }).first()).toBeVisible();
    expect((await request<Visit>(owner, "/api/visits/" + deltaVisit.visitId)).data.status).toBe("Cancelled");
    await expect(section(owner, "Follow-up source decision")
      .getByText("No eligible Follow-up source decision is available for this visit.", { exact: true })).toBeVisible();

    console.log("US6_PHASE manager-parity-no-narrative");
    const echo = await patient(owner, "Echo");
    const echoVisit = await admitEmergency(owner, echo);
    await owner.goto("/visits/" + echoVisit.visitId);
    await owner.getByLabel("Diagnosis", { exact: true }).fill("Synthetic private narrative");
    await owner.getByRole("button", { name: "Save clinical documentation", exact: true }).click();
    await expect(owner.getByText("Clinical documentation saved and verified.", { exact: true })).toBeVisible();
    const operational = (await request<Record<string, unknown>>(reception, "/api/visits/" + echoVisit.visitId)).data;
    for (const field of ["examination", "findings", "diagnosis", "medical_notes", "treatment", "tests", "recommendation"]) {
      expect(operational).not.toHaveProperty(field);
    }
    expect(JSON.stringify(operational)).not.toContain("Synthetic private narrative");
    const staffRoute = "/api/staff/receptionists/" + staffId;
    const staffCurrent = (await request<{ revision: number; security_revision: number }>(owner, staffRoute)).data;
    const grantLossWire = await observeSessionWire(reception);
    await request(owner, staffRoute + "/permissions", "PATCH", {
      reason,
      expected_revision: staffCurrent.revision,
      expected_security_revision: staffCurrent.security_revision,
      operational_manager: true,
    });
    await expectAuthorityLoss(reception, grantLossWire);
    await login(reception, receptionEmail, password);
    expect((await request<Session>(reception, "/api/session")).data.operational_manager).toBe(true);
    await reception.goto("/visits/" + echoVisit.visitId);
    await expect(reception.getByRole("heading", { name: "Operational visit view", exact: true })).toBeVisible();
    await expect(reception.getByText("Synthetic private narrative")).toHaveCount(0);
    await expect(reception.getByRole("heading", { name: "Exceptional cancellation", exact: true })).toHaveCount(0);
    const managerAttestation = reception.getByLabel("I confirm the examination actually occurred.", { exact: true });
    await managerAttestation.check();
    await reception.getByRole("button", { name: "Complete visit", exact: true }).click();
    await expect(reception.getByText("Visit completed and verified.", { exact: true }).first()).toBeVisible();
    const staffGranted = (await request<{ revision: number; security_revision: number }>(owner, staffRoute)).data;
    const revokeLossWire = await observeSessionWire(reception);
    await request(owner, staffRoute + "/permissions", "PATCH", {
      reason,
      expected_revision: staffGranted.revision,
      expected_security_revision: staffGranted.security_revision,
      operational_manager: false,
    });
    await expectAuthorityLoss(reception, revokeLossWire);
    await login(reception, receptionEmail, password);
    expect((await request<Session>(reception, "/api/session")).data.operational_manager).toBe(false);

    console.log("US6_PHASE stale-and-bad-reference");
    const foxtrot = await patient(owner, "Foxtrot");
    const foxtrotVisit = await admitEmergency(owner, foxtrot);
    await reception.goto("/visits/" + foxtrotVisit.visitId);
    await expect(reception.getByRole("heading", { name: "Operational visit view", exact: true })).toBeVisible();
    const foxtrotDetail = await request<Appointment>(owner, "/api/appointments/" + foxtrotVisit.appointment.id);
    const foxtrotCurrent = await request<Visit>(owner, "/api/visits/" + foxtrotVisit.visitId);
    await request(owner, "/api/visits/" + foxtrotVisit.visitId + "/complete", "POST", {
      examination_occurred: true,
      expected_appointment_revision: foxtrotDetail.revision,
      expected_visit_revision: foxtrotCurrent.revision,
    });
    const staleAttestation = reception.getByLabel("I confirm the examination actually occurred.", { exact: true });
    await staleAttestation.check();
    await reception.getByRole("button", { name: "Complete visit", exact: true }).click();
    await expect(reception.getByText("Visit completed and verified.", { exact: true }).first()).toBeVisible();
    await expect(reception.getByRole("button", { name: "Complete visit", exact: true })).toHaveCount(0);
    await reception.goto("/visits/" + randomUUID());
    await expect(reception.getByText("This visit is unavailable.", { exact: true })).toBeVisible();
    await expect(reception.getByRole("button", { name: "Complete visit", exact: true })).toHaveCount(0);
    await expect(reception.getByLabel("I confirm the examination actually occurred.", { exact: true })).toHaveCount(0);

    console.log("US6_PHASE stale-refresh-blocks-mutations");
    const hotel = await patient(owner, "Hotel");
    const hotelVisit = await admitEmergency(owner, hotel);
    await owner.goto("/visits/" + hotelVisit.visitId);
    await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
    await owner.getByLabel("Diagnosis", { exact: true }).fill("Synthetic stale draft");
    await owner.getByLabel("Reason for exceptional cancellation", { exact: true })
      .fill("Synthetic stale cancellation reason");
    let staleMutations = 0;
    owner.on("request", outgoing => {
      if (["POST", "PATCH"].includes(outgoing.method()) &&
          outgoing.url().includes("/api/visits/" + hotelVisit.visitId)) staleMutations += 1;
    });
    let failRefresh = true;
    await owner.route("**/api/visits/" + hotelVisit.visitId, async route => {
      if (route.request().method() !== "GET" || !failRefresh) { await route.continue(); return; }
      await route.fulfill({ status: 502, contentType: "application/json",
        body: JSON.stringify({ error: { code: "UNAVAILABLE", message: "Synthetic loss", request_id: randomUUID() } }) });
    });
    await owner.getByRole("button", { name: "Refresh visit", exact: true }).click();
    await expect(owner.getByText("This visit could not be revalidated, so it may be out of date. The last verified facts and any unsaved draft are preserved, but actions are paused until a fresh check succeeds.", { exact: true })).toBeVisible();
    await expect(owner.getByRole("button", { name: "Revalidate visit", exact: true })).toBeVisible();
    // Drafts are preserved, but no mutation control is actionable while stale.
    await expect(owner.getByLabel("Diagnosis", { exact: true })).toHaveValue("Synthetic stale draft");
    await expect(owner.getByLabel("Reason for exceptional cancellation", { exact: true }))
      .toHaveValue("Synthetic stale cancellation reason");
    await expect(owner.getByRole("button", { name: "Save clinical documentation", exact: true })).toBeDisabled();
    await expect(owner.getByRole("button", { name: "Complete visit", exact: true })).toBeDisabled();
    await expect(owner.getByRole("button", { name: "Cancel visit exceptionally", exact: true })).toBeDisabled();
    await expect(owner.getByLabel("I confirm the examination actually occurred.", { exact: true })).toBeDisabled();
    expect(staleMutations).toBe(0);
    // Successful revalidation restores actions with current revisions.
    failRefresh = false;
    await owner.getByRole("button", { name: "Revalidate visit", exact: true }).click();
    await expect(owner.getByText("This visit could not be revalidated, so it may be out of date. The last verified facts and any unsaved draft are preserved, but actions are paused until a fresh check succeeds.", { exact: true })).toHaveCount(0);
    await expect(owner.getByLabel("Diagnosis", { exact: true })).toHaveValue("Synthetic stale draft");
    await expect(owner.getByRole("button", { name: "Save clinical documentation", exact: true })).toBeEnabled();
    await expect(owner.getByRole("button", { name: "Complete visit", exact: true })).toBeEnabled();
    await owner.getByRole("button", { name: "Save clinical documentation", exact: true }).click();
    await expect(owner.getByText("Clinical documentation saved and verified.", { exact: true })).toBeVisible();
    expect(staleMutations).toBe(1);
    await owner.unroute("**/api/visits/" + hotelVisit.visitId);
    // Decision and extension submits are likewise blocked while stale.
    await openHistoryAppointment(reception, alpha, confirmed.id);
    await reception.getByRole("link", { name: "Open source visit for confirmed Follow-up", exact: true }).click();
    const staleExtension = section(reception, "Confirmed Follow-up extension");
    await expect(staleExtension).toBeVisible();
    await staleExtension.getByLabel("New deadline date (Cairo)", { exact: true })
      .fill(dayAfter(extendedDeadline, 2));
    await staleExtension.getByLabel("Reason for extension", { exact: true }).fill("Synthetic stale extension");
    let failDecisionRefresh = true;
    await reception.route("**/api/visits/" + alphaVisitId, async route => {
      if (route.request().method() !== "GET" || !failDecisionRefresh) { await route.continue(); return; }
      await route.fulfill({ status: 502, contentType: "application/json",
        body: JSON.stringify({ error: { code: "UNAVAILABLE", message: "Synthetic loss", request_id: randomUUID() } }) });
    });
    await reception.getByRole("button", { name: "Refresh visit", exact: true }).click();
    await expect(reception.getByText("This visit could not be revalidated, so it may be out of date. The last verified facts and any unsaved draft are preserved, but actions are paused until a fresh check succeeds.", { exact: true })).toBeVisible();
    await expect(section(reception, "Follow-up source decision")
      .getByRole("button", { name: "Save source decision", exact: true })).toBeDisabled();
    await expect(staleExtension.getByRole("button", { name: "Extend Follow-up deadline", exact: true })).toBeDisabled();
    await expect(staleExtension.getByLabel("Reason for extension", { exact: true }))
      .toHaveValue("Synthetic stale extension");
    failDecisionRefresh = false;
    await reception.getByRole("button", { name: "Revalidate visit", exact: true }).click();
    await expect(reception.getByText("This visit could not be revalidated, so it may be out of date. The last verified facts and any unsaved draft are preserved, but actions are paused until a fresh check succeeds.", { exact: true })).toHaveCount(0);
    await expect(section(reception, "Follow-up source decision")
      .getByRole("button", { name: "Save source decision", exact: true })).toBeEnabled();
    await expect(staleExtension.getByRole("button", { name: "Extend Follow-up deadline", exact: true })).toBeEnabled();
    await reception.unroute("**/api/visits/" + alphaVisitId);

    // Close Hotel first: an open examination blocks the next admission
    // (capacity/extra-case confirmation gate); Golf is the visit left open.
    const hotelDetail = await request<Appointment>(owner, "/api/appointments/" + hotelVisit.appointment.id);
    const hotelCurrent = await request<Visit>(owner, "/api/visits/" + hotelVisit.visitId);
    await request(owner, "/api/visits/" + hotelVisit.visitId + "/complete", "POST", {
      examination_occurred: true,
      expected_appointment_revision: hotelDetail.revision,
      expected_visit_revision: hotelCurrent.revision,
    });

    console.log("US6_PHASE c6-lost-response-and-replacement");
    const india = await patient(owner, "India");
    const indiaVisit = await admitEmergency(owner, india);
    await owner.goto("/visits/" + indiaVisit.visitId);
    await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
    const markerA = (await request<Session>(owner, "/api/session")).data.session_marker;
    const cookieA = (await ownerContext.cookies()).map(entry => `${entry.name}=${entry.value}`).join("; ");
    const bContext = await browser.newContext({ baseURL: origin, locale: "en-US" });
    const b = await bContext.newPage();
    try {
      // The C6 logins share the runner source bucket (4 attempts/10 min);
      // reset only that synthetic bucket, mirroring activate().
      if (privateFixture(["clear-source"]) !== "SOURCE_RESET") throw new Error("Synthetic U-06 source reset unavailable");
      await login(b, ownerEmail, password);
      const markerB = (await request<Session>(b, "/api/session")).data.session_marker;
      const cookiesB = await bContext.cookies();
      const cookieB = cookiesB.map(entry => `${entry.name}=${entry.value}`).join("; ");
      expect(markerB !== markerA, "distinct session markers").toBe(true);
      expect(cookieB !== cookieA, "distinct session cookies").toBe(true);
      retainedDoctorContext = bContext;
      retainedDoctorPage = b;
      // Actual browser replacement: swap this context's cookies for B's after
      // capturing A's marker; the page still dispatches with marker A. The
      // Kilo replay below instead injects B's cookie at the wire via
      // route.fetch, because guarded recovery reads before it replays; the
      // two witnesses are distinct and neither substitutes for the other.
      await ownerContext.addCookies(cookiesB);
      const jarCookies = await ownerContext.cookies();
      for (const entry of cookiesB) {
        expect(jarCookies.find(cookie => cookie.name === entry.name)?.value === entry.value,
          "browser jar holds the replacement cookie").toBe(true);
      }
      let observedMarker = "";
      let observedCookies = "";
      await owner.route("**/api/visits/" + indiaVisit.visitId, async route => {
        if (route.request().method() === "PATCH") {
          observedMarker = route.request().headers()["x-carepulse-expected-session"] ?? "";
          observedCookies = route.request().headers()["cookie"] ?? "";
        }
        await route.continue();
      });
      await owner.getByLabel("Diagnosis", { exact: true }).fill("Synthetic replacement denied");
      await owner.getByRole("button", { name: "Save clinical documentation", exact: true }).click();
      await owner.waitForURL(origin + "/auth/login");
      expect(observedMarker === markerA, "wire marker is the initiating session").toBe(true);
      const sentCookies = Object.fromEntries(observedCookies.split("; ").map(pair => {
        const separator = pair.indexOf("=");
        return [pair.slice(0, separator), pair.slice(separator + 1)];
      }));
      for (const entry of cookiesB) {
        expect(sentCookies[entry.name] === entry.value,
          "wire cookie is the replacement cookie").toBe(true);
      }
      expect((await request<Visit>(b, "/api/visits/" + indiaVisit.visitId)).data.diagnosis ?? null).toBeNull();
      await owner.unroute("**/api/visits/" + indiaVisit.visitId);
      if (privateFixture(["clear-source"]) !== "SOURCE_RESET") throw new Error("Synthetic U-06 source reset unavailable");
      await login(owner, ownerEmail, password);
      const indiaDetail = await request<Appointment>(owner, "/api/appointments/" + indiaVisit.appointment.id);
      const indiaCurrent = await request<Visit>(owner, "/api/visits/" + indiaVisit.visitId);
      await request(owner, "/api/visits/" + indiaVisit.visitId + "/complete", "POST", {
        examination_occurred: true,
        expected_appointment_revision: indiaDetail.revision,
        expected_visit_revision: indiaCurrent.revision,
      });

      const julia = await patient(owner, "Julia");
      const juliaVisit = await admitEmergency(owner, julia);
      await owner.goto("/visits/" + juliaVisit.visitId);
      await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
      let suppressedCommits = 0;
      let juliaPatches = 0;
      owner.on("request", outgoing => {
        if (outgoing.method() === "PATCH" && outgoing.url().includes("/api/visits/" + juliaVisit.visitId)) juliaPatches += 1;
      });
      await owner.route("**/api/visits/" + juliaVisit.visitId, async route => {
        if (route.request().method() === "PATCH" && suppressedCommits === 0) {
          suppressedCommits += 1;
          const upstream = await route.fetch();
          expect(upstream.status()).toBe(200);
          await route.abort("failed");
        } else await route.continue();
      });
      await owner.getByLabel("Diagnosis", { exact: true }).fill("Synthetic committed lost response");
      await owner.getByRole("button", { name: "Save clinical documentation", exact: true }).click();
      await expect(owner.getByText("The outcome is not yet confirmed. Check the original request before making another change.", { exact: true })).toBeVisible();
      expect((await request<Visit>(owner, "/api/visits/" + juliaVisit.visitId)).data.diagnosis).toBe("Synthetic committed lost response");
      await owner.getByRole("button", { name: "Check original request", exact: true }).click();
      await expect(owner.getByText("Clinical documentation saved and verified.", { exact: true })).toBeVisible();
      expect(suppressedCommits).toBe(1);
      expect(juliaPatches).toBe(2);
      await owner.unroute("**/api/visits/" + juliaVisit.visitId);
      const juliaDetail = await request<Appointment>(owner, "/api/appointments/" + juliaVisit.appointment.id);
      const juliaCurrent = await request<Visit>(owner, "/api/visits/" + juliaVisit.visitId);
      await request(owner, "/api/visits/" + juliaVisit.visitId + "/complete", "POST", {
        examination_occurred: true,
        expected_appointment_revision: juliaDetail.revision,
        expected_visit_revision: juliaCurrent.revision,
      });

      const kilo = await patient(owner, "Kilo");
      const kiloVisit = await admitEmergency(owner, kilo);
      await owner.goto("/visits/" + kiloVisit.visitId);
      await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
      let kiloSuppressed = 0;
      let kiloReplayStatus = 0;
      await owner.route("**/api/visits/" + kiloVisit.visitId, async route => {
        const method = route.request().method();
        if (method === "PATCH" && kiloSuppressed === 0) {
          kiloSuppressed += 1;
          const upstream = await route.fetch();
          expect(upstream.status()).toBe(200);
          await route.abort("failed");
        } else if (method === "PATCH") {
          const upstream = await route.fetch({
            headers: { ...route.request().headers(), cookie: cookieB },
          });
          kiloReplayStatus = upstream.status();
          await route.fulfill({ response: upstream });
        } else await route.continue();
      });
      await owner.getByLabel("Diagnosis", { exact: true }).fill("Synthetic replay replacement");
      await owner.getByRole("button", { name: "Save clinical documentation", exact: true }).click();
      await expect(owner.getByText("The outcome is not yet confirmed. Check the original request before making another change.", { exact: true })).toBeVisible();
      const kiloCommitted = await request<Visit>(b, "/api/visits/" + kiloVisit.visitId);
      await owner.getByRole("button", { name: "Check original request", exact: true }).click();
      await owner.waitForURL(origin + "/auth/login");
      expect(kiloReplayStatus).toBe(401);
      expect((await request<Visit>(b, "/api/visits/" + kiloVisit.visitId)).data.diagnosis).toBe("Synthetic replay replacement");
      expect((await request<Visit>(b, "/api/visits/" + kiloVisit.visitId)).revision).toBe(kiloCommitted.revision);
      await owner.unroute("**/api/visits/" + kiloVisit.visitId);
      if (privateFixture(["clear-source"]) !== "SOURCE_RESET") throw new Error("Synthetic U-06 source reset unavailable");
      await login(owner, ownerEmail, password);
      const kiloDetail = await request<Appointment>(owner, "/api/appointments/" + kiloVisit.appointment.id);
      const kiloCurrent = await request<Visit>(owner, "/api/visits/" + kiloVisit.visitId);
      await request(owner, "/api/visits/" + kiloVisit.visitId + "/complete", "POST", {
        examination_occurred: true,
        expected_appointment_revision: kiloDetail.revision,
        expected_visit_revision: kiloCurrent.revision,
      });
      // TODO-081: actual browser-context replacement after the recovery
      // reconciliation has committed, before exact replay. The jar really
      // swaps to B's cookies; the replay still carries marker A and is
      // denied sanitized, restoring nothing from the lost response.
      const romeo = await patient(owner, "Romeo");
      const romeoVisit = await admitEmergency(owner, romeo);
      await owner.goto("/visits/" + romeoVisit.visitId);
      await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
      let romeoSuppressed = false;
      let romeoSwapped = false;
      let romeoReplayStatus = 0;
      let romeoReplayDispatches = 0;
      let romeoWireIsB = false;
      await owner.route("**/api/visits/" + romeoVisit.visitId, async route => {
        const method = route.request().method();
        if (method === "PATCH" && !romeoSuppressed) {
          romeoSuppressed = true;
          const upstream = await route.fetch();
          expect(upstream.status()).toBe(200);
          await route.abort("failed");
        } else if (method === "GET" && romeoSuppressed && !romeoSwapped) {
          // Recovery reconciliation read: answer it under the original
          // session first, then genuinely swap this context's jar to B so
          // only the exact replay that follows carries the replacement.
          const upstream = await route.fetch();
          expect(upstream.status()).toBe(200);
          await ownerContext.addCookies(cookiesB);
          romeoSwapped = true;
          await route.fulfill({ response: upstream });
        } else if (method === "PATCH") {
          romeoReplayDispatches += 1;
          const sent = route.request().headers()["cookie"] ?? "";
          romeoWireIsB = cookiesB.every(entry => sent.split("; ").includes(entry.name + "=" + entry.value));
          const upstream = await route.fetch();
          romeoReplayStatus = upstream.status();
          await route.fulfill({ response: upstream });
        } else await route.continue();
      });
      await owner.getByLabel("Diagnosis", { exact: true }).fill("Synthetic Romeo committed");
      await owner.getByRole("button", { name: "Save clinical documentation", exact: true }).click();
      await expect(owner.getByText("The outcome is not yet confirmed. Check the original request before making another change.", { exact: true })).toBeVisible();
      const romeoCommitted = await request<Visit>(b, "/api/visits/" + romeoVisit.visitId);
      expect(romeoCommitted.data.diagnosis).toBe("Synthetic Romeo committed");
      expect(romeoSwapped, "jar untouched before recovery reconciliation").toBe(false);
      const romeoOwnerCookies = await ownerContext.cookies();
      await owner.getByRole("button", { name: "Check original request", exact: true }).click();
      await owner.waitForURL(origin + "/auth/login");
      // Post-request continuity re-verification fences the replay before
      // dispatch under the swapped jar, or the dispatched replay is denied
      // 401 carrying the replacement cookie; either way no second effect.
      expect(romeoSwapped, "genuine jar swap happened during recovery").toBe(true);
      expect(romeoReplayDispatches === 0 || (romeoReplayStatus === 401 && romeoWireIsB),
        "replay fenced pre-dispatch or denied 401 on the wire").toBe(true);
      expect((await request<Visit>(b, "/api/visits/" + romeoVisit.visitId)).revision)
        .toBe(romeoCommitted.revision);
      await ownerContext.addCookies(romeoOwnerCookies);
      await owner.unroute("**/api/visits/" + romeoVisit.visitId);
      await owner.goto("/visits/" + romeoVisit.visitId);
      await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
      await expect(owner.getByLabel("Diagnosis", { exact: true })).toHaveValue("Synthetic Romeo committed");
      const romeoDetail = await request<Appointment>(owner, "/api/appointments/" + romeoVisit.appointment.id);
      const romeoCurrent = await request<Visit>(owner, "/api/visits/" + romeoVisit.visitId);
      await request(owner, "/api/visits/" + romeoVisit.visitId + "/complete", "POST", {
        examination_occurred: true,
        expected_appointment_revision: romeoDetail.data.revision,
        expected_visit_revision: romeoCurrent.revision,
      });

      // TODO-082: another authorized staff member's cookie cannot adopt the
      // owner's captured command at replay, even for the shared decision
      // PATCH family; the single committed effect remains unchanged.
      const sierra = await patient(owner, "Sierra");
      const sierraVisit = await admitEmergency(owner, sierra);
      const sierraDetail0 = await request<Appointment>(owner, "/api/appointments/" + sierraVisit.appointment.id);
      const sierraCurrent0 = await request<Visit>(owner, "/api/visits/" + sierraVisit.visitId);
      await request(owner, "/api/visits/" + sierraVisit.visitId + "/complete", "POST", {
        examination_occurred: true,
        expected_appointment_revision: sierraDetail0.data.revision,
        expected_visit_revision: sierraCurrent0.revision,
      });
      await owner.goto("/visits/" + sierraVisit.visitId);
      const sierraDecision = section(owner, "Follow-up source decision");
      await expect(sierraDecision).toBeVisible();
      await sierraDecision.getByLabel("Decision", { exact: true }).selectOption("OPTED_OUT");
      await sierraDecision.getByLabel("Reason", { exact: true }).fill("Synthetic Sierra decision");
      const receptionCookies = await receptionContext.cookies();
      let sierraSuppressed = false;
      let sierraSwapped = false;
      let sierraReplayStatus = 0;
      let sierraReplayDispatches = 0;
      let sierraWireIsReception = false;
      await owner.route("**/api/visits/" + sierraVisit.visitId, async route => {
        const method = route.request().method();
        if (method === "PATCH" && !sierraSuppressed) {
          sierraSuppressed = true;
          const upstream = await route.fetch();
          expect(upstream.status()).toBe(200);
          await route.abort("failed");
        } else if (method === "GET" && sierraSuppressed && !sierraSwapped) {
          // Genuine browser-jar replacement by another authorized staff
          // member after reconciliation, before exact replay (distinct
          // from Kilo's injected wire cookie, which stays a protocol proof).
          const upstream = await route.fetch();
          expect(upstream.status()).toBe(200);
          await ownerContext.addCookies(receptionCookies);
          sierraSwapped = true;
          await route.fulfill({ response: upstream });
        } else if (method === "PATCH") {
          sierraReplayDispatches += 1;
          const sent = route.request().headers()["cookie"] ?? "";
          sierraWireIsReception = receptionCookies.every(
            entry => sent.split("; ").includes(entry.name + "=" + entry.value));
          const upstream = await route.fetch();
          sierraReplayStatus = upstream.status();
          await route.fulfill({ response: upstream });
        } else await route.continue();
      });
      await sierraDecision.getByRole("button", { name: "Save source decision", exact: true }).click();
      await expect(sierraDecision.getByText("The outcome is not yet confirmed. Check the original request before making another change.", { exact: true })).toBeVisible();
      const sierraCommitted = (await request<Appointment>(owner, "/api/appointments/" + sierraVisit.appointment.id)).data;
      expect(sierraCommitted.decision_control?.kind).toBe("OPTED_OUT");
      const sierraOwnerCookies = await ownerContext.cookies();
      await sierraDecision.getByRole("button", { name: "Check original request", exact: true }).click();
      await owner.waitForURL(origin + "/auth/login");
      expect(sierraSwapped, "other-staff jar swap happened during recovery").toBe(true);
      expect(sierraReplayDispatches === 0 || (sierraReplayStatus === 401 && sierraWireIsReception),
        "replay fenced pre-dispatch or denied 401 on the wire").toBe(true);
      const sierraAfter = (await request<Appointment>(owner, "/api/appointments/" + sierraVisit.appointment.id)).data;
      expect(sierraAfter.decision_control?.kind).toBe("OPTED_OUT");
      expect(sierraAfter.decision_control?.source_decision_revision)
        .toBe(sierraCommitted.decision_control?.source_decision_revision);
      await ownerContext.addCookies(sierraOwnerCookies);
      await owner.unroute("**/api/visits/" + sierraVisit.visitId);
    } finally {
      // Retained for the concurrent-doctor-overlap phase below: this is a
      // distinct authenticated Doctor session, not a copied-cookie context.
      // Closed after that phase (or by the outer finally on early failure).
    }

    console.log("US6_PHASE concurrent-doctor-overlap");
    // C1: two legitimate sessions of the single Doctor account (the MVP has
    // one Doctor per tenant) drive one continuous editor sequence: disjoint
    // writes survive, the first overlap keeps the authored edit unresolved,
    // zero PATCH fires while it is unresolved, and the eventual PATCH sends
    // exactly the chosen keys (explicit null for an intentional clear).
    const lima = await patient(owner, "Lima");
    const limaVisit = await admitEmergency(owner, lima);
    await owner.goto("/visits/" + limaVisit.visitId);
    await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
    const limaB = retainedDoctorPage;
    if (!limaB) throw new Error("Synthetic second Doctor session unavailable");
    try {
      // Distinct authenticated session of the same single Doctor account
      // (India B login; marker distinctness proven there and rechecked
      // here in memory only). Sharing owner cookies would be one session.
      const limaMarkerB = (await request<Session>(limaB, "/api/session")).data.session_marker;
      const limaMarkerA = (await request<Session>(owner, "/api/session")).data.session_marker;
      expect(limaMarkerB !== limaMarkerA, "distinct Doctor session markers").toBe(true);
      await limaB.goto("/visits/" + limaVisit.visitId);
      await expect(limaB.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
      await owner.getByLabel("Diagnosis", { exact: true }).fill("Synthetic Lima A diagnosis");
      await limaB.getByLabel("Findings", { exact: true }).fill("Synthetic Lima B finding");
      await limaB.getByRole("button", { name: "Save clinical documentation", exact: true }).click();
      await expect(limaB.getByText("Clinical documentation saved and verified.", { exact: true })).toBeVisible();
      const limaPatches: Array<Record<string, unknown>> = [];
      owner.on("request", outgoing => {
        if (outgoing.method() === "PATCH" && outgoing.url().includes("/api/visits/" + limaVisit.visitId)) {
          limaPatches.push(outgoing.postDataJSON());
        }
      });
      await owner.getByRole("button", { name: "Refresh visit", exact: true }).click();
      await expect(owner.getByLabel("Diagnosis", { exact: true })).toHaveValue("Synthetic Lima A diagnosis");
      await expect(owner.getByLabel("Findings", { exact: true })).toHaveValue("Synthetic Lima B finding");
      await limaB.getByRole("button", { name: "Refresh visit", exact: true }).click();
      await expect(limaB.getByLabel("Findings", { exact: true })).toHaveValue("Synthetic Lima B finding");
      await limaB.getByLabel("Diagnosis", { exact: true }).fill("Synthetic Lima B diagnosis");
      await limaB.getByRole("button", { name: "Save clinical documentation", exact: true }).click();
      await expect(limaB.getByText("Clinical documentation saved and verified.", { exact: true })).toBeVisible();
      await owner.getByRole("button", { name: "Refresh visit", exact: true }).click();
      await expect(owner.getByText("Review conflicting clinical edits", { exact: true })).toBeVisible();
      await submitFormContaining(owner, "Save clinical documentation");
      await owner.waitForTimeout(500);
      expect(limaPatches.length, "no PATCH while conflict unresolved").toBe(0);
      const limaRevBefore = await request<Visit>(owner, "/api/visits/" + limaVisit.visitId);
      await owner.getByRole("button", { name: "Keep my edit", exact: true }).click();
      await owner.getByRole("button", { name: "Save clinical documentation", exact: true }).click();
      await expect(owner.getByText("Clinical documentation saved and verified.", { exact: true })).toBeVisible();
      expect(limaPatches.length).toBe(1);
      expect(Object.keys(limaPatches[0]).sort()).toEqual(["diagnosis", "expected_visit_revision"]);
      expect(limaPatches[0].expected_visit_revision).toBe(limaRevBefore.revision);
      expect(limaPatches[0].diagnosis).toBe("Synthetic Lima A diagnosis");
      const limaRead = (await request<Visit>(owner, "/api/visits/" + limaVisit.visitId)).data;
      expect(limaRead.diagnosis).toBe("Synthetic Lima A diagnosis");
      expect(limaRead.findings).toBe("Synthetic Lima B finding");
      // A second overlap resolved with "Use current value", then an
      // intentional clear of the other Doctor's disjoint field. A authors a
      // fresh diagnosis edit, and B refreshes first so its save carries the
      // current revision (A saved meanwhile).
      await owner.getByLabel("Diagnosis", { exact: true }).fill("Synthetic Lima A diagnosis 2");
      await limaB.getByRole("button", { name: "Refresh visit", exact: true }).click();
      await expect(limaB.getByLabel("Diagnosis", { exact: true })).toHaveValue("Synthetic Lima A diagnosis");
      await limaB.getByLabel("Diagnosis", { exact: true }).fill("Synthetic Lima B diagnosis 2");
      await limaB.getByRole("button", { name: "Save clinical documentation", exact: true }).click();
      await expect(limaB.getByText("Clinical documentation saved and verified.", { exact: true })).toBeVisible();
      await owner.getByRole("button", { name: "Refresh visit", exact: true }).click();
      await expect(owner.getByText("Review conflicting clinical edits", { exact: true })).toBeVisible();
      await owner.getByRole("button", { name: "Use current value", exact: true }).click();
      await expect(owner.getByLabel("Diagnosis", { exact: true })).toHaveValue("Synthetic Lima B diagnosis 2");
      await owner.getByLabel("Findings", { exact: true }).fill("");
      const limaRevBeforeClear = await request<Visit>(owner, "/api/visits/" + limaVisit.visitId);
      await owner.getByRole("button", { name: "Save clinical documentation", exact: true }).click();
      await expect(owner.getByText("Clinical documentation saved and verified.", { exact: true })).toBeVisible();
      expect(limaPatches.length).toBe(2);
      expect(Object.keys(limaPatches[1]).sort()).toEqual(["expected_visit_revision", "findings"]);
      expect(Number.isSafeInteger(limaPatches[1].expected_visit_revision), "numeric clear revision").toBe(true);
      expect(limaPatches[1].expected_visit_revision).toBe(limaRevBeforeClear.revision);
      expect(limaPatches[1].findings).toBeNull();
      const limaFinal = await request<Visit>(owner, "/api/visits/" + limaVisit.visitId);
      expect(limaFinal.data.diagnosis).toBe("Synthetic Lima B diagnosis 2");
      expect(limaFinal.data.findings ?? null).toBeNull();
      // Durable actor audit alongside exact numeric revisions, changed
      // fields and persisted clinical values (read-only fixture witness).
      const limaAudit = JSON.parse(privateFixture([
        "observe-us6-clinical-audit", session.organization_id, limaVisit.visitId,
      ])) as Array<{
        revision: number; actor_staff_id: string; actor_role: string;
        old_values: Record<string, unknown>; new_values: Record<string, unknown>;
      }>;
      expect(limaAudit.length).toBeGreaterThanOrEqual(4);
      expect(limaAudit.every(row => row.actor_staff_id === session.id &&
        row.actor_role === "DOCTOR_OWNER"), "every clinical revision actor").toBe(true);
      const limaRevisions = limaAudit.map(row => row.revision);
      expect(limaRevisions.every((value, index) =>
        Number.isSafeInteger(value) && (index === 0 || value > limaRevisions[index - 1])),
      "audit revisions strictly increasing").toBe(true);
      expect(limaRevisions[limaRevisions.length - 1]).toBe(limaFinal.revision);
      expect(limaAudit.some(row => row.new_values.diagnosis === "Synthetic Lima B diagnosis 2"),
        "audited persisted diagnosis").toBe(true);
      expect(limaAudit.some(row => row.new_values.diagnosis === "Synthetic Lima A diagnosis" &&
        row.old_values.diagnosis === "Synthetic Lima B diagnosis"),
        "audited changed field with old and new values").toBe(true);
      expect(limaAudit[limaAudit.length - 1].new_values.findings ?? null).toBeNull();
      expect(limaAudit[limaAudit.length - 1].old_values.findings).toBe("Synthetic Lima B finding");
    } finally {
      await retainedDoctorContext?.close();
      retainedDoctorContext = null;
      retainedDoctorPage = null;
    }
    const limaDetail = await request<Appointment>(owner, "/api/appointments/" + limaVisit.appointment.id);
    const limaCurrent = await request<Visit>(owner, "/api/visits/" + limaVisit.visitId);
    await request(owner, "/api/visits/" + limaVisit.visitId + "/complete", "POST", {
      examination_occurred: true,
      expected_appointment_revision: limaDetail.revision,
      expected_visit_revision: limaCurrent.revision,
    });

    console.log("US6_PHASE loader-timeout-denial-late-response");
    // C4: a genuinely held deadline on refresh locks mutations under the
    // retained draft; a definitive 401 clears protected state; a superseded
    // late response cannot overwrite the newer verified read.
    const mike = await patient(owner, "Mike");
    const mikeVisit = await admitEmergency(owner, mike);
    await owner.goto("/visits/" + mikeVisit.visitId);
    await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
    await owner.getByLabel("Diagnosis", { exact: true }).fill("Synthetic Mike draft");
    let releaseMike: () => void = () => undefined;
    const mikeHold = new Promise<void>(resolve => { releaseMike = resolve; });
    let mikeMutations = 0;
    owner.on("request", outgoing => {
      if (["POST", "PATCH"].includes(outgoing.method()) &&
          outgoing.url().includes("/api/visits/" + mikeVisit.visitId)) mikeMutations += 1;
    });
    await owner.route("**/api/visits/" + mikeVisit.visitId, async route => {
      if (route.request().method() !== "GET") { await route.continue(); return; }
      await mikeHold;
      await route.continue().catch(() => undefined);
    });
    await owner.getByRole("button", { name: "Refresh visit", exact: true }).click();
    await expect(owner.getByText("This visit could not be revalidated, so it may be out of date. The last verified facts and any unsaved draft are preserved, but actions are paused until a fresh check succeeds.", { exact: true }))
      .toBeVisible({ timeout: 20_000 });
    await expect(owner.getByLabel("Diagnosis", { exact: true })).toHaveValue("Synthetic Mike draft");
    await expect(owner.getByRole("button", { name: "Save clinical documentation", exact: true })).toBeDisabled();
    await submitFormContaining(owner, "Save clinical documentation");
    await owner.waitForTimeout(500);
    expect(mikeMutations).toBe(0);
    releaseMike();
    await owner.unroute("**/api/visits/" + mikeVisit.visitId);
    await owner.getByRole("button", { name: "Revalidate visit", exact: true }).click();
    await expect(owner.getByText("This visit could not be revalidated, so it may be out of date. The last verified facts and any unsaved draft are preserved, but actions are paused until a fresh check succeeds.", { exact: true })).toHaveCount(0);
    await expect(owner.getByRole("button", { name: "Save clinical documentation", exact: true })).toBeEnabled();
    await owner.getByRole("button", { name: "Save clinical documentation", exact: true }).click();
    await expect(owner.getByText("Clinical documentation saved and verified.", { exact: true })).toBeVisible();
    expect(mikeMutations).toBe(1);
    // Definitive denial on refresh clears protected state and drafts.
    await owner.route("**/api/visits/" + mikeVisit.visitId, async route => {
      if (route.request().method() !== "GET") { await route.continue(); return; }
      await route.fulfill({ status: 401, contentType: "application/json",
        body: JSON.stringify({ error: { code: "UNAUTHENTICATED", message: "Synthetic denial", request_id: randomUUID() } }) });
    });
    await owner.getByRole("button", { name: "Refresh visit", exact: true }).click();
    // A 401 is definitive: the shell treats it as session loss, clears
    // protected state and replaces to login; no stale editor survives.
    await owner.waitForURL(origin + "/auth/login");
    await expect(owner.getByLabel("Diagnosis", { exact: true })).toHaveCount(0);
    await owner.unroute("**/api/visits/" + mikeVisit.visitId);
    // The fabricated 401 did not invalidate the real session cookie, so
    // recovery is a fresh coherent entry (a new login POST would also trip
    // the per-identity throttle bucket).
    await owner.goto("/visits/" + mikeVisit.visitId);
    await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
    // Late-response order: hold the first refresh, save from a second page
    // in the same context, refresh again successfully, then release the
    // stale held response. It must not overwrite the newer verified read.
    let releaseLate: () => void = () => undefined;
    const lateHold = new Promise<void>(resolve => { releaseLate = resolve; });
    let lateHeld = false;
    await owner.route("**/api/visits/" + mikeVisit.visitId, async route => {
      if (route.request().method() !== "GET" || lateHeld) { await route.continue(); return; }
      lateHeld = true;
      const captured = await route.fetch();
      await lateHold;
      await route.fulfill({ response: captured }).catch(() => undefined);
    });
    await owner.getByRole("button", { name: "Refresh visit", exact: true }).click();
    await expect.poll(() => lateHeld).toBe(true);
    const mikeSecond = await ownerContext.newPage();
    await mikeSecond.goto("/visits/" + mikeVisit.visitId);
    await expect(mikeSecond.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
    await mikeSecond.getByLabel("Diagnosis", { exact: true }).fill("Synthetic Mike changed");
    await mikeSecond.getByRole("button", { name: "Save clinical documentation", exact: true }).click();
    await expect(mikeSecond.getByText("Clinical documentation saved and verified.", { exact: true })).toBeVisible();
    await owner.getByRole("button", { name: "Refresh visit", exact: true }).click();
    await expect(owner.getByLabel("Diagnosis", { exact: true })).toHaveValue("Synthetic Mike changed");
    releaseLate();
    await owner.waitForTimeout(500);
    await expect(owner.getByLabel("Diagnosis", { exact: true })).toHaveValue("Synthetic Mike changed");
    await owner.unroute("**/api/visits/" + mikeVisit.visitId);
    await mikeSecond.close();
    // TODO-087: genuine history return is observed (persisted or not) and
    // the Visit must reauthorize before any protected content returns.
    console.log("US6_PHASE bfcache-reauthorization");
    await persistedHistoryReturn(owner);
    await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
    expect((await request<Session>(owner, "/api/session")).data.role).toBe("DOCTOR_OWNER");
    await owner.goto("/visits/" + mikeVisit.visitId);
    await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
    // Definitive linked-identity mismatch: the owning Appointment suddenly
    // names a different Patient. Identity, draft and actions are cleared
    // to the generic unavailable state — never a stale-locked editor.
    await owner.getByLabel("Diagnosis", { exact: true }).fill("Synthetic Mike mismatch draft");
    await owner.route("**/api/appointments/" + mikeVisit.appointment.id, async route => {
      if (route.request().method() !== "GET") { await route.continue(); return; }
      const upstream = await route.fetch();
      const payload = await upstream.json() as { data: { patient_id: string } };
      payload.data.patient_id = randomUUID();
      await route.fulfill({ status: upstream.status(), contentType: "application/json", body: JSON.stringify(payload) });
    });
    await owner.getByRole("button", { name: "Refresh visit", exact: true }).click();
    await expect(owner.getByText("This visit is unavailable.", { exact: true })).toBeVisible();
    await expect(owner.getByLabel("Diagnosis", { exact: true })).toHaveCount(0);
    await owner.unroute("**/api/appointments/" + mikeVisit.appointment.id);
    await owner.getByRole("button", { name: "Check visit again", exact: true }).click();
    await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
    await expect(owner.getByLabel("Diagnosis", { exact: true })).toHaveValue("Synthetic Mike changed");
    const mikeDetail = await request<Appointment>(owner, "/api/appointments/" + mikeVisit.appointment.id);
    const mikeCurrent = await request<Visit>(owner, "/api/visits/" + mikeVisit.visitId);
    await request(owner, "/api/visits/" + mikeVisit.visitId + "/complete", "POST", {
      examination_occurred: true,
      expected_appointment_revision: mikeDetail.revision,
      expected_visit_revision: mikeCurrent.revision,
    });

    console.log("US6_PHASE terminal-gate-matrix");
    // C3: only the gate-authorized intent may advance. Both terminal
    // submissions are attempted during the held continuation and again
    // after release (prepopulated input, then the other intent) with zero
    // terminal requests; exactly one correctly revisioned request follows
    // fresh input and an explicit submit for the requested intent.
    const gateCombo = async (suffix: string, intent: "complete" | "cancel", via: "save" | "discard") => {
      const record = await patient(owner, suffix);
      const admitted = await admitEmergency(owner, record);
      await owner.goto("/visits/" + admitted.visitId);
      await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
      await owner.getByLabel("Diagnosis", { exact: true }).fill("Synthetic " + suffix + " draft");
      const terminalPosts: Array<{ path: string; body: Record<string, unknown> }> = [];
      owner.on("request", outgoing => {
        if (outgoing.method() === "POST" &&
            (outgoing.url().endsWith("/complete") || outgoing.url().endsWith("/cancel-exceptional")) &&
            outgoing.url().includes(admitted.visitId)) {
          terminalPosts.push({
            path: new URL(outgoing.url()).pathname,
            body: outgoing.postDataJSON(),
          });
        }
      });
      const attestationBox = owner.getByLabel("I confirm the examination actually occurred.", { exact: true });
      const cancelReason = owner.getByLabel("Reason for exceptional cancellation", { exact: true });
      await attestationBox.check();
      await cancelReason.fill("Synthetic stale gate reason");
      const terminalButton = intent === "complete" ? "Complete visit" : "Cancel visit exceptionally";
      await owner.getByRole("button", { name: terminalButton, exact: true }).click();
      await expect(owner.getByRole("heading", { name: "Unsaved clinical changes", exact: true })).toBeVisible();
      await owner.getByRole("button", { name: "Return to editing", exact: true }).click();
      await expect(owner.getByRole("heading", { name: "Unsaved clinical changes", exact: true })).toHaveCount(0);
      await expect(owner.getByLabel("Diagnosis", { exact: true })).toHaveValue("Synthetic " + suffix + " draft");
      await expect(attestationBox).not.toBeChecked();
      await expect(cancelReason).toHaveValue("");
      await owner.getByRole("button", { name: terminalButton, exact: true }).click();
      await expect(owner.getByRole("heading", { name: "Unsaved clinical changes", exact: true })).toBeVisible();
      let releaseGate: () => void = () => undefined;
      const gateHold = new Promise<void>(resolve => { releaseGate = resolve; });
      let gateHeld = false;
      let gateVisitGets = 0;
      await owner.route("**/api/visits/" + admitted.visitId, async route => {
        if (route.request().method() !== "GET" || gateHeld) { await route.continue(); return; }
        gateVisitGets += 1;
        // Distinguish receipt-verification GETs from the continuation GET:
        // a save continuation first performs its verify readback (GET 1,
        // let through); the composed continuation read is GET 2 and is
        // the request held here. Discard has no verify readback.
        const continuationGet = via === "save" ? 2 : 1;
        if (gateVisitGets !== continuationGet) { await route.continue(); return; }
        gateHeld = true;
        await gateHold;
        await route.continue().catch(() => undefined);
      });
      await owner.getByRole("button", { name: via === "save" ? "Save and continue" : "Discard and continue", exact: true }).click();
      await expect.poll(() => gateHeld).toBe(true);
      await submitFormContaining(owner, "Complete visit");
      await submitFormContaining(owner, "Cancel visit exceptionally");
      await owner.waitForTimeout(500);
      expect(terminalPosts.length, "zero terminal posts during held continuation").toBe(0);
      releaseGate();
      await expect(owner.getByRole("heading", { name: "Unsaved clinical changes", exact: true })).toHaveCount(0);
      // The continuation focuses only the originally requested confirmation.
      if (intent === "complete") await expect(attestationBox).toBeFocused();
      else await expect(cancelReason).toBeFocused();
      // Only the requested confirmation is exposed after continuation; the
      // other intent cannot silently replace it.
      if (intent === "complete") await expect(cancelReason).toHaveCount(0);
      else await expect(attestationBox).toHaveCount(0);
      // Fresh input is required: the pre-gate attestation/reason were
      // invalidated, and submitting now dispatches nothing.
      if (intent === "complete") {
        await expect(attestationBox).not.toBeChecked();
        await submitFormContaining(owner, "Complete visit");
      } else {
        await expect(cancelReason).toHaveValue("");
        await submitFormContaining(owner, "Cancel visit exceptionally");
      }
      await owner.waitForTimeout(500);
      expect(terminalPosts.length, "zero terminal posts before fresh input").toBe(0);
      // Every combination submits the originally selected terminal intent,
      // exactly once, with exact numeric revisions and fresh input.
      const freshReason = "Synthetic " + suffix + " gate cancellation";
      if (intent === "complete") await attestationBox.check();
      else await cancelReason.fill(freshReason);
      const revDetail = (await request<Appointment>(owner, "/api/appointments/" + admitted.appointment.id)).data;
      const revVisit = await request<Visit>(owner, "/api/visits/" + admitted.visitId);
      await owner.getByRole("button", { name: terminalButton, exact: true }).click();
      await expect(owner.getByText(intent === "complete"
        ? "Visit completed and verified."
        : "Visit exceptionally cancelled and verified. History is retained.", { exact: true }).first()).toBeVisible();
      expect(terminalPosts.length).toBe(1);
      expect(terminalPosts[0].path).toBe(
        "/api/visits/" + admitted.visitId + (intent === "complete" ? "/complete" : "/cancel-exceptional"));
      expect(terminalPosts[0].body.expected_appointment_revision).toBe(revDetail.revision);
      expect(terminalPosts[0].body.expected_visit_revision).toBe(revVisit.revision);
      if (intent === "complete") expect(terminalPosts[0].body.examination_occurred).toBe(true);
      else expect(terminalPosts[0].body.reason).toBe(freshReason);
      const settled = (await request<Visit>(owner, "/api/visits/" + admitted.visitId)).data;
      if (via === "save") expect(settled.diagnosis).toBe("Synthetic " + suffix + " draft");
      else expect(settled.diagnosis ?? null).toBeNull();
      await owner.unroute("**/api/visits/" + admitted.visitId);
    };
    await gateCombo("November", "complete", "save");
    await gateCombo("Oscar", "complete", "discard");
    await gateCombo("Papa", "cancel", "save");
    await gateCombo("Quebec", "cancel", "discard");
    {
      // Coherent Visit/owning Appointment revisions: a continuation read
      // whose owning Appointment revision disagrees with the Visit never
      // arms the confirmation and stays stale-locked with zero terminal POST.
      const zephyr = await patient(owner, "Zephyr");
      const zephyrVisit = await admitEmergency(owner, zephyr);
      await owner.goto("/visits/" + zephyrVisit.visitId);
      await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
      await owner.getByLabel("Diagnosis", { exact: true }).fill("Synthetic Zephyr incoherent draft");
      let zephyrPosts = 0;
      owner.on("request", outgoing => {
        if (outgoing.method() === "POST" &&
            (outgoing.url().endsWith("/complete") || outgoing.url().endsWith("/cancel-exceptional")) &&
            outgoing.url().includes(zephyrVisit.visitId)) zephyrPosts += 1;
      });
      await owner.route("**/api/appointments/" + zephyrVisit.appointment.id, async route => {
        if (route.request().method() !== "GET") { await route.continue(); return; }
        const upstream = await route.fetch();
        const payload = await upstream.json() as { data: { revision: number } };
        payload.data.revision = payload.data.revision + 7;
        await route.fulfill({ status: upstream.status(), contentType: "application/json",
          body: JSON.stringify(payload) });
      });
      await owner.getByRole("button", { name: "Complete visit", exact: true }).click();
      await expect(owner.getByRole("heading", { name: "Unsaved clinical changes", exact: true })).toBeVisible();
      await owner.getByRole("button", { name: "Discard and continue", exact: true }).click();
      await expect(owner.getByText(
        "The visit changed since it was loaded. Review the current facts and confirm again.",
        { exact: true }).first()).toBeVisible();
      await expect(owner.getByRole("heading", { name: "Unsaved clinical changes", exact: true })).toHaveCount(0);
      await expect(owner.getByRole("button", { name: "Complete visit", exact: true })).toBeDisabled();
      await expect(owner.getByLabel("I confirm the examination actually occurred.", { exact: true })).not.toBeChecked();
      await submitFormContaining(owner, "Complete visit");
      await submitFormContaining(owner, "Cancel visit exceptionally");
      await owner.waitForTimeout(500);
      expect(zephyrPosts, "zero terminal posts from incoherent revisions").toBe(0);
      await owner.unroute("**/api/appointments/" + zephyrVisit.appointment.id);
      await owner.getByRole("button", { name: "Revalidate visit", exact: true }).click();
      await expect(owner.getByRole("button", { name: "Complete visit", exact: true })).toBeEnabled();
      // Release the examination slot lawfully so later admissions in this
      // shared clinic are not capacity-blocked by this witness.
      const zephyrDetail = await request<Appointment>(owner, "/api/appointments/" + zephyrVisit.appointment.id);
      const zephyrCurrent = await request<Visit>(owner, "/api/visits/" + zephyrVisit.visitId);
      await request(owner, "/api/visits/" + zephyrVisit.visitId + "/complete", "POST", {
        examination_occurred: true,
        expected_appointment_revision: zephyrDetail.data.revision,
        expected_visit_revision: zephyrCurrent.revision,
      });
      expect((await request<Visit>(owner, "/api/visits/" + zephyrVisit.visitId)).data.status).toBe("Completed");
    }

    console.log("US6_PHASE terminal-gate-variants");
    // TODO-051/054: abandonment during a held continuation, unknown save
    // outcome, and a concurrent terminal change landing during the hold.
    {
      const uniform = await patient(owner, "Uniform");
      const uniformVisit = await admitEmergency(owner, uniform);
      await owner.goto("/visits/" + uniformVisit.visitId);
      await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
      await owner.getByLabel("Diagnosis", { exact: true }).fill("Synthetic Uniform draft");
      const uniformPosts: string[] = [];
      owner.on("request", outgoing => {
        if (outgoing.method() === "POST" && outgoing.url().includes(uniformVisit.visitId) &&
            (outgoing.url().endsWith("/complete") || outgoing.url().endsWith("/cancel-exceptional"))) {
          uniformPosts.push(outgoing.url());
        }
      });
      await owner.getByLabel("I confirm the examination actually occurred.", { exact: true }).check();
      await owner.getByRole("button", { name: "Complete visit", exact: true }).click();
      await expect(owner.getByRole("heading", { name: "Unsaved clinical changes", exact: true })).toBeVisible();
      let releaseUniform: () => void = () => undefined;
      const uniformHold = new Promise<void>(resolve => { releaseUniform = resolve; });
      let uniformHeld = false;
      await owner.route("**/api/visits/" + uniformVisit.visitId, async route => {
        if (route.request().method() !== "GET" || uniformHeld) { await route.continue(); return; }
        uniformHeld = true;
        await uniformHold;
        await route.continue().catch(() => undefined);
      });
      await owner.getByRole("button", { name: "Save and continue", exact: true }).click();
      // The first held GET is the save's verify readback; abandoning here
      // must fence the continuation even though the save then confirms.
      await expect.poll(() => uniformHeld).toBe(true);
      await owner.getByRole("button", { name: "Return to editing", exact: true }).click();
      await expect(owner.getByRole("heading", { name: "Unsaved clinical changes", exact: true })).toHaveCount(0);
      releaseUniform();
      await expect(owner.getByText("Clinical documentation saved and verified.", { exact: true })).toBeVisible();
      await owner.waitForTimeout(500);
      await expect(owner.getByLabel("I confirm the examination actually occurred.", { exact: true })).not.toBeFocused();
      await expect(owner.getByLabel("Reason for exceptional cancellation", { exact: true })).not.toBeFocused();
      expect(uniformPosts).toEqual([]);
      expect((await request<Visit>(owner, "/api/visits/" + uniformVisit.visitId)).data.diagnosis)
        .toBe("Synthetic Uniform draft");
      await owner.unroute("**/api/visits/" + uniformVisit.visitId);
      // Abandonment fenced the continuation refresh, so the displayed
      // revision is pre-save; a fresh read must publish before submitting.
      await owner.getByRole("button", { name: "Refresh visit", exact: true }).click();
      await expect(owner.getByLabel("I confirm the examination actually occurred.", { exact: true })).toBeEnabled();
      await owner.getByLabel("I confirm the examination actually occurred.", { exact: true }).check();
      await owner.getByRole("button", { name: "Complete visit", exact: true }).click();
      await expect(owner.getByText("Visit completed and verified.", { exact: true }).first()).toBeVisible();
      expect(uniformPosts.length).toBe(1);
    }
    {
      const victor = await patient(owner, "Victor");
      const victorVisit = await admitEmergency(owner, victor);
      await owner.goto("/visits/" + victorVisit.visitId);
      await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
      await owner.getByLabel("Diagnosis", { exact: true }).fill("Synthetic Victor draft");
      const victorPosts: string[] = [];
      owner.on("request", outgoing => {
        if (outgoing.method() === "POST" && outgoing.url().includes(victorVisit.visitId) &&
            (outgoing.url().endsWith("/complete") || outgoing.url().endsWith("/cancel-exceptional"))) {
          victorPosts.push(outgoing.url());
        }
      });
      let victorSuppressed = false;
      await owner.route("**/api/visits/" + victorVisit.visitId, async route => {
        if (route.request().method() === "PATCH" && !victorSuppressed) {
          victorSuppressed = true;
          const upstream = await route.fetch();
          expect(upstream.status()).toBe(200);
          await route.abort("failed");
        } else await route.continue();
      });
      await owner.getByRole("button", { name: "Cancel visit exceptionally", exact: true }).click();
      await expect(owner.getByRole("heading", { name: "Unsaved clinical changes", exact: true })).toBeVisible();
      await owner.getByRole("button", { name: "Save and continue", exact: true }).click();
      await expect(owner.getByText("The clinical save was not confirmed. Your draft is preserved; resolve the save before any terminal action.", { exact: true })).toBeVisible();
      await expect(owner.getByRole("heading", { name: "Unsaved clinical changes", exact: true })).toBeVisible();
      expect(victorPosts).toEqual([]);
      await owner.getByRole("button", { name: "Return to editing", exact: true }).click();
      await expect(owner.getByRole("heading", { name: "Unsaved clinical changes", exact: true })).toHaveCount(0);
      await expect(owner.getByRole("button", { name: "Check original request", exact: true })).toBeVisible();
      await owner.getByRole("button", { name: "Check original request", exact: true }).click();
      await expect(owner.getByText("Clinical documentation saved and verified.", { exact: true })).toBeVisible();
      expect(victorPosts).toEqual([]);
      await owner.unroute("**/api/visits/" + victorVisit.visitId);
      await owner.getByRole("button", { name: "Refresh visit", exact: true }).click();
      await expect(owner.getByLabel("Reason for exceptional cancellation", { exact: true })).toBeEnabled();
      await owner.getByLabel("Reason for exceptional cancellation", { exact: true })
        .fill("Synthetic Victor gate cancellation");
      await owner.getByRole("button", { name: "Cancel visit exceptionally", exact: true }).click();
      await expect(owner.getByText("Visit exceptionally cancelled and verified. History is retained.", { exact: true }).first()).toBeVisible();
      expect(victorPosts.length).toBe(1);
      expect((await request<Visit>(owner, "/api/visits/" + victorVisit.visitId)).data.diagnosis)
        .toBe("Synthetic Victor draft");
    }
    {
      const whiskey = await patient(owner, "Whiskey");
      const whiskeyVisit = await admitEmergency(owner, whiskey);
      await owner.goto("/visits/" + whiskeyVisit.visitId);
      await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
      await owner.getByLabel("Diagnosis", { exact: true }).fill("Synthetic Whiskey draft");
      const whiskeyPosts: string[] = [];
      owner.on("request", outgoing => {
        if (outgoing.method() === "POST" && outgoing.url().includes(whiskeyVisit.visitId) &&
            (outgoing.url().endsWith("/complete") || outgoing.url().endsWith("/cancel-exceptional"))) {
          whiskeyPosts.push(outgoing.url());
        }
      });
      await owner.getByLabel("I confirm the examination actually occurred.", { exact: true }).check();
      await owner.getByRole("button", { name: "Complete visit", exact: true }).click();
      await expect(owner.getByRole("heading", { name: "Unsaved clinical changes", exact: true })).toBeVisible();
      let releaseWhiskey: () => void = () => undefined;
      const whiskeyHold = new Promise<void>(resolve => { releaseWhiskey = resolve; });
      let whiskeyHeld = false;
      await owner.route("**/api/visits/" + whiskeyVisit.visitId, async route => {
        if (route.request().method() !== "GET" || whiskeyHeld) { await route.continue(); return; }
        whiskeyHeld = true;
        await whiskeyHold;
        await route.continue().catch(() => undefined);
      });
      await owner.getByRole("button", { name: "Discard and continue", exact: true }).click();
      await expect.poll(() => whiskeyHeld).toBe(true);
      const whiskeyDetail = (await request<Appointment>(owner, "/api/appointments/" + whiskeyVisit.appointment.id)).data;
      const whiskeyCurrent = await request<Visit>(owner, "/api/visits/" + whiskeyVisit.visitId);
      await request(owner, "/api/visits/" + whiskeyVisit.visitId + "/complete", "POST", {
        examination_occurred: true,
        expected_appointment_revision: whiskeyDetail.revision,
        expected_visit_revision: whiskeyCurrent.revision,
      });
      whiskeyPosts.length = 0;
      releaseWhiskey();
      await expect(owner.getByRole("heading", { name: "Unsaved clinical changes", exact: true })).toHaveCount(0);
      await expect(owner.getByRole("heading", { name: "Recorded outcome", exact: true })).toBeVisible();
      await expect(owner.getByText("Visit completed and verified.", { exact: true }).first()).toBeVisible();
      await expect(owner.getByLabel("I confirm the examination actually occurred.", { exact: true })).toHaveCount(0);
      expect(whiskeyPosts).toEqual([]);
      expect((await request<Visit>(owner, "/api/visits/" + whiskeyVisit.visitId)).data.status).toBe("Completed");
      await owner.unroute("**/api/visits/" + whiskeyVisit.visitId);
    }
    {
      // TODO-054: authority loss lands while the terminal continuation GET
      // is held. The released response cannot revive the gate, dispatch a
      // terminal request, or restore the draft under the lost session.
      const xray = await patient(owner, "Xray");
      const xrayVisit = await admitEmergency(owner, xray);
      await owner.goto("/visits/" + xrayVisit.visitId);
      await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
      await owner.getByLabel("Diagnosis", { exact: true }).fill("Synthetic Xray draft");
      const xrayPosts: string[] = [];
      owner.on("request", outgoing => {
        if (outgoing.method() === "POST" && outgoing.url().includes(xrayVisit.visitId) &&
            (outgoing.url().endsWith("/complete") || outgoing.url().endsWith("/cancel-exceptional"))) {
          xrayPosts.push(outgoing.url());
        }
      });
      await owner.getByLabel("I confirm the examination actually occurred.", { exact: true }).check();
      await owner.getByRole("button", { name: "Complete visit", exact: true }).click();
      await expect(owner.getByRole("heading", { name: "Unsaved clinical changes", exact: true })).toBeVisible();
      let releaseXray: () => void = () => undefined;
      const xrayHold = new Promise<void>(resolve => { releaseXray = resolve; });
      let xrayHeld = false;
      await owner.route("**/api/visits/" + xrayVisit.visitId, async route => {
        if (route.request().method() !== "GET" || xrayHeld) { await route.continue(); return; }
        xrayHeld = true;
        const upstream = await route.fetch();
        await xrayHold;
        await route.fulfill({ response: upstream }).catch(() => undefined);
      });
      await owner.getByRole("button", { name: "Discard and continue", exact: true }).click();
      await expect.poll(() => xrayHeld).toBe(true);
      const xrayOwnerCookies = await ownerContext.cookies();
      await ownerContext.addCookies(await receptionContext.cookies());
      releaseXray();
      await owner.waitForURL(origin + "/auth/login");
      expect(xrayPosts).toEqual([]);
      await ownerContext.addCookies(xrayOwnerCookies);
      await owner.unroute("**/api/visits/" + xrayVisit.visitId);
      await owner.goto("/visits/" + xrayVisit.visitId);
      await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
      await expect(owner.getByLabel("Diagnosis", { exact: true })).toHaveValue("");
      expect((await request<Visit>(owner, "/api/visits/" + xrayVisit.visitId)).data.diagnosis ?? null).toBeNull();
      expect((await request<Visit>(owner, "/api/visits/" + xrayVisit.visitId)).data.status).toBe("In Examination");
      const xrayDetail = await request<Appointment>(owner, "/api/appointments/" + xrayVisit.appointment.id);
      const xrayCurrent = await request<Visit>(owner, "/api/visits/" + xrayVisit.visitId);
      await request(owner, "/api/visits/" + xrayVisit.visitId + "/complete", "POST", {
        examination_occurred: true,
        expected_appointment_revision: xrayDetail.revision,
        expected_visit_revision: xrayCurrent.revision,
      });
    }

    console.log("US6_PHASE extension-preflight");
    // C5: between render and first dispatch a second extension moves every
    // frozen token. The preflight re-reads the exact pair, sees the
    // material change and dispatches zero POST; a fresh explicit submit
    // against the refreshed facts then sends exactly one.
    await openHistoryAppointment(reception, alpha, confirmed.id);
    await reception.getByRole("link", { name: "Open source visit for confirmed Follow-up", exact: true }).click();
    const preflightExtension = section(reception, "Confirmed Follow-up extension");
    await expect(preflightExtension).toBeVisible();
    await preflightExtension.getByLabel("New deadline date (Cairo)", { exact: true })
      .fill(dayAfter(extendedDeadline, 3));
    await preflightExtension.getByLabel("Reason for extension", { exact: true })
      .fill("Synthetic preflight extension");
    let preflightPosts = 0;
    reception.on("request", outgoing => {
      if (outgoing.method() === "POST" && outgoing.url().endsWith("/extend-followup")) preflightPosts += 1;
    });
    let mutateOnce = true;
    await reception.route("**/api/appointments/" + confirmed.id, async route => {
      if (route.request().method() !== "GET" || !mutateOnce) { await route.continue(); return; }
      mutateOnce = false;
      const detail = (await request<Appointment>(owner, "/api/appointments/" + confirmed.id)).data;
      const control = detail.followup_control!;
      await request(owner, "/api/visits/" + alphaVisitId + "/extend-followup", "POST", {
        appointment_id: confirmed.id,
        extended_deadline: dayAfter(extendedDeadline, 1),
        reason: "Synthetic preflight mutation",
        expected_visit_revision: control.visit_revision,
        expected_claim_revision: control.claim_revision,
        expected_source_decision_revision: control.source_decision_revision,
        expected_followup_revision: control.followup_revision,
        expected_authorization_revision: control.authorization_revision,
        expected_appointment_revision: detail.revision,
      }, 201);
      const fresh = await route.fetch();
      await route.fulfill({ response: fresh });
    });
    await preflightExtension.getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
    await expect(preflightExtension.getByText("The visit changed since it was loaded. Review the current facts and confirm again.", { exact: true })).toBeVisible();
    await reception.waitForTimeout(500);
    expect(preflightPosts).toBe(0);
    await reception.unroute("**/api/appointments/" + confirmed.id);
    await preflightExtension.getByLabel("New deadline date (Cairo)", { exact: true })
      .fill(dayAfter(extendedDeadline, 3));
    await preflightExtension.getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
    await expect(preflightExtension.getByText("Follow-up extension saved and verified. Frozen terms are unchanged.", { exact: true })).toBeVisible();
    expect(preflightPosts).toBe(1);
    const preflightReadback = (await request<Appointment>(owner, "/api/appointments/" + confirmed.id)).data;
    expect(preflightReadback.followup_control?.current_extension?.extended_deadline)
      .toBe(dayAfter(extendedDeadline, 3));

    // Preflight variants: synchronous double-click dispatches once, a held
    // deadline fails closed with no POST and no recovery entry, and
    // navigation abandonment fences the frozen command before dispatch.
    const holdTargetGet = async () => {
      let release: () => void = () => undefined;
      const hold = new Promise<void>(resolve => { release = resolve; });
      let held = false;
      await reception.route("**/api/appointments/" + confirmed.id, async route => {
        if (route.request().method() !== "GET" || held) { await route.continue(); return; }
        held = true;
        await hold;
        await route.continue().catch(() => undefined);
      });
      return { release, held: () => held };
    };
    {
      await expect(preflightExtension.getByLabel("New deadline date (Cairo)", { exact: true }))
        .toBeEnabled({ timeout: 30_000 });
      const gate = await holdTargetGet();
      await preflightExtension.getByLabel("New deadline date (Cairo)", { exact: true })
        .fill(dayAfter(extendedDeadline, 4));
      await preflightExtension.getByLabel("Reason for extension", { exact: true })
        .fill("Synthetic double-click extension");
      const beforeDouble = preflightPosts;
      await preflightExtension.getByRole("button", { name: "Extend Follow-up deadline", exact: true })
        .evaluate(button => { const b = button as HTMLElement; b.click(); b.click(); });
      await expect.poll(() => gate.held()).toBe(true);
      gate.release();
      await reception.unroute("**/api/appointments/" + confirmed.id);
      await expect(preflightExtension.getByText("Follow-up extension saved and verified. Frozen terms are unchanged.", { exact: true })).toBeVisible();
      expect(preflightPosts).toBe(beforeDouble + 1);
    }
    {
      await expect(preflightExtension.getByLabel("New deadline date (Cairo)", { exact: true }))
        .toBeEnabled({ timeout: 30_000 });
      const gate = await holdTargetGet();
      await preflightExtension.getByLabel("New deadline date (Cairo)", { exact: true })
        .fill(dayAfter(extendedDeadline, 5));
      await preflightExtension.getByLabel("Reason for extension", { exact: true })
        .fill("Synthetic timeout extension");
      const beforeTimeout = preflightPosts;
      await preflightExtension.getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
      await expect(preflightExtension.getByText("The action was not accepted. Your entered values are preserved.", { exact: true }))
        .toBeVisible({ timeout: 20_000 });
      expect(preflightPosts).toBe(beforeTimeout);
      await expect(preflightExtension.getByRole("button", { name: "Check original request", exact: true })).toHaveCount(0);
      gate.release();
      await reception.unroute("**/api/appointments/" + confirmed.id);
      await preflightExtension.getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
      await expect(preflightExtension.getByText("Follow-up extension saved and verified. Frozen terms are unchanged.", { exact: true })).toBeVisible();
      expect(preflightPosts).toBe(beforeTimeout + 1);
    }
    {
      await expect(preflightExtension.getByLabel("New deadline date (Cairo)", { exact: true }))
        .toBeEnabled({ timeout: 30_000 });
      const gate = await holdTargetGet();
      await preflightExtension.getByLabel("New deadline date (Cairo)", { exact: true })
        .fill(dayAfter(extendedDeadline, 6));
      await preflightExtension.getByLabel("Reason for extension", { exact: true })
        .fill("Synthetic abandoned extension");
      const beforeAbandon = preflightPosts;
      await preflightExtension.getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
      await expect.poll(() => gate.held()).toBe(true);
      await reception.goto("/reception");
      gate.release();
      await reception.waitForTimeout(800);
      expect(preflightPosts).toBe(beforeAbandon);
      await reception.unroute("**/api/appointments/" + confirmed.id);
      await openHistoryAppointment(reception, alpha, confirmed.id);
      await reception.getByRole("link", { name: "Open source visit for confirmed Follow-up", exact: true }).click();
      const revisited = section(reception, "Confirmed Follow-up extension");
      await expect(revisited).toBeVisible();
      await revisited.getByLabel("New deadline date (Cairo)", { exact: true })
        .fill(dayAfter(extendedDeadline, 6));
      await revisited.getByLabel("Reason for extension", { exact: true })
        .fill("Synthetic abandoned extension retry");
      await revisited.getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
      await expect(revisited.getByText("Follow-up extension saved and verified. Frozen terms are unchanged.", { exact: true })).toBeVisible();
      expect(preflightPosts).toBe(beforeAbandon + 1);
      const finalReadback = (await request<Appointment>(owner, "/api/appointments/" + confirmed.id)).data;
      expect(finalReadback.followup_control?.current_extension?.extended_deadline)
        .toBe(dayAfter(extendedDeadline, 6));
    }
    {
      // Refresh begins during an already-running preflight: both response
      // orderings must prevent POST dispatch and create zero recovery
      // entries. The page guard generation steps synchronously when the
      // refresh load begins, before any response lands.
      console.log("US6_PHASE extension-preflight-refresh-race");
      const refreshRaceSection = () =>
        section(reception, "Confirmed Follow-up extension");
      // Ordering A: refresh publication lands first, preflight last.
      {
        await expect(refreshRaceSection().getByLabel("New deadline date (Cairo)", { exact: true }))
          .toBeEnabled({ timeout: 30_000 });
        const gate = await holdTargetGet();
        await refreshRaceSection().getByLabel("New deadline date (Cairo)", { exact: true })
          .fill(dayAfter(extendedDeadline, 7));
        await refreshRaceSection().getByLabel("Reason for extension", { exact: true })
          .fill("Synthetic refresh-race extension A");
        const beforeRace = preflightPosts;
        await refreshRaceSection().getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
        await expect.poll(() => gate.held()).toBe(true);
        await reception.getByRole("button", { name: "Refresh visit", exact: true }).click();
        gate.release();
        await reception.waitForTimeout(800);
        expect(preflightPosts).toBe(beforeRace);
        await expect(refreshRaceSection().getByRole("button", { name: "Check original request", exact: true }))
          .toHaveCount(0);
        await reception.unroute("**/api/appointments/" + confirmed.id);
      }
      // Ordering B: preflight response lands while the refresh is still
      // in flight (its Visit GET is held), refresh publishes last.
      {
        await expect(refreshRaceSection().getByLabel("New deadline date (Cairo)", { exact: true }))
          .toBeEnabled({ timeout: 30_000 });
        const gate = await holdTargetGet();
        await refreshRaceSection().getByLabel("New deadline date (Cairo)", { exact: true })
          .fill(dayAfter(extendedDeadline, 8));
        await refreshRaceSection().getByLabel("Reason for extension", { exact: true })
          .fill("Synthetic refresh-race extension B");
        const beforeRace = preflightPosts;
        await refreshRaceSection().getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
        await expect.poll(() => gate.held()).toBe(true);
        let releaseRefresh: () => void = () => undefined;
        const refreshHold = new Promise<void>(resolve => { releaseRefresh = resolve; });
        let refreshHeld = false;
        await reception.route("**/api/visits/" + alphaVisitId, async route => {
          if (route.request().method() !== "GET" || refreshHeld) { await route.continue(); return; }
          refreshHeld = true;
          await refreshHold;
          await route.continue().catch(() => undefined);
        });
        await reception.getByRole("button", { name: "Refresh visit", exact: true }).click();
        await expect.poll(() => refreshHeld).toBe(true);
        gate.release();
        await reception.waitForTimeout(800);
        expect(preflightPosts).toBe(beforeRace);
        releaseRefresh();
        await reception.unroute("**/api/visits/" + alphaVisitId);
        await reception.unroute("**/api/appointments/" + confirmed.id);
        await expect(refreshRaceSection().getByLabel("New deadline date (Cairo)", { exact: true }))
          .toBeEnabled({ timeout: 30_000 });
        await expect(refreshRaceSection().getByRole("button", { name: "Check original request", exact: true }))
          .toHaveCount(0);
        expect(preflightPosts).toBe(beforeRace);
        // A fresh explicit submit against the published facts lands once.
        await refreshRaceSection().getByLabel("New deadline date (Cairo)", { exact: true })
          .fill(dayAfter(extendedDeadline, 8));
        await refreshRaceSection().getByLabel("Reason for extension", { exact: true })
          .fill("Synthetic refresh-race extension B retry");
        await refreshRaceSection().getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
        await expect(refreshRaceSection().getByText(
          "Follow-up extension saved and verified. Frozen terms are unchanged.", { exact: true }))
          .toBeVisible();
        expect(preflightPosts).toBe(beforeRace + 1);
      }
    }
    {
      // TODO-063 authority replacement: the reception jar is swapped to the
      // owner's session while the preflight target read is held. The
      // released read cannot freeze or dispatch a POST under the lost
      // authority; the shell redirects and no extension lands.
      await expect(preflightExtension.getByLabel("New deadline date (Cairo)", { exact: true }))
        .toBeEnabled({ timeout: 30_000 });
      const gate = await holdTargetGet();
      await preflightExtension.getByLabel("New deadline date (Cairo)", { exact: true })
        .fill(dayAfter(extendedDeadline, 9));
      await preflightExtension.getByLabel("Reason for extension", { exact: true })
        .fill("Synthetic authority-replaced extension");
      const beforeYankee = preflightPosts;
      await preflightExtension.getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
      await expect.poll(() => gate.held()).toBe(true);
      const yankeeReceptionCookies = await receptionContext.cookies();
      await receptionContext.addCookies(await ownerContext.cookies());
      gate.release();
      await reception.waitForURL(origin + "/auth/login");
      expect(preflightPosts).toBe(beforeYankee);
      await receptionContext.addCookies(yankeeReceptionCookies);
      await reception.unroute("**/api/appointments/" + confirmed.id);
      const yankeeReadback = (await request<Appointment>(owner, "/api/appointments/" + confirmed.id)).data;
      expect(yankeeReadback.followup_control?.current_extension?.extended_deadline)
        .toBe(dayAfter(extendedDeadline, 8));
    }
    {
      // Stale preflight denial: a delayed 403, 404 or linkage-denial
      // response from a superseded preflight must not clear the newer
      // verified workspace or discard the drafts it preserved.
      // Yankee left the reception page at login; re-enter through History.
      await openHistoryAppointment(reception, alpha, confirmed.id);
      await reception.getByRole("link", { name: "Open source visit for confirmed Follow-up", exact: true }).click();
      await expect(preflightExtension).toBeVisible();
      for (const denial of ["status403", "status404", "linkage"] as const) {
        await expect(preflightExtension.getByLabel("New deadline date (Cairo)", { exact: true }))
          .toBeEnabled({ timeout: 30_000 });
        const draftDeadline = dayAfter(extendedDeadline, 10);
        const draftReason = "Synthetic stale-preflight " + denial;
        await preflightExtension.getByLabel("New deadline date (Cairo)", { exact: true })
          .fill(draftDeadline);
        await preflightExtension.getByLabel("Reason for extension", { exact: true })
          .fill(draftReason);
        let releaseDenial: () => void = () => undefined;
        const denialHold = new Promise<void>(resolve => { releaseDenial = resolve; });
        let denialHeld = false;
        await reception.route("**/api/appointments/" + confirmed.id, async route => {
          if (route.request().method() !== "GET" || denialHeld) { await route.continue(); return; }
          denialHeld = true;
          await denialHold;
          if (denial === "linkage") {
            const upstream = await route.fetch();
            const payload = await upstream.json() as { data: Record<string, unknown> };
            payload.data.patient_id = randomUUID();
            await route.fulfill({ status: 200, contentType: "application/json",
              body: JSON.stringify(payload) }).catch(() => undefined);
            return;
          }
          await route.fulfill({ status: denial === "status403" ? 403 : 404,
            contentType: "application/json",
            body: JSON.stringify({ error: { code: denial === "status403" ? "FORBIDDEN" : "NOT_FOUND",
              message: "Synthetic stale denial", request_id: randomUUID() } }) })
            .catch(() => undefined);
        });
        const beforeStale = preflightPosts;
        await preflightExtension.getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
        await expect.poll(() => denialHeld).toBe(true);
        await reception.getByRole("button", { name: "Refresh visit", exact: true }).click();
        await expect(reception.getByRole("button", { name: "Refresh visit", exact: true })).toBeEnabled({ timeout: 30_000 });
        releaseDenial();
        await reception.waitForTimeout(800);
        await expect(preflightExtension).toBeVisible();
        await expect(preflightExtension.getByLabel("New deadline date (Cairo)", { exact: true }))
          .toHaveValue(draftDeadline);
        await expect(preflightExtension.getByLabel("Reason for extension", { exact: true }))
          .toHaveValue(draftReason);
        await expect(reception.getByText("This visit is unavailable.", { exact: true })).toHaveCount(0);
        await expect(preflightExtension.getByRole("button", { name: "Check original request", exact: true }))
          .toHaveCount(0);
        expect(preflightPosts).toBe(beforeStale);
        await reception.unroute("**/api/appointments/" + confirmed.id);
      }
    }
    {
      // TODO-063 claim replacement: a second genuine confirmed claim is
      // released by cancelling its target appointment (owner API) while
      // its preflight target read is held. The freshly fetched cancelled
      // target fails selection, so zero POSTs dispatch and the refreshed
      // surface reports the claim could not be verified.
      console.log("US6_PHASE zulu-start");
      const zulu = await patient(owner, "Zulu");
      const zuluVisit = await admitEmergency(owner, zulu);
      console.log("US6_PHASE zulu-admitted");
      const zuluDetail0 = await request<Appointment>(owner, "/api/appointments/" + zuluVisit.appointment.id);
      const zuluCurrent0 = await request<Visit>(owner, "/api/visits/" + zuluVisit.visitId);
      await request(owner, "/api/visits/" + zuluVisit.visitId + "/complete", "POST", {
        examination_occurred: true,
        expected_appointment_revision: zuluDetail0.data.revision,
        expected_visit_revision: zuluCurrent0.revision,
      });
      console.log("US6_PHASE zulu-completed");
      await owner.goto("/visits/" + zuluVisit.visitId);
      const zuluDecision = section(owner, "Follow-up source decision");
      await expect(zuluDecision).toBeVisible();
      await zuluDecision.getByLabel("Decision", { exact: true }).selectOption("DEFAULT");
      await zuluDecision.getByRole("button", { name: "Save source decision", exact: true }).click();
      await expect(zuluDecision.locator("dd").filter({ hasText: /^Clinic default$/ })).toBeVisible();
      console.log("US6_PHASE zulu-default");
      const zuluConfirmed = await followupBook(reception, zuluVisit.appointment.id, dayAfter(today, 1));
      console.log("US6_PHASE zulu-booked");
      const zuluBefore = (await request<Appointment>(reception, "/api/appointments/" + zuluConfirmed.id)).data;
      const zuluClaimId = zuluBefore.followup_control?.claim_id;
      const zuluEffective = zuluBefore.followup_control?.extension_evidence?.effective_deadline;
      expect(zuluClaimId, "second confirmed claim captured").toBeTruthy();
      expect(zuluEffective, "second claim effective deadline captured").toBeTruthy();
      await openHistoryAppointment(reception, zulu, zuluConfirmed.id);
      await reception.getByRole("link", { name: "Open source visit for confirmed Follow-up", exact: true }).click();
      const zuluExtension = section(reception, "Confirmed Follow-up extension");
      await expect(zuluExtension).toBeVisible();
      console.log("US6_PHASE zulu-form");
      let releaseZulu: () => void = () => undefined;
      const zuluHold = new Promise<void>(resolve => { releaseZulu = resolve; });
      let zuluHeld = false;
      await reception.route("**/api/appointments/" + zuluConfirmed.id, async route => {
        if (route.request().method() !== "GET" || zuluHeld) { await route.continue(); return; }
        zuluHeld = true;
        await zuluHold;
        const fresh = await route.fetch();
        await route.fulfill({ response: fresh }).catch(() => undefined);
      });
      await zuluExtension.getByLabel("New deadline date (Cairo)", { exact: true })
        .fill(dayAfter(zuluEffective!, 1));
      await zuluExtension.getByLabel("Reason for extension", { exact: true })
        .fill("Synthetic claim-replaced extension");
      const beforeZulu = preflightPosts;
      await zuluExtension.getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
      await expect.poll(() => zuluHeld).toBe(true);
      console.log("US6_PHASE zulu-held");
      const zuluTargetNow = (await request<Appointment>(owner, "/api/appointments/" + zuluConfirmed.id)).data;
      const zuluControlNow = zuluTargetNow.followup_control!;
      await request(owner, "/api/appointments/" + zuluConfirmed.id + "/cancel", "POST", {
        reason: "Synthetic U-06 claim replacement",
        expected_appointment_revision: zuluTargetNow.revision,
        expected_claim_revision: zuluControlNow.claim_revision,
        expected_source_revision: zuluControlNow.source_decision_revision,
        expected_authorization_revision: zuluControlNow.authorization_revision,
      });
      console.log("US6_PHASE zulu-cancelled");
      releaseZulu();
      console.log("US6_PHASE zulu-released");
      // The cancelled target fails current selection, but its retained
      // claim identity is historical enrichment only: the refresh keeps
      // the source Visit workspace and shows unavailable extension
      // evidence instead of clearing protected state.
      await expect(reception.getByText(
        "Extension evidence is unavailable for the selected claim. No change was made.",
        { exact: true })).toBeVisible();
      await expect(reception.getByRole("heading", { name: "Operational visit view", exact: true })).toBeVisible();
      // Unavailable extension evidence disables only T013: the verified
      // source decision on the same workspace remains actionable.
      await expect(section(reception, "Follow-up source decision")
        .getByRole("button", { name: "Save source decision", exact: true })).toBeEnabled();
      expect(preflightPosts).toBe(beforeZulu);
      await reception.unroute("**/api/appointments/" + zuluConfirmed.id);
      const zuluAfter = (await request<Appointment>(owner, "/api/appointments/" + zuluConfirmed.id)).data;
      expect(zuluAfter.status).toBe("Cancelled");
      expect(zuluAfter.followup_control?.current_extension ?? null).toBeNull();
      // Claim replacement distinguished from release: rebooking from the
      // same source mints a new claim identity, which the old cancelled
      // selection must never bind.
      const zuluRebooked = await followupBook(reception, zuluVisit.appointment.id, dayAfter(today, 4));
      const zuluRebookedBefore = (await request<Appointment>(reception, "/api/appointments/" + zuluRebooked.id)).data;
      expect(zuluRebookedBefore.followup_control?.claim_id !== zuluClaimId,
        "rebooked claim identity changed").toBe(true);
      await openHistoryAppointment(reception, zulu, zuluConfirmed.id);
      await reception.getByRole("link", { name: "Open source visit for confirmed Follow-up", exact: true }).click();
      await expect(reception.getByText(
        "Extension evidence is unavailable for the selected claim. No change was made.",
        { exact: true })).toBeVisible();
      // The rebooked claim binds only through its own fresh History
      // handoff: the changed Claim ID selects a new extension form and
      // never resurrects the retired cancelled selection.
      await openHistoryAppointment(reception, zulu, zuluRebooked.id);
      await reception.getByRole("link", { name: "Open source visit for confirmed Follow-up", exact: true }).click();
      const zuluReplacement = section(reception, "Confirmed Follow-up extension");
      await expect(zuluReplacement).toBeVisible();
      await expect(zuluReplacement.getByLabel("New deadline date (Cairo)", { exact: true })).toBeVisible();
      // Frozen-deadline inconsistency without identity/authority loss
      // disables only T013: tamper the evidence approved deadline on the
      // refresh read; the verified source workspace stays actionable.
      let tamperFrozen = true;
      await reception.route("**/api/appointments/" + zuluRebooked.id, async route => {
        if (route.request().method() !== "GET" || !tamperFrozen) { await route.continue(); return; }
        const upstream = await route.fetch();
        const payload = await upstream.json() as {
          data: { followup_control: { extension_evidence: { approved_deadline: string } } };
        };
        // Earlier, not later: a later approved deadline would make the
        // evidence itself malformed (effective < approved) and exercise
        // the unavailable-evidence branch instead of frozen mismatch.
        payload.data.followup_control.extension_evidence.approved_deadline =
          dayAfter(payload.data.followup_control.extension_evidence.approved_deadline, -1);
        await route.fulfill({ status: 200, contentType: "application/json",
          body: JSON.stringify(payload) });
      });
      await reception.getByRole("button", { name: "Refresh visit", exact: true }).click();
      await expect(reception.getByText(
        "The selected confirmed claim could not be verified. Reopen it through Patient History; no change was made.",
        { exact: true })).toBeVisible({ timeout: 30_000 });
      await expect(reception.getByRole("heading", { name: "Operational visit view", exact: true })).toBeVisible();
      await expect(section(reception, "Follow-up source decision")
        .getByRole("button", { name: "Save source decision", exact: true })).toBeEnabled();
      tamperFrozen = false;
      await reception.getByRole("button", { name: "Refresh visit", exact: true }).click();
      await expect(section(reception, "Confirmed Follow-up extension")
        .getByLabel("New deadline date (Cairo)", { exact: true }))
        .toBeVisible({ timeout: 30_000 });
      await reception.unroute("**/api/appointments/" + zuluRebooked.id);
    }

    console.log("US6_PHASE historical-settlement-recovery");
    // C2: a committed extension whose receipt verification is lost,
    // followed by lawful terminal release of its target, must settle
    // historically through the production attached and detached recovery
    // paths (not just the settlement predicate): read-only verification
    // of the remembered receipt with no replay POST, one durable effect,
    // and settled feedback surviving the terminal refresh.
    const buildHistorical = async (suffix: string) => {
      const record = await patient(owner, suffix);
      const admitted = await admitEmergency(owner, record);
      const detail0 = await request<Appointment>(owner, "/api/appointments/" + admitted.appointment.id);
      const current0 = await request<Visit>(owner, "/api/visits/" + admitted.visitId);
      await request(owner, "/api/visits/" + admitted.visitId + "/complete", "POST", {
        examination_occurred: true,
        expected_appointment_revision: detail0.data.revision,
        expected_visit_revision: current0.revision,
      });
      await owner.goto("/visits/" + admitted.visitId);
      const decision = section(owner, "Follow-up source decision");
      await expect(decision).toBeVisible();
      await decision.getByLabel("Decision", { exact: true }).selectOption("DEFAULT");
      await decision.getByRole("button", { name: "Save source decision", exact: true }).click();
      await expect(decision.locator("dd").filter({ hasText: /^Clinic default$/ })).toBeVisible();
      const confirmedAppt = await followupBook(reception, admitted.appointment.id, dayAfter(today, 3));
      const before = (await request<Appointment>(reception, "/api/appointments/" + confirmedAppt.id)).data;
      await openHistoryAppointment(reception, record, confirmedAppt.id);
      await reception.getByRole("link", { name: "Open source visit for confirmed Follow-up", exact: true }).click();
      const ext = section(reception, "Confirmed Follow-up extension");
      await expect(ext).toBeVisible();
      return { admitted, confirmedAppt, before, ext };
    };
    // The POST commits and its validated receipt reaches the client; the
    // first readback GET of receipt verification is then lost. Recovery
    // must verify that remembered receipt read-only (no replay POST).
    const loseExtensionVerify = async (visitId: string) => {
      let posted = false;
      let suppressed = false;
      await reception.route("**/api/visits/" + visitId + "/extend-followup", async route => {
        if (route.request().method() === "POST") posted = true;
        await route.continue();
      });
      await reception.route("**/api/visits/" + visitId, async route => {
        if (route.request().method() === "GET" && posted && !suppressed) {
          suppressed = true;
          await route.fetch();
          await route.abort("failed");
        } else await route.continue();
      });
    };
    const cancelTarget = async (confirmedId: string) => {
      const now = (await request<Appointment>(owner, "/api/appointments/" + confirmedId)).data;
      const control = now.followup_control!;
      await request(owner, "/api/appointments/" + confirmedId + "/cancel", "POST", {
        reason: "Synthetic U-06 historical settlement",
        expected_appointment_revision: now.revision,
        expected_claim_revision: control.claim_revision,
        expected_source_revision: control.source_decision_revision,
        expected_authorization_revision: control.authorization_revision,
      });
      return (await request<Appointment>(owner, "/api/appointments/" + confirmedId)).data;
    };
    {
      const { admitted, confirmedAppt, before, ext } = await buildHistorical("Hector");
      const chosen = dayAfter(before.followup_control!.extension_evidence!.effective_deadline, 2);
      let posts = 0;
      reception.on("request", outgoing => {
        if (outgoing.method() === "POST" && outgoing.url().endsWith("/extend-followup")) posts += 1;
      });
      await loseExtensionVerify(admitted.visitId);
      await ext.getByLabel("New deadline date (Cairo)", { exact: true }).fill(chosen);
      await ext.getByLabel("Reason for extension", { exact: true }).fill("Synthetic Hector extension");
      await ext.getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
      await expect(ext.getByText("The outcome is not yet confirmed. Check the original request before making another change.", { exact: true })).toBeVisible();
      const committed = (await request<Appointment>(owner, "/api/appointments/" + confirmedAppt.id)).data;
      expect(committed.followup_control?.current_extension?.extended_deadline).toBe(chosen);
      const cancelled = await cancelTarget(confirmedAppt.id);
      expect(cancelled.status).toBe("Cancelled");
      await ext.getByRole("button", { name: "Check original request", exact: true }).click();
      await expect(reception.getByText(
        "The original extension was confirmed; current extension evidence is no longer available.",
        { exact: true })).toBeVisible();
      // Attached read-only receipt verification: no unnecessary replay.
      expect(posts).toBe(1);
      const after = (await request<Appointment>(owner, "/api/appointments/" + confirmedAppt.id)).data;
      expect(after.status).toBe("Cancelled");
      expect(after.revision).toBe(cancelled.revision);
      await reception.unroute("**/api/visits/" + admitted.visitId + "/extend-followup");
      await reception.unroute("**/api/visits/" + admitted.visitId);
    }
    {
      const { admitted, confirmedAppt, before, ext } = await buildHistorical("Indigo");
      const chosen = dayAfter(before.followup_control!.extension_evidence!.effective_deadline, 2);
      let posts = 0;
      reception.on("request", outgoing => {
        if (outgoing.method() === "POST" && outgoing.url().endsWith("/extend-followup")) posts += 1;
      });
      await loseExtensionVerify(admitted.visitId);
      await ext.getByLabel("New deadline date (Cairo)", { exact: true }).fill(chosen);
      await ext.getByLabel("Reason for extension", { exact: true }).fill("Synthetic Indigo extension");
      await ext.getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
      await expect(ext.getByText("The outcome is not yet confirmed. Check the original request before making another change.", { exact: true })).toBeVisible();
      const committed = (await request<Appointment>(owner, "/api/appointments/" + confirmedAppt.id)).data;
      expect(committed.followup_control?.current_extension?.extended_deadline).toBe(chosen);
      // Client-side Back (not goto, which would full-reload and lose the
      // in-memory command) detaches the pending recovery into the shell.
      await reception.goBack();
      await expect(reception.getByText(
        "The previous request may have completed. Check its outcome before making another change.",
        { exact: true })).toBeVisible();
      const cancelled = await cancelTarget(confirmedAppt.id);
      expect(cancelled.status).toBe("Cancelled");
      await reception.getByRole("button", { name: "Check original request", exact: true }).click();
      await expect(reception.getByText(
        "The original extension was confirmed; current extension evidence is no longer available.",
        { exact: true })).toBeVisible();
      // Detached read-only receipt verification: no unnecessary replay.
      expect(posts).toBe(1);
      const after = (await request<Appointment>(owner, "/api/appointments/" + confirmedAppt.id)).data;
      expect(after.status).toBe("Cancelled");
      expect(after.revision).toBe(cancelled.revision);
      await reception.unroute("**/api/visits/" + admitted.visitId + "/extend-followup");
      await reception.unroute("**/api/visits/" + admitted.visitId);
    }

    {
      // R02: commit-then-loss across the remaining Visit write families.
      // Terminal complete and exceptional-cancel POSTs commit upstream but
      // their responses are lost; original-session exact-key recovery
      // settles each with exactly one durable revision advance.
      const lostTerminal = async (suffix: string, intent: "complete" | "cancel") => {
        const record = await patient(owner, suffix);
        const admitted = await admitEmergency(owner, record);
        await owner.goto("/visits/" + admitted.visitId);
        await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
        const endpoint = intent === "complete" ? "/complete" : "/cancel-exceptional";
        const beforeTerminal = await request<Visit>(owner, "/api/visits/" + admitted.visitId);
        const attempts: Array<{
          method: string; path: string; body: string | null;
          key: string | undefined; marker: string | undefined;
        }> = [];
        owner.on("request", outgoing => {
          if (outgoing.method() === "POST" && outgoing.url().endsWith(endpoint) &&
              outgoing.url().includes(admitted.visitId)) {
            attempts.push({
              method: outgoing.method(),
              path: new URL(outgoing.url()).pathname,
              body: outgoing.postData(),
              key: outgoing.headers()["idempotency-key"],
              marker: outgoing.headers()["x-carepulse-expected-session"],
            });
          }
        });
        let suppressed = false;
        await owner.route("**/api/visits/" + admitted.visitId + endpoint, async route => {
          if (route.request().method() === "POST" && !suppressed) {
            suppressed = true;
            const upstream = await route.fetch();
            expect(upstream.status()).toBe(200);
            await route.abort("failed");
          } else await route.continue();
        });
        if (intent === "complete") {
          await owner.getByLabel("I confirm the examination actually occurred.", { exact: true }).check();
          await owner.getByRole("button", { name: "Complete visit", exact: true }).click();
        } else {
          await owner.getByLabel("Reason for exceptional cancellation", { exact: true })
            .fill("Synthetic lost terminal cancellation");
          await owner.getByRole("button", { name: "Cancel visit exceptionally", exact: true }).click();
        }
        await expect(owner.getByText(
          "The outcome is not yet confirmed. Check the original request before making another change.",
          { exact: true })).toBeVisible();
        const committed = await request<Visit>(owner, "/api/visits/" + admitted.visitId);
        expect(committed.data.status).toBe(intent === "complete" ? "Completed" : "Cancelled");
        // Exactly one durable revision advance from the committed POST:
        // appointment revision +1 (visit revision unchanged by terminal
        // receipt semantics, claim revision +1 when a claim is bound).
        expect(committed.data.appointment_revision)
          .toBe(beforeTerminal.data.appointment_revision! + 1);
        expect(committed.data.visit_revision).toBe(beforeTerminal.data.visit_revision);
        await owner.getByRole("button", { name: "Check original request", exact: true }).click();
        await expect(owner.getByText(intent === "complete"
          ? "Visit completed and verified."
          : "Visit exceptionally cancelled and verified. History is retained.", { exact: true }).first()).toBeVisible();
        // Original and replay attempts are byte-identical in method, path,
        // body, marker and idempotency key; recovery adds no advance.
        // Compare in memory with fixed messages so a failure never prints
        // headers, keys, markers or payload bytes.
        expect(attempts.length, "original and replay attempts recorded").toBe(2);
        const [original, replay] = attempts;
        expect(replay.method === original.method &&
          replay.path === original.path &&
          replay.body === original.body &&
          replay.key === original.key &&
          replay.marker === original.marker,
        "replay preserves exact original method, path, body, key and marker").toBe(true);
        expect(original.method === "POST", "terminal method is POST").toBe(true);
        expect(original.path === "/api/visits/" + admitted.visitId + endpoint,
          "terminal request path").toBe(true);
        expect(/^[0-9a-f-]{36}$/i.test(original.key ?? ""),
          "valid idempotency key").toBe(true);
        expect(/^[0-9a-f]{64}$/.test(original.marker ?? ""),
          "valid session marker").toBe(true);
        expect(typeof original.body === "string", "body bytes captured").toBe(true);
        const after = await request<Visit>(owner, "/api/visits/" + admitted.visitId);
        expect(after.data.status).toBe(committed.data.status);
        expect(after.data.appointment_revision).toBe(committed.data.appointment_revision);
        expect(after.data.visit_revision).toBe(committed.data.visit_revision);
        expect(after.revision).toBe(committed.revision);
        await owner.unroute("**/api/visits/" + admitted.visitId + endpoint);
      };
      await lostTerminal("Mango", "complete");
      await lostTerminal("Melon", "cancel");
    }

    {
      // R02: commit-then-loss for the source-decision PATCH itself. The
      // response is lost after upstream commit; original-session
      // exact-key recovery replays once and settles with exactly one
      // durable source-decision advance.
      const november = await patient(owner, "November");
      const novemberVisit = await admitEmergency(owner, november);
      const novemberDetail0 = await request<Appointment>(owner, "/api/appointments/" + novemberVisit.appointment.id);
      const novemberCurrent0 = await request<Visit>(owner, "/api/visits/" + novemberVisit.visitId);
      await request(owner, "/api/visits/" + novemberVisit.visitId + "/complete", "POST", {
        examination_occurred: true,
        expected_appointment_revision: novemberDetail0.data.revision,
        expected_visit_revision: novemberCurrent0.revision,
      });
      const novemberControl0 = (await request<Appointment>(
        owner, "/api/appointments/" + novemberVisit.appointment.id)).data.decision_control!;
      await reception.goto("/visits/" + novemberVisit.visitId);
      const novemberDecision = section(reception, "Follow-up source decision");
      await expect(novemberDecision).toBeVisible();
      await novemberDecision.getByLabel("Decision", { exact: true }).selectOption("OPTED_OUT");
      await novemberDecision.getByLabel("Reason", { exact: true }).fill("Synthetic November decision");
      const novemberAttempts: Array<{
        method: string; path: string; body: string | null;
        key: string | undefined; marker: string | undefined;
      }> = [];
      reception.on("request", outgoing => {
        if (outgoing.method() === "PATCH" && outgoing.url().includes(novemberVisit.visitId)) {
          novemberAttempts.push({
            method: outgoing.method(),
            path: new URL(outgoing.url()).pathname,
            body: outgoing.postData(),
            key: outgoing.headers()["idempotency-key"],
            marker: outgoing.headers()["x-carepulse-expected-session"],
          });
        }
      });
      let novemberSuppressed = false;
      await reception.route("**/api/visits/" + novemberVisit.visitId, async route => {
        if (route.request().method() === "PATCH" && !novemberSuppressed) {
          novemberSuppressed = true;
          const upstream = await route.fetch();
          expect(upstream.status()).toBe(200);
          await route.abort("failed");
        } else await route.continue();
      });
      await novemberDecision.getByRole("button", { name: "Save source decision", exact: true }).click();
      await expect(novemberDecision.getByText(
        "The outcome is not yet confirmed. Check the original request before making another change.",
        { exact: true })).toBeVisible();
      const novemberCommitted = (await request<Appointment>(
        owner, "/api/appointments/" + novemberVisit.appointment.id)).data;
      expect(novemberCommitted.decision_control?.kind).toBe("OPTED_OUT");
      expect(novemberCommitted.decision_control?.source_decision_revision)
        .toBe(novemberControl0.source_decision_revision + 1);
      await novemberDecision.getByRole("button", { name: "Check original request", exact: true }).click();
      await expect(novemberDecision.getByText(
        "Source decision saved and verified.", { exact: true })).toBeVisible();
      expect(novemberAttempts.length, "original and replay decision attempts recorded").toBe(2);
      const [novemberOriginal, novemberReplay] = novemberAttempts;
      expect(novemberReplay.method === novemberOriginal.method &&
        novemberReplay.path === novemberOriginal.path &&
        novemberReplay.body === novemberOriginal.body &&
        novemberReplay.key === novemberOriginal.key &&
        novemberReplay.marker === novemberOriginal.marker,
      "decision replay preserves exact original method, path, body, key and marker").toBe(true);
      const novemberAfter = (await request<Appointment>(
        owner, "/api/appointments/" + novemberVisit.appointment.id)).data;
      expect(novemberAfter.decision_control?.kind).toBe("OPTED_OUT");
      expect(novemberAfter.decision_control?.source_decision_revision)
        .toBe(novemberCommitted.decision_control!.source_decision_revision);
      await reception.unroute("**/api/visits/" + novemberVisit.visitId);
    }

    {
      // R02: commit-then-loss for the extension POST itself (unlike
      // Hector/Indigo, where the validated receipt reached the client).
      // Original-session exact-key recovery reconciles the frozen pair,
      // replays once, and settles current with exactly one durable
      // authorization advance and no duplicate extension.
      const { admitted, confirmedAppt, before, ext } = await buildHistorical("Onyx");
      const chosen = dayAfter(before.followup_control!.extension_evidence!.effective_deadline, 2);
      const onyxAttempts: Array<{
        method: string; path: string; body: string | null;
        key: string | undefined; marker: string | undefined;
      }> = [];
      reception.on("request", outgoing => {
        if (outgoing.method() === "POST" && outgoing.url().endsWith("/extend-followup") &&
            outgoing.url().includes(admitted.visitId)) {
          onyxAttempts.push({
            method: outgoing.method(),
            path: new URL(outgoing.url()).pathname,
            body: outgoing.postData(),
            key: outgoing.headers()["idempotency-key"],
            marker: outgoing.headers()["x-carepulse-expected-session"],
          });
        }
      });
      let onyxSuppressed = false;
      await reception.route("**/api/visits/" + admitted.visitId + "/extend-followup", async route => {
        if (route.request().method() === "POST" && !onyxSuppressed) {
          onyxSuppressed = true;
          const upstream = await route.fetch();
          expect(upstream.status()).toBe(201);
          await route.abort("failed");
        } else await route.continue();
      });
      await ext.getByLabel("New deadline date (Cairo)", { exact: true }).fill(chosen);
      await ext.getByLabel("Reason for extension", { exact: true }).fill("Synthetic Onyx extension");
      await ext.getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
      await expect(ext.getByText(
        "The outcome is not yet confirmed. Check the original request before making another change.",
        { exact: true })).toBeVisible();
      const onyxCommitted = (await request<Appointment>(owner, "/api/appointments/" + confirmedAppt.id)).data;
      expect(onyxCommitted.followup_control?.current_extension?.extended_deadline).toBe(chosen);
      expect(onyxCommitted.followup_control?.authorization_revision)
        .toBe(before.followup_control!.authorization_revision + 1);
      await ext.getByRole("button", { name: "Check original request", exact: true }).click();
      await expect(ext.getByText(
        "Follow-up extension saved and verified. Frozen terms are unchanged.",
        { exact: true })).toBeVisible();
      expect(onyxAttempts.length, "original and replay extension attempts recorded").toBe(2);
      const [onyxOriginal, onyxReplay] = onyxAttempts;
      expect(onyxReplay.method === onyxOriginal.method &&
        onyxReplay.path === onyxOriginal.path &&
        onyxReplay.body === onyxOriginal.body &&
        onyxReplay.key === onyxOriginal.key &&
        onyxReplay.marker === onyxOriginal.marker,
      "extension replay preserves exact original method, path, body, key and marker").toBe(true);
      const onyxAfter = (await request<Appointment>(owner, "/api/appointments/" + confirmedAppt.id)).data;
      expect(onyxAfter.followup_control?.current_extension?.extended_deadline).toBe(chosen);
      expect(onyxAfter.followup_control?.authorization_revision)
        .toBe(onyxCommitted.followup_control!.authorization_revision);
      await reception.unroute("**/api/visits/" + admitted.visitId + "/extend-followup");
    }

    {
      // Malformed receipt: the extension commits upstream (201) but the
      // receipt delivered to the client is altered. Rejection is unresolved
      // (never a definitive denial): the workspace stays mounted, no receipt
      // is remembered, and exact-key recovery replays once to settlement.
      const { admitted, confirmedAppt, before, ext } = await buildHistorical("Malformed");
      const chosen = dayAfter(before.followup_control!.extension_evidence!.effective_deadline, 2);
      let posts = 0;
      reception.on("request", outgoing => {
        if (outgoing.method() === "POST" && outgoing.url().endsWith("/extend-followup") &&
            outgoing.url().includes(admitted.visitId)) posts += 1;
      });
      let tampered = false;
      await reception.route("**/api/visits/" + admitted.visitId + "/extend-followup", async route => {
        if (route.request().method() !== "POST" || tampered) { await route.continue(); return; }
        tampered = true;
        const upstream = await route.fetch();
        expect(upstream.status()).toBe(201);
        const payload = await upstream.json() as { data: Record<string, unknown> };
        payload.data.extended_deadline = dayAfter(chosen, 5);
        await route.fulfill({ status: 201, contentType: "application/json",
          body: JSON.stringify(payload) });
      });
      await ext.getByLabel("New deadline date (Cairo)", { exact: true }).fill(chosen);
      await ext.getByLabel("Reason for extension", { exact: true }).fill("Synthetic malformed extension");
      await ext.getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
      await expect(ext.getByText("The outcome is not yet confirmed. Check the original request before making another change.", { exact: true })).toBeVisible();
      await expect(ext).toBeVisible();
      expect(posts).toBe(1);
      const committed = (await request<Appointment>(owner, "/api/appointments/" + confirmedAppt.id)).data;
      expect(committed.followup_control?.authorization_revision)
        .toBe(before.followup_control!.authorization_revision + 1);
      await ext.getByRole("button", { name: "Check original request", exact: true }).click();
      await expect(ext.getByText("Follow-up extension saved and verified. Frozen terms are unchanged.", { exact: true })).toBeVisible();
      expect(posts).toBe(2);
      const after = (await request<Appointment>(owner, "/api/appointments/" + confirmedAppt.id)).data;
      expect(after.followup_control?.authorization_revision)
        .toBe(committed.followup_control!.authorization_revision);
      await reception.unroute("**/api/visits/" + admitted.visitId + "/extend-followup");
    }

    {
      // Definitive readback denial after a validated receipt: protected
      // state clears, but the immutable receipt survives in shell recovery
      // and verifies read-only with no replay POST.
      const { admitted, confirmedAppt, before, ext } = await buildHistorical("Readback");
      const chosen = dayAfter(before.followup_control!.extension_evidence!.effective_deadline, 2);
      let posts = 0;
      reception.on("request", outgoing => {
        if (outgoing.method() === "POST" && outgoing.url().endsWith("/extend-followup") &&
            outgoing.url().includes(admitted.visitId)) posts += 1;
      });
      let posted = false;
      let deniedOnce = false;
      await reception.route("**/api/visits/" + admitted.visitId + "/extend-followup", async route => {
        if (route.request().method() === "POST") posted = true;
        await route.continue();
      });
      await reception.route("**/api/visits/" + admitted.visitId, async route => {
        if (route.request().method() === "GET" && posted && !deniedOnce) {
          deniedOnce = true;
          const upstream = await route.fetch();
          const payload = await upstream.json() as { data: Record<string, unknown> };
          payload.data.patient_id = randomUUID();
          await route.fulfill({ status: 200, contentType: "application/json",
            body: JSON.stringify(payload) }).catch(() => undefined);
        } else await route.continue();
      });
      await ext.getByLabel("New deadline date (Cairo)", { exact: true }).fill(chosen);
      await ext.getByLabel("Reason for extension", { exact: true }).fill("Synthetic readback extension");
      await ext.getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
      await expect(reception.getByText(
        "The previous request may have completed. Check its outcome before making another change.",
        { exact: true })).toBeVisible({ timeout: 30_000 });
      expect(posts).toBe(1);
      const committed = (await request<Appointment>(owner, "/api/appointments/" + confirmedAppt.id)).data;
      expect(committed.followup_control?.authorization_revision)
        .toBe(before.followup_control!.authorization_revision + 1);
      await reception.unroute("**/api/visits/" + admitted.visitId);
      await reception.getByRole("button", { name: "Check original request", exact: true }).click();
      await expect(reception.getByText(
        "The original request has a verified result.", { exact: true })).toBeVisible();
      expect(posts).toBe(1);
      const after = (await request<Appointment>(owner, "/api/appointments/" + confirmedAppt.id)).data;
      expect(after.followup_control?.authorization_revision)
        .toBe(committed.followup_control!.authorization_revision);
      await reception.unroute("**/api/visits/" + admitted.visitId + "/extend-followup");
    }

    {
      // Stale decision intent: decision facts changed under a diverged
      // draft require explicit fresh review. The retained intent never
      // silently rebinds to the new revision tokens; after re-review it
      // submits under the fresh tokens with its values retained.
      const quill = await patient(owner, "Quill");
      const quillVisit = await admitEmergency(owner, quill);
      const quillDetail0 = await request<Appointment>(owner, "/api/appointments/" + quillVisit.appointment.id);
      const quillCurrent0 = await request<Visit>(owner, "/api/visits/" + quillVisit.visitId);
      await request(owner, "/api/visits/" + quillVisit.visitId + "/complete", "POST", {
        examination_occurred: true,
        expected_appointment_revision: quillDetail0.data.revision,
        expected_visit_revision: quillCurrent0.revision,
      });
      await reception.goto("/visits/" + quillVisit.visitId);
      const quillDecision = section(reception, "Follow-up source decision");
      await expect(quillDecision).toBeVisible();
      const quillDeadline = dayAfter(today, 6);
      await quillDecision.getByLabel("Decision", { exact: true }).selectOption("DEADLINE");
      await quillDecision.getByLabel("Deadline date (Cairo)", { exact: true }).fill(quillDeadline);
      await quillDecision.getByLabel("Reason", { exact: true }).fill("Synthetic Quill retained reason");
      // Another authorized session changes the decision facts underneath.
      const quillControl0 = (await request<Appointment>(
        owner, "/api/appointments/" + quillVisit.appointment.id)).data.decision_control!;
      await request(owner, "/api/visits/" + quillVisit.visitId, "PATCH", {
        followup_decision: { kind: "DEFAULT" },
        expected_visit_revision: quillControl0.visit_revision,
        expected_source_decision_revision: quillControl0.source_decision_revision,
        expected_followup_revision: quillControl0.followup_revision,
      });
      let quillPatches = 0;
      reception.on("request", outgoing => {
        if (outgoing.method() === "PATCH" && outgoing.url().includes(quillVisit.visitId)) {
          quillPatches += 1;
        }
      });
      await reception.getByRole("button", { name: "Refresh visit", exact: true }).click();
      await expect(quillDecision.getByText(
        "The visit changed since it was loaded. Review the current facts and confirm again.",
        { exact: true })).toBeVisible();
      await quillDecision.getByRole("button", { name: "Save source decision", exact: true }).click();
      await reception.waitForTimeout(500);
      expect(quillPatches, "zero PATCH from stale retained intent").toBe(0);
      // Fresh review: touching the reason re-reviews the retained intent
      // against the current facts before it may submit.
      await quillDecision.getByLabel("Reason", { exact: true }).fill("Synthetic Quill reviewed reason");
      await quillDecision.getByRole("button", { name: "Save source decision", exact: true }).click();
      await expect(quillDecision.getByText(
        "Source decision saved and verified.", { exact: true })).toBeVisible();
      expect(quillPatches, "one PATCH after fresh review").toBe(1);
      const quillAfter = (await request<Appointment>(
        owner, "/api/appointments/" + quillVisit.appointment.id)).data;
      expect(quillAfter.decision_control?.kind).toBe("DEADLINE");
      expect(quillAfter.decision_control?.deadline_date).toBe(quillDeadline);
    }

    console.log("US6_PHASE revocation-during-recovery");
    // TODO-084: delegation revocation lands while a committed decision
    // awaits recovery. The held/lost response cannot revive protected
    // state under the invalidated session; a fresh login reconciles the
    // single committed effect without adopting the old command.
    const tango = await patient(owner, "Tango");
    const tangoVisit = await admitEmergency(owner, tango);
    const tangoDetail0 = await request<Appointment>(owner, "/api/appointments/" + tangoVisit.appointment.id);
    const tangoCurrent0 = await request<Visit>(owner, "/api/visits/" + tangoVisit.visitId);
    await request(owner, "/api/visits/" + tangoVisit.visitId + "/complete", "POST", {
      examination_occurred: true,
      expected_appointment_revision: tangoDetail0.data.revision,
      expected_visit_revision: tangoCurrent0.revision,
    });
    await reception.goto("/visits/" + tangoVisit.visitId);
    const tangoDecision = section(reception, "Follow-up source decision");
    await expect(tangoDecision).toBeVisible();
    await tangoDecision.getByLabel("Decision", { exact: true }).selectOption("OPTED_OUT");
    await tangoDecision.getByLabel("Reason", { exact: true }).fill("Synthetic Tango decision");
    let tangoSuppressed = false;
    await reception.route("**/api/visits/" + tangoVisit.visitId, async route => {
      if (route.request().method() === "PATCH" && !tangoSuppressed) {
        tangoSuppressed = true;
        const upstream = await route.fetch();
        expect(upstream.status()).toBe(200);
        await route.abort("failed");
      } else await route.continue();
    });
    await tangoDecision.getByRole("button", { name: "Save source decision", exact: true }).click();
    await expect(tangoDecision.getByText("The outcome is not yet confirmed. Check the original request before making another change.", { exact: true })).toBeVisible();
    const tangoStaffRoute = "/api/staff/receptionists/" + staffId;
    const tangoStaff = (await request<{ revision: number; security_revision: number }>(owner, tangoStaffRoute)).data;
    await request(owner, tangoStaffRoute + "/permissions", "PATCH", {
      reason,
      expected_revision: tangoStaff.revision,
      expected_security_revision: tangoStaff.security_revision,
      operational_manager: true,
    });
    await reception.evaluate(() => window.dispatchEvent(new Event("focus"))).catch(() => undefined);
    await reception.waitForURL(origin + "/auth/login");
    const tangoCommitted = (await request<Appointment>(owner, "/api/appointments/" + tangoVisit.appointment.id)).data;
    expect(tangoCommitted.decision_control?.kind).toBe("OPTED_OUT");
    await reception.unroute("**/api/visits/" + tangoVisit.visitId);
    if (privateFixture(["clear-source"]) !== "SOURCE_RESET") throw new Error("Synthetic U-06 source reset unavailable");
    await login(reception, receptionEmail, password);
    await reception.goto("/visits/" + tangoVisit.visitId);
    const tangoFresh = section(reception, "Follow-up source decision");
    await expect(tangoFresh.locator("dd").filter({ hasText: /^Opted out$/ })).toBeVisible();
    await expect(tangoFresh.getByRole("button", { name: "Check original request", exact: true })).toHaveCount(0);
    const tangoStaff2 = (await request<{ revision: number; security_revision: number }>(owner, tangoStaffRoute)).data;
    await request(owner, tangoStaffRoute + "/permissions", "PATCH", {
      reason,
      expected_revision: tangoStaff2.revision,
      expected_security_revision: tangoStaff2.security_revision,
      operational_manager: false,
    });
    {
      // TODO-084: delegation revocation lands between the recovery
      // reconciliation GET and its replay. The held reconciliation never
      // returns authorized data; replay is never dispatched; the old session
      // ends sanitized and a fresh login sees the single committed decision
      // without adopting the old command.
      const yonder = await patient(owner, "Yonder");
      const yonderVisit = await admitEmergency(owner, yonder);
      const yonderDetail0 = await request<Appointment>(owner, "/api/appointments/" + yonderVisit.appointment.id);
      const yonderCurrent0 = await request<Visit>(owner, "/api/visits/" + yonderVisit.visitId);
      await request(owner, "/api/visits/" + yonderVisit.visitId + "/complete", "POST", {
        examination_occurred: true,
        expected_appointment_revision: yonderDetail0.data.revision,
        expected_visit_revision: yonderCurrent0.revision,
      });
      // Tango's restoring permission change invalidated this session;
      // log in fresh before driving the Receptionist surface.
      if (privateFixture(["clear-source"]) !== "SOURCE_RESET") throw new Error("Synthetic U-06 source reset unavailable");
      await login(reception, receptionEmail, password);
      await reception.goto("/visits/" + yonderVisit.visitId);
      const yonderDecision = section(reception, "Follow-up source decision");
      await expect(yonderDecision).toBeVisible();
      await yonderDecision.getByLabel("Decision", { exact: true }).selectOption("OPTED_OUT");
      await yonderDecision.getByLabel("Reason", { exact: true }).fill("Synthetic Yonder decision");
      let yonderPatches = 0;
      reception.on("request", outgoing => {
        if (outgoing.method() === "PATCH" && outgoing.url().includes("/api/visits/" + yonderVisit.visitId)) yonderPatches += 1;
      });
      let yonderSuppressed = false;
      let releaseYonder: () => void = () => undefined;
      const yonderHold = new Promise<void>(resolve => { releaseYonder = resolve; });
      let yonderHeld = false;
      let yonderReconciled = false;
      await reception.route("**/api/visits/" + yonderVisit.visitId, async route => {
        const method = route.request().method();
        if (method === "PATCH" && !yonderSuppressed) {
          yonderSuppressed = true;
          const upstream = await route.fetch();
          expect(upstream.status()).toBe(200);
          await route.abort("failed");
        } else if (method === "GET" && yonderSuppressed && !yonderHeld) {
          // Reconciliation completes upstream (200) BEFORE revocation; only
          // then is its response held. Revocation lands after successful
          // reconciliation and before the replay can dispatch.
          yonderHeld = true;
          const upstream = await route.fetch();
          expect(upstream.status()).toBe(200);
          yonderReconciled = true;
          await yonderHold;
          await route.fulfill({ response: upstream }).catch(() => undefined);
        } else await route.continue();
      });
      await yonderDecision.getByRole("button", { name: "Save source decision", exact: true }).click();
      await expect(yonderDecision.getByText("The outcome is not yet confirmed. Check the original request before making another change.", { exact: true })).toBeVisible();
      const yonderCommitted = (await request<Appointment>(owner, "/api/appointments/" + yonderVisit.appointment.id)).data;
      expect(yonderCommitted.decision_control?.kind).toBe("OPTED_OUT");
      await yonderDecision.getByRole("button", { name: "Check original request", exact: true }).click();
      await expect.poll(() => yonderReconciled).toBe(true);
      const yonderStaff = (await request<{ revision: number; security_revision: number }>(owner, tangoStaffRoute)).data;
      await request(owner, tangoStaffRoute + "/permissions", "PATCH", {
        reason,
        expected_revision: yonderStaff.revision,
        expected_security_revision: yonderStaff.security_revision,
        operational_manager: true,
      });
      releaseYonder();
      await reception.waitForURL(origin + "/auth/login");
      expect(yonderReconciled, "reconciliation completed before revocation").toBe(true);
      expect(yonderPatches).toBe(1);
      const yonderAfter = (await request<Appointment>(owner, "/api/appointments/" + yonderVisit.appointment.id)).data;
      expect(yonderAfter.decision_control?.kind).toBe("OPTED_OUT");
      expect(yonderAfter.decision_control?.source_decision_revision)
        .toBe(yonderCommitted.decision_control?.source_decision_revision);
      await reception.unroute("**/api/visits/" + yonderVisit.visitId);
      if (privateFixture(["clear-source"]) !== "SOURCE_RESET") throw new Error("Synthetic U-06 source reset unavailable");
      await login(reception, receptionEmail, password);
      await reception.goto("/visits/" + yonderVisit.visitId);
      const yonderFresh = section(reception, "Follow-up source decision");
      await expect(yonderFresh.locator("dd").filter({ hasText: /^Opted out$/ })).toBeVisible();
      await expect(yonderFresh.getByRole("button", { name: "Check original request", exact: true })).toHaveCount(0);
      const yonderStaff2 = (await request<{ revision: number; security_revision: number }>(owner, tangoStaffRoute)).data;
      await request(owner, tangoStaffRoute + "/permissions", "PATCH", {
        reason,
        expected_revision: yonderStaff2.revision,
        expected_security_revision: yonderStaff2.security_revision,
        operational_manager: false,
      });
    }

    {
      // Recovery ordering (attached -> detached): while the attached
      // reconciliation response is held, Refresh is locked out and
      // navigating away aborts the attempt with zero replay. After the
      // remount publication, the detached obligation reconciles fresh
      // facts and replays the exact original command lawfully, once.
      if (privateFixture(["clear-source"]) !== "SOURCE_RESET") throw new Error("Synthetic U-06 source reset unavailable");
      await login(reception, receptionEmail, password);
      const sable = await patient(owner, "Sable");
      const sableVisit = await admitEmergency(owner, sable);
      const sableDetail0 = await request<Appointment>(owner, "/api/appointments/" + sableVisit.appointment.id);
      const sableCurrent0 = await request<Visit>(owner, "/api/visits/" + sableVisit.visitId);
      await request(owner, "/api/visits/" + sableVisit.visitId + "/complete", "POST", {
        examination_occurred: true,
        expected_appointment_revision: sableDetail0.data.revision,
        expected_visit_revision: sableCurrent0.revision,
      });
      const sableControl0 = (await request<Appointment>(
        owner, "/api/appointments/" + sableVisit.appointment.id)).data.decision_control!;
      await openHistoryAppointment(reception, sable, sableVisit.appointment.id);
      await reception.getByRole("link", { name: "Open visit", exact: true }).click();
      const sableDecision = section(reception, "Follow-up source decision");
      await expect(sableDecision).toBeVisible();
      await sableDecision.getByLabel("Decision", { exact: true }).selectOption("OPTED_OUT");
      await sableDecision.getByLabel("Reason", { exact: true }).fill("Synthetic Sable decision");
      const sableAttempts: Array<{
        method: string; path: string; body: string | null;
        key: string | undefined; marker: string | undefined;
      }> = [];
      reception.on("request", outgoing => {
        if (outgoing.method() === "PATCH" && outgoing.url().includes("/api/visits/" + sableVisit.visitId)) {
          sableAttempts.push({
            method: outgoing.method(),
            path: new URL(outgoing.url()).pathname,
            body: outgoing.postData(),
            key: outgoing.headers()["idempotency-key"],
            marker: outgoing.headers()["x-carepulse-expected-session"],
          });
        }
      });
      let sableSuppressed = false;
      let releaseSable: () => void = () => undefined;
      const sableHold = new Promise<void>(resolve => { releaseSable = resolve; });
      let sableHeld = false;
      let sableReconciled = false;
      await reception.route("**/api/visits/" + sableVisit.visitId, async route => {
        const method = route.request().method();
        if (method === "PATCH" && !sableSuppressed) {
          sableSuppressed = true;
          const upstream = await route.fetch();
          expect(upstream.status()).toBe(200);
          await route.abort("failed");
        } else if (method === "GET" && sableSuppressed && !sableHeld) {
          sableHeld = true;
          const upstream = await route.fetch();
          expect(upstream.status()).toBe(200);
          sableReconciled = true;
          await sableHold;
          await route.fulfill({ response: upstream }).catch(() => undefined);
        } else await route.continue();
      });
      await sableDecision.getByRole("button", { name: "Save source decision", exact: true }).click();
      await expect(sableDecision.getByText(
        "The outcome is not yet confirmed. Check the original request before making another change.",
        { exact: true })).toBeVisible();
      const sableCommitted = (await request<Appointment>(
        owner, "/api/appointments/" + sableVisit.appointment.id)).data;
      expect(sableCommitted.decision_control?.kind).toBe("OPTED_OUT");
      expect(sableCommitted.decision_control?.source_decision_revision)
        .toBe(sableControl0.source_decision_revision + 1);
      await sableDecision.getByRole("button", { name: "Check original request", exact: true }).click();
      await expect.poll(() => sableReconciled).toBe(true);
      await expect(reception.getByRole("button", { name: "Refresh visit", exact: true })).toBeDisabled();
      await reception.goBack();
      await expect(reception.getByText(
        "The previous request may have completed. Check its outcome before making another change.",
        { exact: true })).toBeVisible();
      releaseSable();
      await reception.waitForTimeout(800);
      expect(sableAttempts.length, "zero replay after navigation abort").toBe(1);
      await reception.goForward();
      await expect(section(reception, "Follow-up source decision")
        .locator("dd").filter({ hasText: /^Opted out$/ })).toBeVisible();
      await reception.getByRole("button", { name: "Check original request", exact: true }).click();
      await expect(reception.getByText(
        "The original request has a verified result.", { exact: true })).toBeVisible();
      const sableContinue = reception.getByRole("button", { name: "Review complete — continue", exact: true });
      await expect(reception.getByRole("heading", { name: "Unresolved clinic request", exact: true })).toBeVisible();
      await expect(sableContinue).toHaveCount(1);
      await expect(sableContinue).toBeVisible();
      await sableContinue.click();
      await expect(reception.getByRole("heading", { name: "Unresolved clinic request", exact: true })).toHaveCount(0);
      expect(sableAttempts.length, "original and lawful detached replay recorded").toBe(2);
      const [sableOriginal, sableReplay] = sableAttempts;
      expect(sableReplay.method === sableOriginal.method &&
        sableReplay.path === sableOriginal.path &&
        sableReplay.body === sableOriginal.body &&
        sableReplay.key === sableOriginal.key &&
        sableReplay.marker === sableOriginal.marker,
      "detached replay preserves exact original method, path, body, key and marker").toBe(true);
      const sableAfter = (await request<Appointment>(
        owner, "/api/appointments/" + sableVisit.appointment.id)).data;
      expect(sableAfter.decision_control?.source_decision_revision)
        .toBe(sableCommitted.decision_control!.source_decision_revision);
      await reception.unroute("**/api/visits/" + sableVisit.visitId);
    }

    {
      // Recovery ordering (definitive invalidation -> detached replay):
      // no validated receipt exists. The first attached reconciliation is
      // denied definitively on the reconcile read (same session), which
      // clears the workspace. The shell obligation then reconciles fresh
      // under the original session and replays the exact original command
      // once; a still-denied reconciliation dispatches zero replay.
      if (privateFixture(["clear-source"]) !== "SOURCE_RESET") throw new Error("Synthetic U-06 source reset unavailable");
      await login(reception, receptionEmail, password);
      const widgeon = await patient(owner, "Widgeon");
      const widgeonVisit = await admitEmergency(owner, widgeon);
      const widgeonDetail0 = await request<Appointment>(owner, "/api/appointments/" + widgeonVisit.appointment.id);
      const widgeonCurrent0 = await request<Visit>(owner, "/api/visits/" + widgeonVisit.visitId);
      await request(owner, "/api/visits/" + widgeonVisit.visitId + "/complete", "POST", {
        examination_occurred: true,
        expected_appointment_revision: widgeonDetail0.data.revision,
        expected_visit_revision: widgeonCurrent0.revision,
      });
      const widgeonControl0 = (await request<Appointment>(
        owner, "/api/appointments/" + widgeonVisit.appointment.id)).data.decision_control!;
      await openHistoryAppointment(reception, widgeon, widgeonVisit.appointment.id);
      await reception.getByRole("link", { name: "Open visit", exact: true }).click();
      const widgeonDecision = section(reception, "Follow-up source decision");
      await expect(widgeonDecision).toBeVisible();
      await widgeonDecision.getByLabel("Decision", { exact: true }).selectOption("OPTED_OUT");
      await widgeonDecision.getByLabel("Reason", { exact: true }).fill("Synthetic Widgeon decision");
      const widgeonAttempts: Array<{
        method: string; path: string; body: string | null;
        key: string | undefined; marker: string | undefined;
      }> = [];
      reception.on("request", outgoing => {
        if (outgoing.method() === "PATCH" && outgoing.url().includes("/api/visits/" + widgeonVisit.visitId)) {
          widgeonAttempts.push({
            method: outgoing.method(),
            path: new URL(outgoing.url()).pathname,
            body: outgoing.postData(),
            key: outgoing.headers()["idempotency-key"],
            marker: outgoing.headers()["x-carepulse-expected-session"],
          });
        }
      });
      let widgeonSuppressed = false;
      let denyGets = false;
      await reception.route("**/api/visits/" + widgeonVisit.visitId, async route => {
        const method = route.request().method();
        if (method === "PATCH" && !widgeonSuppressed) {
          widgeonSuppressed = true;
          const upstream = await route.fetch();
          expect(upstream.status()).toBe(200);
          await route.abort("failed");
        } else if (method === "GET" && denyGets) {
          await route.fulfill({ status: 403, contentType: "application/json",
            body: JSON.stringify({ error: { code: "FORBIDDEN",
              message: "Synthetic reconciliation denial", request_id: randomUUID() } }) });
        } else await route.continue();
      });
      await widgeonDecision.getByRole("button", { name: "Save source decision", exact: true }).click();
      await expect(widgeonDecision.getByText(
        "The outcome is not yet confirmed. Check the original request before making another change.",
        { exact: true })).toBeVisible();
      const widgeonCommitted = (await request<Appointment>(
        owner, "/api/appointments/" + widgeonVisit.appointment.id)).data;
      expect(widgeonCommitted.decision_control?.kind).toBe("OPTED_OUT");
      expect(widgeonCommitted.decision_control?.source_decision_revision)
        .toBe(widgeonControl0.source_decision_revision + 1);
      denyGets = true;
      await widgeonDecision.getByRole("button", { name: "Check original request", exact: true }).click();
      await expect(reception.getByText(
        "The previous request may have completed. Check its outcome before making another change.",
        { exact: true })).toBeVisible({ timeout: 30_000 });
      await expect(reception.getByText("This visit is unavailable.", { exact: true })).toBeVisible();
      expect(widgeonAttempts.length, "no replay on the denied reconciliation").toBe(1);
      await reception.getByRole("button", { name: "Check original request", exact: true }).click();
      await expect(reception.getByText(
        "The outcome could not be established. Keep the original request and try again.",
        { exact: true })).toBeVisible();
      expect(widgeonAttempts.length, "zero replay while reconciliation is denied").toBe(1);
      denyGets = false;
      await reception.getByRole("button", { name: "Check original request", exact: true }).click();
      await expect(reception.getByText(
        "The original request has a verified result.", { exact: true })).toBeVisible();
      expect(widgeonAttempts.length, "original and lawful detached replay recorded").toBe(2);
      const [widgeonOriginal, widgeonReplay] = widgeonAttempts;
      expect(widgeonReplay.method === widgeonOriginal.method &&
        widgeonReplay.path === widgeonOriginal.path &&
        widgeonReplay.body === widgeonOriginal.body &&
        widgeonReplay.key === widgeonOriginal.key &&
        widgeonReplay.marker === widgeonOriginal.marker,
      "detached replay after invalidation preserves exact original method, path, body, key and marker").toBe(true);
      const widgeonAfter = (await request<Appointment>(
        owner, "/api/appointments/" + widgeonVisit.appointment.id)).data;
      expect(widgeonAfter.decision_control?.source_decision_revision)
        .toBe(widgeonCommitted.decision_control!.source_decision_revision);
      const widgeonContinue = reception.getByRole("button", { name: "Review complete — continue", exact: true });
      await expect(widgeonContinue).toBeVisible();
      await widgeonContinue.click();
      await expect(reception.getByRole("heading", { name: "Unresolved clinic request", exact: true })).toHaveCount(0);
      await reception.unroute("**/api/visits/" + widgeonVisit.visitId);
    }

    {
      // Recovery ordering (detached replay): the extension POST commits
      // but its response is lost; after detachment and remount the shell
      // obligation reconciles the frozen pair fresh and replays the
      // exact original command once under the original session.
      const { admitted, confirmedAppt, before, ext } = await buildHistorical("Tamarind");
      const chosen = dayAfter(before.followup_control!.extension_evidence!.effective_deadline, 2);
      const tamarindAttempts: Array<{
        method: string; path: string; body: string | null;
        key: string | undefined; marker: string | undefined;
      }> = [];
      reception.on("request", outgoing => {
        if (outgoing.method() === "POST" && outgoing.url().endsWith("/extend-followup") &&
            outgoing.url().includes(admitted.visitId)) {
          tamarindAttempts.push({
            method: outgoing.method(),
            path: new URL(outgoing.url()).pathname,
            body: outgoing.postData(),
            key: outgoing.headers()["idempotency-key"],
            marker: outgoing.headers()["x-carepulse-expected-session"],
          });
        }
      });
      let tamarindSuppressed = false;
      await reception.route("**/api/visits/" + admitted.visitId + "/extend-followup", async route => {
        if (route.request().method() === "POST" && !tamarindSuppressed) {
          tamarindSuppressed = true;
          const upstream = await route.fetch();
          expect(upstream.status()).toBe(201);
          await route.abort("failed");
        } else await route.continue();
      });
      await ext.getByLabel("New deadline date (Cairo)", { exact: true }).fill(chosen);
      await ext.getByLabel("Reason for extension", { exact: true }).fill("Synthetic Tamarind extension");
      await ext.getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
      await expect(ext.getByText(
        "The outcome is not yet confirmed. Check the original request before making another change.",
        { exact: true })).toBeVisible();
      const tamarindCommitted = (await request<Appointment>(owner, "/api/appointments/" + confirmedAppt.id)).data;
      expect(tamarindCommitted.followup_control?.current_extension?.extended_deadline).toBe(chosen);
      expect(tamarindCommitted.followup_control?.authorization_revision)
        .toBe(before.followup_control!.authorization_revision + 1);
      await reception.goBack();
      await expect(reception.getByText(
        "The previous request may have completed. Check its outcome before making another change.",
        { exact: true })).toBeVisible();
      await reception.goForward();
      await expect(section(reception, "Follow-up source decision")).toBeVisible();
      await reception.getByRole("button", { name: "Check original request", exact: true }).click();
      await expect(reception.getByText(
        "The original request has a verified result.", { exact: true })).toBeVisible();
      const tamarindContinue = reception.getByRole("button", { name: "Review complete — continue", exact: true });
      await expect(reception.getByRole("heading", { name: "Unresolved clinic request", exact: true })).toBeVisible();
      await expect(tamarindContinue).toHaveCount(1);
      await expect(tamarindContinue).toBeVisible();
      await tamarindContinue.click();
      await expect(reception.getByRole("heading", { name: "Unresolved clinic request", exact: true })).toHaveCount(0);
      expect(tamarindAttempts.length, "original and detached replay attempts recorded").toBe(2);
      const [tamarindOriginal, tamarindReplay] = tamarindAttempts;
      expect(tamarindReplay.method === tamarindOriginal.method &&
        tamarindReplay.path === tamarindOriginal.path &&
        tamarindReplay.body === tamarindOriginal.body &&
        tamarindReplay.key === tamarindOriginal.key &&
        tamarindReplay.marker === tamarindOriginal.marker,
      "detached extension replay preserves exact original method, path, body, key and marker").toBe(true);
      const tamarindAfter = (await request<Appointment>(owner, "/api/appointments/" + confirmedAppt.id)).data;
      expect(tamarindAfter.followup_control?.current_extension?.extended_deadline).toBe(chosen);
      expect(tamarindAfter.followup_control?.authorization_revision)
        .toBe(tamarindCommitted.followup_control!.authorization_revision);
      await reception.unroute("**/api/visits/" + admitted.visitId + "/extend-followup");
    }

    {
      // Recovery ordering (detached refusal): the extension POST never
      // reaches the server (aborted at the route), so no receipt exists.
      // A concurrent authorized decision change lands while the detached
      // reconciliation response is held and the visit remounts; the
      // frozen replay is obsolete and the server fences it (409) with
      // zero extension effect.
      const { admitted, confirmedAppt, before, ext } = await buildHistorical("Vesper");
      const chosen = dayAfter(before.followup_control!.extension_evidence!.effective_deadline, 2);
      let vesperPosts = 0;
      let vesperReplayStatus = 0;
      reception.on("request", outgoing => {
        if (outgoing.method() === "POST" && outgoing.url().endsWith("/extend-followup") &&
            outgoing.url().includes(admitted.visitId)) vesperPosts += 1;
      });
      let vesperSuppressed = false;
      await reception.route("**/api/visits/" + admitted.visitId + "/extend-followup", async route => {
        if (route.request().method() !== "POST") { await route.continue(); return; }
        if (!vesperSuppressed) {
          vesperSuppressed = true;
          await route.abort("failed");
        } else {
          const upstream = await route.fetch();
          vesperReplayStatus = upstream.status();
          await route.fulfill({ response: upstream });
        }
      });
      let releaseVesper: () => void = () => undefined;
      const vesperHold = new Promise<void>(resolve => { releaseVesper = resolve; });
      let vesperHeld = false;
      let vesperReconciled = false;
      await reception.route("**/api/visits/" + admitted.visitId, async route => {
        if (route.request().method() !== "GET" || !vesperSuppressed || vesperHeld) {
          await route.continue();
          return;
        }
        vesperHeld = true;
        const upstream = await route.fetch();
        expect(upstream.status()).toBe(200);
        vesperReconciled = true;
        await vesperHold;
        await route.fulfill({ response: upstream }).catch(() => undefined);
      });
      await ext.getByLabel("New deadline date (Cairo)", { exact: true }).fill(chosen);
      await ext.getByLabel("Reason for extension", { exact: true }).fill("Synthetic Vesper extension");
      await ext.getByRole("button", { name: "Extend Follow-up deadline", exact: true }).click();
      await expect(ext.getByText(
        "The outcome is not yet confirmed. Check the original request before making another change.",
        { exact: true })).toBeVisible();
      const vesperCommitted = (await request<Appointment>(owner, "/api/appointments/" + confirmedAppt.id)).data;
      expect(vesperCommitted.followup_control?.current_extension ?? null).toBeNull();
      expect(vesperCommitted.followup_control?.authorization_revision)
        .toBe(before.followup_control!.authorization_revision);
      await reception.goBack();
      await expect(reception.getByText(
        "The previous request may have completed. Check its outcome before making another change.",
        { exact: true })).toBeVisible();
      await reception.getByRole("button", { name: "Check original request", exact: true }).click();
      await expect.poll(() => vesperReconciled).toBe(true);
      await reception.goForward();
      const vesperControlNow = (await request<Appointment>(
        owner, "/api/appointments/" + confirmedAppt.id)).data.followup_control!;
      await request(owner, "/api/visits/" + admitted.visitId, "PATCH", {
        followup_decision: { kind: "OPTED_OUT", reason: "Synthetic Vesper concurrent decision" },
        expected_visit_revision: vesperControlNow.visit_revision,
        expected_source_decision_revision: vesperControlNow.source_decision_revision,
        expected_followup_revision: vesperControlNow.followup_revision,
      });
      releaseVesper();
      await expect(reception.getByText(
        "The outcome could not be established. Keep the original request and try again.",
        { exact: true })).toBeVisible();
      expect(vesperPosts, "original and fenced replay attempts").toBe(2);
      expect(vesperReplayStatus, "obsolete replay fenced by server revisions").toBe(409);
      const vesperAfter = (await request<Appointment>(owner, "/api/appointments/" + confirmedAppt.id)).data;
      expect(vesperAfter.followup_control?.current_extension ?? null).toBeNull();
      expect(vesperAfter.followup_control?.authorization_revision)
        .toBe(before.followup_control!.authorization_revision);
      await reception.unroute("**/api/visits/" + admitted.visitId + "/extend-followup");
      await reception.unroute("**/api/visits/" + admitted.visitId);
      // Authority loss clears the retained unresolved entry; a fresh
      // login restores a clean session for the remaining phases.
      const vesperStaffRoute = "/api/staff/receptionists/" + staffId;
      const vesperStaff = (await request<{ revision: number; security_revision: number }>(owner, vesperStaffRoute)).data;
      await request(owner, vesperStaffRoute + "/permissions", "PATCH", {
        reason,
        expected_revision: vesperStaff.revision,
        expected_security_revision: vesperStaff.security_revision,
        operational_manager: true,
      });
      await reception.evaluate(() => window.dispatchEvent(new Event("focus"))).catch(() => undefined);
      await reception.waitForURL(origin + "/auth/login");
      if (privateFixture(["clear-source"]) !== "SOURCE_RESET") throw new Error("Synthetic U-06 source reset unavailable");
      await login(reception, receptionEmail, password);
      await reception.goto("/visits/" + admitted.visitId);
      await expect(reception.getByRole("heading", { name: "Unresolved clinic request", exact: true })).toHaveCount(0);
      const vesperStaff2 = (await request<{ revision: number; security_revision: number }>(owner, vesperStaffRoute)).data;
      await request(owner, vesperStaffRoute + "/permissions", "PATCH", {
        reason,
        expected_revision: vesperStaff2.revision,
        expected_security_revision: vesperStaff2.security_revision,
        operational_manager: false,
      });
      if (privateFixture(["clear-source"]) !== "SOURCE_RESET") throw new Error("Synthetic U-06 source reset unavailable");
      await login(reception, receptionEmail, password);
    }

    {
      // Recovery ordering (detached authority loss): revocation lands
      // while the detached reconciliation response is held. The entry
      // clears with the shell signal, zero replay is dispatched, and a
      // fresh login sees the single committed effect unadopted.
      const umbra = await patient(owner, "Umbra");
      const umbraVisit = await admitEmergency(owner, umbra);
      const umbraDetail0 = await request<Appointment>(owner, "/api/appointments/" + umbraVisit.appointment.id);
      const umbraCurrent0 = await request<Visit>(owner, "/api/visits/" + umbraVisit.visitId);
      await request(owner, "/api/visits/" + umbraVisit.visitId + "/complete", "POST", {
        examination_occurred: true,
        expected_appointment_revision: umbraDetail0.data.revision,
        expected_visit_revision: umbraCurrent0.revision,
      });
      const umbraControl0 = (await request<Appointment>(
        owner, "/api/appointments/" + umbraVisit.appointment.id)).data.decision_control!;
      await openHistoryAppointment(reception, umbra, umbraVisit.appointment.id);
      await reception.getByRole("link", { name: "Open visit", exact: true }).click();
      const umbraDecision = section(reception, "Follow-up source decision");
      await expect(umbraDecision).toBeVisible();
      await umbraDecision.getByLabel("Decision", { exact: true }).selectOption("OPTED_OUT");
      await umbraDecision.getByLabel("Reason", { exact: true }).fill("Synthetic Umbra decision");
      let umbraPatches = 0;
      reception.on("request", outgoing => {
        if (outgoing.method() === "PATCH" && outgoing.url().includes("/api/visits/" + umbraVisit.visitId)) {
          umbraPatches += 1;
        }
      });
      let umbraSuppressed = false;
      let releaseUmbra: () => void = () => undefined;
      const umbraHold = new Promise<void>(resolve => { releaseUmbra = resolve; });
      let umbraHeld = false;
      let umbraReconciled = false;
      await reception.route("**/api/visits/" + umbraVisit.visitId, async route => {
        const method = route.request().method();
        if (method === "PATCH" && !umbraSuppressed) {
          umbraSuppressed = true;
          const upstream = await route.fetch();
          expect(upstream.status()).toBe(200);
          await route.abort("failed");
        } else if (method === "GET" && umbraSuppressed && !umbraHeld) {
          umbraHeld = true;
          const upstream = await route.fetch();
          expect(upstream.status()).toBe(200);
          umbraReconciled = true;
          await umbraHold;
          await route.fulfill({ response: upstream }).catch(() => undefined);
        } else await route.continue();
      });
      await umbraDecision.getByRole("button", { name: "Save source decision", exact: true }).click();
      await expect(umbraDecision.getByText(
        "The outcome is not yet confirmed. Check the original request before making another change.",
        { exact: true })).toBeVisible();
      const umbraCommitted = (await request<Appointment>(
        owner, "/api/appointments/" + umbraVisit.appointment.id)).data;
      expect(umbraCommitted.decision_control?.kind).toBe("OPTED_OUT");
      expect(umbraCommitted.decision_control?.source_decision_revision)
        .toBe(umbraControl0.source_decision_revision + 1);
      await reception.goBack();
      await expect(reception.getByText(
        "The previous request may have completed. Check its outcome before making another change.",
        { exact: true })).toBeVisible();
      await reception.getByRole("button", { name: "Check original request", exact: true }).click();
      await expect.poll(() => umbraReconciled).toBe(true);
      const umbraStaffRoute = "/api/staff/receptionists/" + staffId;
      const umbraStaff = (await request<{ revision: number; security_revision: number }>(owner, umbraStaffRoute)).data;
      await request(owner, umbraStaffRoute + "/permissions", "PATCH", {
        reason,
        expected_revision: umbraStaff.revision,
        expected_security_revision: umbraStaff.security_revision,
        operational_manager: true,
      });
      releaseUmbra();
      await reception.evaluate(() => window.dispatchEvent(new Event("focus"))).catch(() => undefined);
      await reception.waitForURL(origin + "/auth/login");
      expect(umbraPatches, "zero replay after detached authority loss").toBe(1);
      const umbraAfter = (await request<Appointment>(
        owner, "/api/appointments/" + umbraVisit.appointment.id)).data;
      expect(umbraAfter.decision_control?.kind).toBe("OPTED_OUT");
      expect(umbraAfter.decision_control?.source_decision_revision)
        .toBe(umbraCommitted.decision_control!.source_decision_revision);
      await reception.unroute("**/api/visits/" + umbraVisit.visitId);
      if (privateFixture(["clear-source"]) !== "SOURCE_RESET") throw new Error("Synthetic U-06 source reset unavailable");
      await login(reception, receptionEmail, password);
      await reception.goto("/visits/" + umbraVisit.visitId);
      await expect(section(reception, "Follow-up source decision")
        .locator("dd").filter({ hasText: /^Opted out$/ })).toBeVisible();
      await expect(reception.getByRole("heading", { name: "Unresolved clinic request", exact: true })).toHaveCount(0);
      await expect(section(reception, "Follow-up source decision")
        .getByRole("button", { name: "Check original request", exact: true })).toHaveCount(0);
      const umbraStaff2 = (await request<{ revision: number; security_revision: number }>(owner, umbraStaffRoute)).data;
      await request(owner, umbraStaffRoute + "/permissions", "PATCH", {
        reason,
        expected_revision: umbraStaff2.revision,
        expected_security_revision: umbraStaff2.security_revision,
        operational_manager: false,
      });
      if (privateFixture(["clear-source"]) !== "SOURCE_RESET") throw new Error("Synthetic U-06 source reset unavailable");
      await login(reception, receptionEmail, password);
    }

    console.log("US6_PHASE older-active-reopen-arabic");
    const golf = await patient(owner, "Golf");
    const golfVisit = await admitEmergency(owner, golf);
    await openHistoryAppointment(owner, golf, golfVisit.appointment.id);
    await owner.getByRole("link", { name: "Open visit", exact: true }).click();
    await expect(owner.getByRole("heading", { name: nameOf(golf), exact: true })).toBeVisible();
    await expect(owner.getByText("In examination", { exact: true }).first()).toBeVisible();
    await owner.getByRole("button", { name: "العربية", exact: true }).click();
    await expect(owner.locator("html")).toHaveAttribute("dir", "rtl");
    await expect(owner.getByRole("heading", { name: "التوثيق الإكلينيكي", exact: true })).toBeVisible();
    await owner.getByRole("button", { name: "English", exact: true }).click();
    await expect(owner.getByRole("heading", { name: "Clinical documentation", exact: true })).toBeVisible();
    // Leave the older active visit open: midnight review never closes it here.
    expect((await request<Visit>(owner, "/api/visits/" + golfVisit.visitId)).data.status).toBe("In Examination");
  } catch (error) {
    primaryError = error;
  }
  // Cleanup errors are meaningful: surface the first one when the body
  // passed, and never let cleanup replace a primary failure.
  let cleanupError: unknown;
  try { await retainedDoctorContext?.close(); } catch (error) { cleanupError ??= error; }
  try { await ownerContext.close(); } catch (error) { cleanupError ??= error; }
  try { await receptionContext.close(); } catch (error) { cleanupError ??= error; }
  if (primaryError) throw primaryError;
  if (cleanupError) throw cleanupError;
});
