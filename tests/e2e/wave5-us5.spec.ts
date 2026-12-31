import { execFileSync } from "node:child_process";
import { randomBytes, randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Locator, type Page, type Route } from "@playwright/test";
import { holdMutationDispatch, persistedHistoryReturn } from "./session-continuity";

const origin = "http://127.0.0.1:3000";
const repository = resolve(__dirname, "../..");
const ownerEmail = "wave5-us5-owner@example.invalid";
const receptionEmail = "wave5-us5-receptionist@example.invalid";
const reason = "Synthetic U-05 acceptance";
const none = { discount_type: "NONE", discount_value: "0.00", discount_reason: null };

type Envelope<T> = { data: T; revision: number };
type Session = { id: string; organization_id: string; role: string; operational_manager: boolean; revision: number; session_marker: string };
type Patient = { id: string; name_parts: string[] };
type Quote = { base_egp: string; net_egp: string; price_revision: number; classification?: string };
type Slots = { booking_mode: string; open_eligible: boolean; candidates: unknown[]; schedule_revision: number; capacity_revision?: number };
type Appointment = { id: string; patient_id: string; service_date: string; status: string; classification: string; lane: string; number: number; revision: number };
type QueueEntry = {
  queue_entry_id: string; appointment_id: string; patient_id: string; patient_name: string;
  classification: string; booking_number: number; position: number; routine_rank: number | null;
  appointment_revision: number; queue_entry_revision: number;
};
type Queue = {
  service_date: string; lane: string; queue_day_revision: number; routine_cursor: number;
  control_revision: number; capacity_policy_version: number; admission_policy_version: number;
  paused: boolean; admission_mode: string; examination_capacity: number;
  active_in_examination_count: number; total_waiting: number; entries: QueueEntry[];
};

function disposableProject() {
  const project = process.env.CP_CI_PROJECT ?? "";
  if (process.env.CI !== "true" || !/^carepulse-ci-[0-9]+-[0-9]+$/.test(project) ||
      process.env.COMPOSE_PROJECT_NAME !== project) throw new Error("U-05 requires disposable Compose CI");
  return project;
}

function compose(profile: "test" | "sender", args: string[]) {
  try {
    return execFileSync("docker", ["compose", "-p", disposableProject(), "--profile", profile, "run", "--rm", "--no-deps", "-T", ...args], {
      cwd: repository, encoding: "utf8", timeout: 30_000, maxBuffer: 64 * 1024, stdio: ["ignore", "pipe", "pipe"],
    }).trim();
  } catch { throw new Error("Disposable U-05 fixture process failed"); }
}

function privateFixture(args: string[]) {
  const migration = process.env.CP_MIGRATION_SECRET_FILE;
  const config = process.env.CP_WAVE5_COMPOSE_CONFIG_PATH;
  if (!migration || !config) throw new Error("Missing private U-05 fixture inputs");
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
      proof: params.get("proof"), name: "Synthetic U-05 staff", password };
    if (!intent.organization_id || !intent.invitation_id || !intent.proof) throw new Error();
    if (privateFixture(["clear-source"]) !== "SOURCE_RESET") throw new Error();
    await page.goto("/auth/login");
    await request(page, "/api/auth/invite-accept", "POST", intent);
    await request(page, "/api/auth/login", "POST", { email, password });
    await page.goto("/reception");
    await expect(page.getByRole("heading", { name: "Reception queue", exact: true })).toBeVisible();
  } catch { throw new Error("Synthetic U-05 activation/login failed"); }
}

async function inviteReceptionist(owner: Page, reception: Page, organization: string, password: string) {
  const { data: staff } = await request<{ id: string; revision: number; security_revision: number }>(
    owner, "/api/staff/receptionists", "POST", { email: receptionEmail, name: "Synthetic U-05 Receptionist", reason }, 201);
  await request(owner, "/api/staff/receptionists/" + staff.id + "/invite", "POST", {
    reason, expected_revision: staff.revision, expected_security_revision: staff.security_revision,
  });
  if (!/^[0-9a-f-]{36}$/i.test(organization) ||
      compose("sender", ["sender", "--organization-id", organization]) !== "SENT") throw new Error("Synthetic U-05 invitation unavailable");
  const link = compose("test", ["test", "python", "tests/e2e/extract_mailpit_invitation.py", "--recipient", receptionEmail, "--kind", "invite"]);
  await activate(reception, link, receptionEmail, password);
  const actor = (await request<Session>(reception, "/api/session")).data;
  expect(actor).toMatchObject({ organization_id: organization, role: "RECEPTIONIST", operational_manager: false });
}

async function pricing(page: Page, standard: string, initialize = false) {
  const current = await request<{ price_revision: number }>(page, "/api/settings/pricing");
  const full = await request<{ followup_last_day_inclusive: number; followup_revision: number }>(page, "/api/settings/pricing");
  return request(page, "/api/settings/pricing", "PATCH", {
    standard_new_exam_egp: standard, expected_price_revision: current.revision, reason,
    ...(initialize ? { preferential_followup_egp: "40.00" } : {}),
    ...(initialize && full.data.followup_last_day_inclusive !== 7 ?
      { followup_last_day_inclusive: 7, expected_followup_revision: full.data.followup_revision } : {}),
  });
}

async function setUrgent(owner: Page, base: string) {
  const current = await request<{ price_revision: number }>(owner, "/api/settings/pricing");
  await request(owner, "/api/settings/pricing", "PATCH", {
    urgent_base_egp: base, urgent_enabled: true, expected_price_revision: current.revision, reason,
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
    name_parts: ["Synthetic", "US5", suffix], phone_raw: "01012345678", date_of_birth: "1990-01-01",
  }, 201)).data;
}

const nameOf = (record: Patient) => record.name_parts.join(" ");

function cairoToday() {
  const parts = new Intl.DateTimeFormat("en-GB", { timeZone: "Africa/Cairo", calendar: "gregory",
    numberingSystem: "latn", year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(new Date());
  const part = (type: string) => parts.find(entry => entry.type === type)?.value;
  return [part("year"), part("month"), part("day")].join("-");
}

async function apiBook(page: Page, record: Patient, date: string) {
  const slots = (await request<Slots>(page, "/api/slots?service_date=" + date)).data;
  const quote = (await request<{ price_quote: Quote }>(page,
    "/api/settings/pricing?service_type=NEW_EXAMINATION&discount_type=NONE&discount_value=0.00")).data.price_quote;
  return (await request<Appointment>(page, "/api/appointments", "POST", {
    patient_id: record.id, service_date: date, requested_service_type: "NEW_EXAMINATION", discount: none,
    expected_base_egp: quote.base_egp, expected_net_egp: quote.net_egp, expected_price_revision: quote.price_revision,
    expected_schedule_revision: slots.schedule_revision,
    ...(slots.capacity_revision !== undefined ? { expected_capacity_revision: slots.capacity_revision } : {}),
  }, 201)).data;
}

async function queueOf(page: Page, date: string, lane: "MAIN" | "EMERGENCY") {
  return (await request<Queue>(page, `/api/queue?date=${date}&lane=${lane}&limit=100&offset=0`)).data;
}

async function checkIn(page: Page, appointment: Appointment, lane: "MAIN" | "EMERGENCY") {
  const queue = await queueOf(page, appointment.service_date, lane);
  return (await request<{ appointment_id: string; queue_entry_id: string }>(
    page, `/api/appointments/${appointment.id}/check-in`, "POST", {
      physical_presence_confirmed: true, expected_appointment_revision: 0,
      expected_queue_day_revision: queue.queue_day_revision,
    })).data;
}

async function setCapacity(page: Page, date: string, capacity: number) {
  const queue = await queueOf(page, date, "MAIN");
  await request(page, "/api/queue/capacity", "PATCH", {
    capacity, expected_capacity_revision: queue.capacity_policy_version,
    expected_control_revision: queue.control_revision,
  });
}

async function emergency(page: Page, record: Patient) {
  const priceRevision = (await request<{ price_revision: number }>(page, "/api/settings/pricing")).data.price_revision;
  return (await request<Appointment>(page, "/api/intake/emergency", "POST", {
    patient_id: record.id, physical_presence_confirmed: true, discount: none,
    expected_base_egp: "100.00", expected_net_egp: "100.00", expected_price_revision: priceRevision,
  }, 201)).data;
}

async function urgent(page: Page, record: Patient) {
  const quote = (await request<{ price_quote: Quote }>(page,
    "/api/settings/pricing?classification=URGENT&service_type=NEW_EXAMINATION&discount_type=NONE&discount_value=0.00")).data.price_quote;
  const slots = (await request<Slots>(page, "/api/slots?service_date=" + cairoToday())).data;
  return (await request<Appointment>(page, "/api/intake/urgent", "POST", {
    patient_id: record.id, discount: none,
    expected_base_egp: quote.base_egp, expected_net_egp: quote.net_egp, expected_price_revision: quote.price_revision,
    expected_schedule_revision: slots.schedule_revision,
    ...(slots.capacity_revision !== undefined ? { expected_capacity_revision: slots.capacity_revision } : {}),
    physical_presence_confirmed: true,
  }, 201)).data;
}

function laneRegion(page: Page, lane: "MAIN" | "EMERGENCY", locale: "en" | "ar" = "en") {
  const name = lane === "MAIN"
    ? (locale === "ar" ? "المسار الرئيسي" : "MAIN lane")
    : (locale === "ar" ? "مسار الطوارئ" : "Emergency lane");
  return page.getByRole("region", { name });
}

async function openAdmission(page: Page, name: string, lane: "MAIN" | "EMERGENCY") {
  const row = laneRegion(page, lane).getByRole("listitem").filter({ hasText: name });
  await expect(row).toHaveCount(1);
  await row.getByRole("button", { name: "Admit" }).click();
  const panel = page.getByRole("region", { name: "Admit patient" });
  await expect(panel).toBeVisible();
  return panel;
}

async function openDoctor(page: Page, name: string, lane: "MAIN" | "EMERGENCY") {
  const row = laneRegion(page, lane).getByRole("listitem").filter({ hasText: name });
  const control = row.getByRole("button", { name: "Doctor controls" });
  const accessible = (await control.getAttribute("aria-label")) ?? "";
  expect(accessible).toContain(lane === "MAIN" ? "MAIN lane" : "Emergency lane");
  expect(accessible).toMatch(/booking #\d+/);
  await control.click();
  const panel = page.getByRole("region", { name: "Doctor queue controls" });
  await expect(panel).toBeVisible();
  return panel;
}

async function confirmAdmission(page: Page, panel: Locator) {
  const [response] = await Promise.all([
    page.waitForResponse(reply => reply.url().includes("/api/queue/admit") && reply.request().method() === "POST"),
    panel.getByRole("button", { name: "Confirm admission" }).click(),
  ]);
  expect(response.status()).toBe(200);
  return (await response.json() as Envelope<{ visit_id: string }>).data;
}

async function cursorOf(page: Page) {
  return (await page.locator("dt", { hasText: "Routine missed-turn cursor" })
    .locator("xpath=following-sibling::dd").first().textContent())?.trim();
}

// Hold one real committed response inside its route so the pending guarded context
// stays observable; releasing it delivers the same response the server produced.
async function heldPost(page: Page, pattern: string | RegExp) {
  const gate = Promise.withResolvers<void>();
  await page.route(pattern, async route => {
    if (route.request().method() !== "POST") { await route.continue(); return; }
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    await gate.promise;
    await route.fulfill({ response });
  });
  return () => gate.resolve();
}

type FocusProbeWindow = Window & {
  __doctorFocusProbe?: { events: string[]; stop: () => string[] };
};

// Two animation frames after an observed DOM state: React passive effects
// for that commit (e.g. focus restoration) run before the second paint, and
// a blocked main thread delays the frames rather than letting the check pass
// early. Fail-closed if rAF is throttled; no timeout increase, no sleep.
async function settleFrames(page: Page) {
  await page.evaluate(() => new Promise<void>(resolve => {
    requestAnimationFrame(() => requestAnimationFrame(() => resolve()));
  }));
}

type HeldResponse = { status?: number; body?: string; release: () => Promise<void> };
type HeldResponseWindow = Window & { __heldQueueResponse?: HeldResponse };

// Hold a completed fetch just before the app receives it, mirroring the U-02 late
// response technique: the response exists, but authority may change before delivery.
async function holdQueueResponse(page: Page, path: string, method: "POST" | "PATCH") {
  await page.evaluate(({ path, method }) => {
    const host = window as HeldResponseWindow;
    if (host.__heldQueueResponse) throw new Error("Queue response gate already installed");
    const nativeFetch = window.fetch;
    const held = Promise.withResolvers<void>();
    const delivered = Promise.withResolvers<void>();
    const gate: HeldResponse = { release: async () => {
      window.fetch = nativeFetch;
      delete host.__heldQueueResponse;
      held.resolve();
      if (gate.status !== undefined) await delivered.promise;
    } };
    host.__heldQueueResponse = gate;
    window.fetch = async (input, init) => {
      const url = new URL(input instanceof Request ? input.url : String(input), location.origin);
      if (url.pathname !== path || init?.method !== method) return nativeFetch.call(window, input, init);
      window.fetch = nativeFetch;
      const response = await nativeFetch.call(window, input, init);
      gate.status = response.status;
      gate.body = await response.clone().text();
      await held.promise;
      delivered.resolve();
      return response;
    };
  }, { path, method });
  return {
    committed: async () => {
      await page.waitForFunction(() => (window as HeldResponseWindow).__heldQueueResponse?.status !== undefined);
      return page.evaluate(() => {
        const gate = (window as HeldResponseWindow).__heldQueueResponse;
        return { status: gate?.status ?? 0, body: gate?.body ?? "" };
      });
    },
    release: async () => {
      await page.evaluate(async () => {
        const gate = (window as HeldResponseWindow).__heldQueueResponse;
        if (gate) await gate.release();
      }).catch(() => {});
    },
  };
}

test("reception lanes, placement, admission and Doctor controls stay server authoritative", async ({ browser }) => {
  test.setTimeout(420_000);
  disposableProject();
  const file = process.env.CP_WAVE5_US5_INVITE_LINK_FILE;
  if (!file) throw new Error("Missing private U-05 Owner invitation");
  const password = "Synthetic!" + randomBytes(24).toString("base64url");
  const ownerContext = await browser.newContext({ baseURL: origin, locale: "en-US" });
  const receptionContext = await browser.newContext({ baseURL: origin, locale: "en-US" });
  try {
    const owner = await ownerContext.newPage();
    const reception = await receptionContext.newPage();
    await activate(owner, readFileSync(file, "utf8").trim(), ownerEmail, password);
    const session = (await request<Session>(owner, "/api/session")).data;
    expect(session.role).toBe("DOCTOR_OWNER");
    await inviteReceptionist(owner, reception, session.organization_id, password);

    console.log("US5_PHASE fixture-setup");
    await pricing(owner, "100.00", true);
    await scheduleOpen(owner);
    await setUrgent(owner, "150.00");
    const today = cairoToday();
    const alpha = await patient(owner, "Alpha");
    const bravo = await patient(owner, "Bravo");
    const charlie = await patient(owner, "Charlie");
    const delta = await patient(owner, "Delta");
    const echo = await patient(owner, "Echo");
    const foxtrot = await patient(owner, "Foxtrot");
    const alphaBooked = await apiBook(owner, alpha, today);
    await checkIn(owner, alphaBooked, "MAIN");
    const bravoBooked = await apiBook(owner, bravo, today);
    await checkIn(owner, bravoBooked, "MAIN");
    const urgentAppointment = await urgent(reception, charlie);
    const firstEmergency = await emergency(owner, delta);
    const secondEmergency = await emergency(owner, echo);

    console.log("US5_PHASE independent-lanes");
    await reception.goto("/reception");
    await expect(reception.getByRole("heading", { name: "Reception queue", exact: true })).toBeVisible();
    const mainRows = laneRegion(reception, "MAIN").getByRole("listitem");
    await expect(mainRows).toHaveCount(3);
    await expect(mainRows.nth(0)).toContainText(nameOf(charlie));
    await expect(mainRows.nth(1)).toContainText(nameOf(alpha));
    await expect(mainRows.nth(2)).toContainText(nameOf(bravo));
    await expect(mainRows.nth(0)).toContainText("Position 1");
    await expect(mainRows.nth(0)).toContainText("Booking #");
    const emergencyRows = laneRegion(reception, "EMERGENCY").getByRole("listitem");
    await expect(emergencyRows).toHaveCount(2);
    await expect(emergencyRows.nth(0)).toContainText(nameOf(delta));
    await expect(emergencyRows.nth(1)).toContainText(nameOf(echo));
    expect(firstEmergency.lane).toBe("EMERGENCY");
    expect(secondEmergency.lane).toBe("EMERGENCY");

    console.log("US5_PHASE date-clearing");
    const dateField = reception.getByLabel("Service date");
    await dateField.fill("");
    await expect(reception.getByText("Choose a Cairo service date to load its dated lanes.")).toBeVisible();
    await expect(reception.getByRole("button", { name: "Refresh queues" })).toBeDisabled();
    await expect(laneRegion(reception, "MAIN")).toHaveCount(0);
    await dateField.fill(today);
    await expect(laneRegion(reception, "MAIN").getByRole("listitem").first()).toBeVisible();

    console.log("US5_PHASE marker-matrix");
    const marker = (await request<Session>(reception, "/api/session")).data.session_marker;
    const otherMarker = (await request<Session>(owner, "/api/session")).data.session_marker;
    expect(otherMarker !== marker, "distinct session markers").toBe(true);
    const mainQueue = await queueOf(reception, today, "MAIN");
    const markerHead = mainQueue.entries[0];
    const routineEntries = mainQueue.entries.filter(entry => entry.classification === "ROUTINE");
    const markerTarget = mainQueue.entries.find(entry => entry.appointment_id === urgentAppointment.id)!;
    const markerPairs: { method: "GET" | "POST"; path: string; body?: object }[] = [
      { method: "GET", path: "/api/queue?date=" + today + "&lane=MAIN" },
      { method: "POST", path: "/api/queue/placement", body: { date: today,
        entries: routineEntries.map(entry => ({ queue_entry_id: entry.queue_entry_id,
          routine_rank: entry.routine_rank, expected_queue_entry_revision: entry.queue_entry_revision })) } },
      { method: "POST", path: "/api/queue/admit", body: {
        appointment_id: markerTarget.appointment_id, patient_id: markerTarget.patient_id,
        date: today, lane: "MAIN", expected_appointment_revision: markerTarget.appointment_revision,
        expected_queue_day_revision: mainQueue.queue_day_revision,
        expected_control_revision: mainQueue.control_revision,
        expected_capacity_revision: mainQueue.capacity_policy_version,
        expected_admission_revision: mainQueue.admission_policy_version,
        expected_queue_entry_revision: markerTarget.queue_entry_revision,
        expected_head_appointment_id: markerHead.appointment_id, physical_presence_confirmed: true } },
      { method: "POST", path: "/api/queue/pause", body: {
        paused: true, expected_control_revision: mainQueue.control_revision } },
      { method: "POST", path: "/api/queue/admission-confirmations", body: {
        appointment_id: markerTarget.appointment_id, patient_id: markerTarget.patient_id,
        date: today, lane: "MAIN", expected_appointment_revision: markerTarget.appointment_revision,
        expected_queue_day_revision: mainQueue.queue_day_revision,
        expected_control_revision: mainQueue.control_revision,
        expected_capacity_revision: mainQueue.capacity_policy_version,
        expected_admission_revision: mainQueue.admission_policy_version } },
      { method: "GET", path: "/api/queue/admission-confirmations/usable?appointment_id=" + markerTarget.appointment_id + "&date=" + today + "&lane=MAIN" },
      { method: "POST", path: "/api/queue/admission-confirmations/" + markerTarget.appointment_id + "/revoke", body: {
        expected_control_revision: mainQueue.control_revision, revoke_reason: "Synthetic marker matrix" } },
      { method: "GET", path: "/api/queue/admission-confirmations/revocable?appointment_id=" + markerTarget.appointment_id + "&date=" + today + "&lane=MAIN&limit=10&offset=0" },
    ];
    const variants: { name: string; values: string[] | null }[] = [
      { name: "missing", values: null },
      { name: "malformed", values: ["not-a-marker"] },
      { name: "forged", values: ["0".repeat(64)] },
      { name: "other-session", values: [otherMarker] },
      { name: "duplicate", values: [marker, marker] },
      { name: "combined", values: [marker + ", " + "0".repeat(64)] },
    ];
    const markerState = () => JSON.parse(privateFixture(["marker-state", session.organization_id]));
    const beforeDenials = markerState();
    for (const [index, pair] of markerPairs.entries()) {
      for (const variant of variants) {
        const reply = await reception.evaluate(async ({ method, path, body, values }) => {
          const headers = new Headers({ "X-Requested-With": "XMLHttpRequest" });
          for (const value of values ?? []) headers.append("X-CarePulse-Expected-Session", value);
          if (body) headers.set("Content-Type", "application/json");
          const response = await fetch(path, { method, headers, credentials: "same-origin",
            cache: "no-store", ...(body ? { body } : {}) });
          return { status: response.status, cache: response.headers.get("cache-control"),
            echoed: response.headers.get("x-carepulse-expected-session"),
            text: await response.text() };
        }, { method: pair.method, path: pair.path,
          body: pair.body ? JSON.stringify(pair.body) : null, values: variant.values });
        const label = `pair ${index} ${pair.method} ${variant.name}`;
        expect(reply.status, label).toBe(401);
        expect(reply.cache, label).toBe("no-store");
        expect(reply.echoed, label).toBeNull();
        for (const value of variant.values ?? []) {
          expect(reply.text.includes(value), label + " response omits marker").toBe(false);
        }
        expect(JSON.parse(reply.text).error.code, label).toBe("UNAUTHENTICATED");
      }
    }
    const afterDenials = markerState();
    expect(afterDenials).toEqual(beforeDenials);
    // Positive forwarding per pair: one valid-marker request from the eligible
    // actor, schema-valid but domain-denied, so the watermark delta in a
    // one-request window attributes forwarding to exactly that pair with zero
    // domain, receipt, audit or outbox effect.
    const positiveProbes: { page: Page; marker: string; method: "GET" | "POST"; path: string;
      body?: object; status: number; codes: string[] }[] = [
      { page: reception, marker, method: "GET", path: markerPairs[0].path, status: 200, codes: [] },
      { page: reception, marker, method: "POST", path: "/api/queue/placement", status: 409,
        codes: ["CONFLICT", "STALE_REVISION"], body: { date: today,
          entries: routineEntries.map((entry, index) => ({ queue_entry_id: entry.queue_entry_id,
            expected_queue_entry_revision: entry.queue_entry_revision + (index === 0 ? 1 : 0) })),
          expected_queue_day_revision: mainQueue.queue_day_revision,
          reason: "Synthetic marker positive" } },
      { page: reception, marker, method: "POST", path: "/api/queue/admit", status: 409,
        codes: ["CONFLICT", "STALE_REVISION"], body: {
          ...(markerPairs[2].body as object),
          expected_queue_day_revision: mainQueue.queue_day_revision + 1 } },
      { page: owner, marker: otherMarker, method: "POST", path: "/api/queue/pause", status: 409,
        codes: ["STALE_REVISION"], body: {
          paused: true, expected_control_revision: mainQueue.control_revision + 1 } },
      { page: owner, marker: otherMarker, method: "POST",
        path: "/api/queue/admission-confirmations", status: 409,
        codes: ["CONFLICT", "STALE_REVISION"], body: markerPairs[4].body },
      { page: reception, marker, method: "GET", path: markerPairs[5].path, status: 404,
        codes: ["NOT_FOUND"] },
      { page: owner, marker: otherMarker, method: "POST", path: markerPairs[6].path,
        status: 404, codes: ["NOT_FOUND"], body: markerPairs[6].body },
      { page: owner, marker: otherMarker, method: "GET", path: markerPairs[7].path,
        status: 200, codes: [] },
    ];
    let probeState = afterDenials;
    for (const [index, probe] of positiveProbes.entries()) {
      const reply = await probe.page.evaluate(async ({ method, path, body, marker }) => {
        const headers = new Headers({ "X-Requested-With": "XMLHttpRequest",
          "X-CarePulse-Expected-Session": marker });
        if (body) {
          headers.set("Content-Type", "application/json");
          headers.set("Idempotency-Key", crypto.randomUUID());
        }
        const response = await fetch(path, { method, headers, credentials: "same-origin",
          cache: "no-store", ...(body ? { body } : {}) });
        return { status: response.status,
          echoed: response.headers.get("x-carepulse-expected-session"),
          text: await response.text() };
      }, { method: probe.method, path: probe.path,
        body: probe.body ? JSON.stringify(probe.body) : null, marker: probe.marker });
      const label = `positive pair ${index} ${probe.method} ${probe.path}`;
      expect(reply.status, label).toBe(probe.status);
      expect(reply.echoed, label).toBeNull();
      expect(reply.text.includes(probe.marker), label + " response omits marker").toBe(false);
      if (probe.codes.length) expect(probe.codes, label).toContain(JSON.parse(reply.text).error.code);
      const nextState = markerState();
      expect(nextState.watermark, label).toBeGreaterThan(probeState.watermark);
      expect(nextState.requests, label).toBe(probeState.requests + 1);
      expect(nextState.effects, label).toEqual(probeState.effects);
      probeState = nextState;
    }

    console.log("US5_PHASE placement");
    // Persistent reception-page announcement, excluding RecoveryNotice and transient loading statuses.
    const placementStatusRegion = reception.locator(
      "#clinic-content > div > p[role='status']:has(+ p[role='alert'])");
    await expect(placementStatusRegion).toHaveCount(1);
    await placementStatusRegion.evaluate(node => { (node as HTMLElement & { __u05?: string }).__u05 = "placement-live"; });
    const cursorBefore = await cursorOf(reception);
    await reception.getByRole("button", { name: "Manual Routine placement" }).click();
    let placement = reception.getByRole("region", { name: "Manual Routine placement" });
    await expect(placement).toBeVisible();
    await placement.getByRole("button", { name: `Move ${nameOf(bravo)} up` }).click();
    await placement.getByLabel("Reason").fill("Synthetic U-05 Routine placement");
    await placement.getByRole("button", { name: "Save placement" }).click();
    await expect(placement).toHaveCount(0);
    await expect(placementStatusRegion).toHaveText("The change was confirmed and the queue was refreshed.");
    await expect(placementStatusRegion).toBeVisible();
    expect(await placementStatusRegion.evaluate(node => (node as HTMLElement & { __u05?: string }).__u05)).toBe("placement-live");
    const placed = await queueOf(reception, today, "MAIN");
    expect(placed.entries.filter(entry => entry.classification === "ROUTINE").map(entry => entry.appointment_id))
      .toEqual([bravoBooked.id, alphaBooked.id]);
    expect(await cursorOf(reception)).toBe(cursorBefore);
    expect((await queueOf(reception, today, "EMERGENCY")).entries.map(entry => entry.appointment_id))
      .toEqual([firstEmergency.id, secondEmergency.id]);

    // U-05: consecutive successful placement operations announce on the same live region.
    await reception.getByRole("button", { name: "Manual Routine placement" }).click();
    placement = reception.getByRole("region", { name: "Manual Routine placement" });
    await expect(placement).toBeVisible();
    await placement.getByRole("button", { name: `Move ${nameOf(alpha)} up` }).click();
    await placement.getByLabel("Reason").fill("Synthetic U-05 Routine placement follow-up");
    await placement.getByRole("button", { name: "Save placement" }).click();
    await expect(placement).toHaveCount(0);
    await expect(placementStatusRegion).toHaveText("The change was confirmed and the queue was refreshed.");
    await expect(placementStatusRegion).toBeVisible();
    expect(await placementStatusRegion.evaluate(node => (node as HTMLElement & { __u05?: string }).__u05)).toBe("placement-live");
    const placedAgain = await queueOf(reception, today, "MAIN");
    expect(placedAgain.entries.filter(entry => entry.classification === "ROUTINE").map(entry => entry.appointment_id))
      .toEqual([alphaBooked.id, bravoBooked.id]);

    await reception.getByRole("button", { name: "Manual Routine placement" }).click();
    placement = reception.getByRole("region", { name: "Manual Routine placement" });
    await expect(placement).toBeVisible();
    await placement.getByRole("button", { name: `Move ${nameOf(bravo)} up` }).click();
    await placement.getByLabel("Reason").fill("Synthetic U-05 Routine placement restore");
    await placement.getByRole("button", { name: "Save placement" }).click();
    await expect(placement).toHaveCount(0);
    await expect(placementStatusRegion).toHaveText("The change was confirmed and the queue was refreshed.");
    await expect(placementStatusRegion).toBeVisible();
    expect(await placementStatusRegion.evaluate(node => (node as HTMLElement & { __u05?: string }).__u05)).toBe("placement-live");
    const placedRestored = await queueOf(reception, today, "MAIN");
    expect(placedRestored.entries.filter(entry => entry.classification === "ROUTINE").map(entry => entry.appointment_id))
      .toEqual([bravoBooked.id, alphaBooked.id]);

    console.log("US5_PHASE stale-placement");
    await reception.getByRole("button", { name: "Manual Routine placement" }).click();
    placement = reception.getByRole("region", { name: "Manual Routine placement" });
    await expect(placement).toBeVisible();
    const foxtrotBooked = await apiBook(owner, foxtrot, today);
    await checkIn(owner, foxtrotBooked, "MAIN");
    await placement.getByRole("button", { name: `Move ${nameOf(alpha)} up` }).click();
    await placement.getByLabel("Reason").fill("Synthetic U-05 stale placement");
    await placement.getByRole("button", { name: "Save placement" }).click();
    await expect(reception.getByText("The queue changed. The current facts were refreshed; review them before trying again.", { exact: true })).toBeVisible();
    const afterStale = await queueOf(reception, today, "MAIN");
    expect(afterStale.entries.filter(entry => entry.classification === "ROUTINE").map(entry => entry.appointment_id))
      .toEqual([bravoBooked.id, alphaBooked.id, foxtrotBooked.id]);

    console.log("US5_PHASE admission-and-visit");
    // Rendered Visit mismatch, verification branch: the first Visit read (the
    // guarded verification) returns another patient's identity, so the receipt
    // is retained for recovery and no handoff is rendered; the exact retry
    // re-verifies without a second admit POST and then hands off.
    let visitReads = 0;
    let admitPosts = 0;
    await reception.route("**/api/queue/admit", async route => {
      if (route.request().method() === "POST") admitPosts += 1;
      await route.continue();
    });
    await reception.route("**/api/visits/*", async route => {
      if (route.request().method() !== "GET") { await route.continue(); return; }
      visitReads += 1;
      if (visitReads > 1) { await route.continue(); return; }
      const response = await route.fetch();
      const payload = await response.json() as Envelope<{ patient_id: string }>;
      payload.data.patient_id = bravo.id;
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(payload) });
    });
    let admission = await openAdmission(reception, nameOf(charlie), "MAIN");
    let admitted = await confirmAdmission(reception, admission);
    await expect(admission.getByRole("button", { name: "Retry the uncertain change" })).toBeVisible();
    await expect(admission.getByText(/The outcome is unknown/)).toBeVisible();
    await expect(reception.getByRole("region", { name: "Admission confirmed" })).toHaveCount(0);
    await expect(reception.getByRole("region", { name: "Unresolved clinic request" })).toBeVisible();
    await admission.getByRole("button", { name: "Retry the uncertain change" }).click();
    await reception.unroute("**/api/visits/*");
    await reception.unroute("**/api/queue/admit");
    expect(admitPosts).toBe(1);
    const receipt = reception.getByRole("region", { name: "Admission confirmed" });
    await expect(receipt).toBeVisible();
    await expect(receipt.getByRole("heading", { name: "Admission confirmed" })).toBeFocused();
    await expect.poll(async () => (await receipt.locator("p").innerText()).trim(), { timeout: 15000 })
      .toMatch(/Visit status/);
    await expect(laneRegion(reception, "MAIN").getByRole("listitem").filter({ hasText: nameOf(charlie) })).toHaveCount(0);
    expect(await cursorOf(reception)).toBe(cursorBefore);
    const urgentDetail = (await request<Appointment>(owner, "/api/appointments/" + urgentAppointment.id)).data;
    expect(urgentDetail.status).toBe("In Examination");
    await request(owner, "/api/visits/" + admitted.visit_id);

    // B-14 issues an approval only with at least one In Examination and room below capacity.
    await setCapacity(owner, today, 2);
    console.log("US5_PHASE doctor-approval-revoke");
    await owner.goto("/reception");
    await expect(owner.getByRole("heading", { name: "Reception queue", exact: true })).toBeVisible();
    let doctor = await openDoctor(owner, nameOf(bravo), "MAIN");
    // R02 lost-response for issue: the server commits, the reply is lost, and the
    // exact original command is retried with the same body, key and marker.
    const issueRequests: { body: string; key: string; marker: string }[] = [];
    const issueBodies: string[] = [];
    await owner.route("**/api/queue/admission-confirmations", async route => {
      if (route.request().method() !== "POST") { await route.continue(); return; }
      const headers = route.request().headers();
      issueRequests.push({ body: route.request().postData() ?? "", key: headers["idempotency-key"] ?? "",
        marker: headers["x-carepulse-expected-session"] ?? "" });
      const response = await route.fetch();
      issueBodies.push(await response.text());
      if (issueRequests.length === 1) await route.fulfill({ status: 502, body: "{}" });
      else await route.fulfill({ response });
    });
    await doctor.getByRole("button", { name: "Issue additional-case approval" }).click();
    await expect(doctor.getByRole("button", { name: "Retry the uncertain change" })).toBeVisible({ timeout: 15000 });
    await doctor.getByRole("button", { name: "Retry the uncertain change" }).click();
    await expect(doctor.getByRole("radio", { name: /Additional-case approval/ })).toHaveCount(1, { timeout: 15000 });
    await owner.unroute("**/api/queue/admission-confirmations");
    expect(issueRequests).toHaveLength(2);
    expect(issueRequests[1]).toEqual(issueRequests[0]);
    expect(issueBodies[1]).toBe(issueBodies[0]);
    const issuedDiscoveryPath = `/api/queue/admission-confirmations/revocable?appointment_id=${bravoBooked.id}&date=${today}&lane=MAIN&limit=10&offset=0`;
    const issuedDiscovery = await request<{ total: number }>(owner, issuedDiscoveryPath);
    expect(issuedDiscovery.data.total).toBe(1);

    // R02 lost-response for revoke, same contract.
    const revokeRequests: { body: string; key: string; marker: string }[] = [];
    const revokeBodies: string[] = [];
    await owner.route(/\/api\/queue\/admission-confirmations\/[0-9a-f-]+\/revoke/, async route => {
      if (route.request().method() !== "POST") { await route.continue(); return; }
      const headers = route.request().headers();
      revokeRequests.push({ body: route.request().postData() ?? "", key: headers["idempotency-key"] ?? "",
        marker: headers["x-carepulse-expected-session"] ?? "" });
      const response = await route.fetch();
      revokeBodies.push(await response.text());
      if (revokeRequests.length === 1) await route.fulfill({ status: 502, body: "{}" });
      else await route.fulfill({ response });
    });
    await doctor.getByRole("radio", { name: /Additional-case approval/ }).first().check();
    await doctor.getByLabel("Revocation reason").fill("Synthetic U-05 unused approval");
    await doctor.getByRole("button", { name: "Revoke selected approval" }).click();
    await expect(doctor.getByRole("button", { name: "Retry the uncertain change" })).toBeVisible({ timeout: 15000 });
    await doctor.getByRole("button", { name: "Retry the uncertain change" }).click();
    await expect(doctor.getByText("No unused approvals were issued by you for this case.", { exact: true })).toBeVisible({ timeout: 15000 });
    await expect(doctor.getByText(/Approval revoked/)).toBeVisible();
    await owner.unroute(/\/api\/queue\/admission-confirmations\/[0-9a-f-]+\/revoke/);
    expect(revokeRequests).toHaveLength(2);
    expect(revokeRequests[1]).toEqual(revokeRequests[0]);
    expect(revokeBodies[1]).toBe(revokeBodies[0]);
    const revokedDiscovery = await request<{ total: number }>(owner, issuedDiscoveryPath);
    expect(revokedDiscovery.data.total).toBe(0);

    await doctor.getByRole("button", { name: "Issue additional-case approval" }).click();
    await expect(doctor.getByRole("radio", { name: /Additional-case approval/ }).first()).toBeVisible();
    await doctor.getByRole("button", { name: "Close" }).click();
    await reception.getByRole("button", { name: "Refresh queues" }).click();

    console.log("US5_PHASE extra-case-admission");
    admission = await openAdmission(reception, nameOf(bravo), "MAIN");
    await expect(admission.getByText("Usable Doctor approval")).toBeVisible();
    // R02 attached recovery: the server commits, the reply is lost as a 502, then the exact
    // original command (same body, idempotency key and session marker) is retried.
    const admitRequests: { body: string; key: string; marker: string }[] = [];
    let committedVisit = "";
    await reception.route("**/api/queue/admit", async route => {
      if (route.request().method() !== "POST") { await route.continue(); return; }
      const headers = route.request().headers();
      admitRequests.push({ body: route.request().postData() ?? "", key: headers["idempotency-key"] ?? "",
        marker: headers["x-carepulse-expected-session"] ?? "" });
      if (admitRequests.length === 1) {
        const response = await route.fetch();
        expect(response.status()).toBe(200);
        committedVisit = ((await response.json()) as Envelope<{ visit_id: string }>).data.visit_id;
        await route.fulfill({ status: 502, body: "{}" });
      } else await route.continue();
    });
    // Rendered Visit mismatch, summary branch: verification passes and the
    // receipt hands off, but the page summary read returns another
    // appointment's identity, so the confirmed receipt renders the
    // unavailable summary instead of a Visit status.
    let summaryReads = 0;
    await reception.route("**/api/visits/*", async route => {
      if (route.request().method() !== "GET") { await route.continue(); return; }
      summaryReads += 1;
      if (summaryReads === 1) { await route.continue(); return; }
      const response = await route.fetch();
      const payload = await response.json() as Envelope<{ appointment_id: string }>;
      payload.data.appointment_id = urgentAppointment.id;
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(payload) });
    });
    await admission.getByRole("button", { name: "Confirm admission" }).click();
    await expect(admission.getByRole("button", { name: "Retry the uncertain change" })).toBeVisible();
    expect(committedVisit).toMatch(/^[0-9a-f-]{36}$/);
    // The previous admission receipt may still be displayed, but it must never
    // show the Visit of an admission whose reply has not been established.
    await expect(receipt).not.toContainText(committedVisit);
    await admission.getByRole("button", { name: "Retry the uncertain change" }).click();
    // Keep the interception until the committed Visit receipt is actually shown.
    await expect(receipt).toContainText(committedVisit);
    await expect(receipt.getByText(
      "The admission is confirmed, but the authorized Visit summary could not be read. Do not admit again.",
      { exact: true })).toBeVisible();
    await expect(receipt).not.toContainText("Visit status");
    await expect(admission).toHaveCount(0);
    await reception.unroute("**/api/visits/*");
    await reception.unroute("**/api/queue/admit");
    expect(admitRequests).toHaveLength(2);
    expect(admitRequests[1]).toEqual(admitRequests[0]);
    await request(owner, "/api/visits/" + committedVisit);
    const admittedDetail = (await request<Appointment>(owner, "/api/appointments/" + bravoBooked.id)).data;
    expect(admittedDetail.status).toBe("In Examination");
    expect((await queueOf(reception, today, "MAIN")).active_in_examination_count).toBe(2);
    await expect(laneRegion(reception, "MAIN").getByRole("listitem").filter({ hasText: nameOf(bravo) })).toHaveCount(0);
    await expect.poll(async () => Number(await cursorOf(reception)))
      .toBeGreaterThan(Number(cursorBefore));

    console.log("US5_PHASE missed-turn");
    // T010: the cue is a current cursor fact, not a late-at-check-in classification.
    // The placed-before admission advanced the cursor past an on-time-checked-in row.
    const mainAfterCursor = await queueOf(owner, today, "MAIN");
    const cursorAfterAdmission = Number(mainAfterCursor.routine_cursor);
    const passedRoutine = mainAfterCursor.entries.find(entry =>
      entry.classification === "ROUTINE" && entry.booking_number <= cursorAfterAdmission);
    const aheadRoutine = mainAfterCursor.entries.find(entry =>
      entry.classification === "ROUTINE" && entry.booking_number > cursorAfterAdmission);
    expect(passedRoutine, "no Waiting Routine row behind the advanced cursor").toBeTruthy();
    expect(aheadRoutine, "no Waiting Routine control row ahead of the cursor").toBeTruthy();
    const passedRow = laneRegion(reception, "MAIN").getByRole("listitem").filter({ hasText: passedRoutine!.patient_name });
    const passedBadge = passedRow.getByText("Missed turn", { exact: true });
    await expect(passedBadge).toBeVisible();
    await expect(passedBadge).toHaveAttribute("title", /not a record of a late check-in/);
    const aheadRow = laneRegion(reception, "MAIN").getByRole("listitem").filter({ hasText: aheadRoutine!.patient_name });
    await expect(aheadRow.getByText("Missed turn", { exact: true })).toHaveCount(0);
    const urgentWaiting = mainAfterCursor.entries.find(entry => entry.classification === "URGENT");
    if (urgentWaiting) {
      await expect(laneRegion(reception, "MAIN").getByRole("listitem")
        .filter({ hasText: urgentWaiting.patient_name }).getByText("Missed turn", { exact: true })).toHaveCount(0);
    }
    await expect(laneRegion(reception, "EMERGENCY").getByText("Missed turn", { exact: true })).toHaveCount(0);
    // The row stays Waiting: the current cue must not rewrite the Appointment state.
    const passedDetail = (await request<Appointment>(owner, "/api/appointments/" + passedRoutine!.appointment_id)).data;
    expect(passedDetail.status).toBe("Waiting");
    await reception.getByRole("button", { name: "العربية", exact: true }).click();
    await expect(reception.locator("html")).toHaveAttribute("lang", "ar");
    const passedRowAr = laneRegion(reception, "MAIN", "ar").getByRole("listitem").filter({ hasText: passedRoutine!.patient_name });
    await expect(passedRowAr.getByText("فات الدور", { exact: true })).toBeVisible();
    await reception.getByRole("button", { name: "English", exact: true }).click();
    await expect(reception.locator("html")).toHaveAttribute("lang", "en");

    console.log("US5_PHASE doctor-targeting");
    // T011: identical patient names in both lanes must still produce distinct,
    // lane-qualified accessible names and act on the exact selected row. The
    // allocator makes a real same-number pair impossible (booking numbers are
    // unique per organization and date across lanes), so the real numbers must
    // differ; a bounded synthetic projection below exercises the literal
    // same-name/same-number rendering as defense in depth.
    const collisionName = ["Synthetic", "US5", "Same Name"];
    const collisionMainPatient = (await request<Patient>(owner, "/api/patients", "POST", {
      name_parts: collisionName, phone_raw: "01012345671", date_of_birth: "1990-01-01" }, 201)).data;
    const collisionEmergencyPatient = (await request<Patient>(owner, "/api/patients", "POST", {
      name_parts: collisionName, phone_raw: "01012345672", date_of_birth: "1990-01-01" }, 201)).data;
    // Urgent keeps the Routine count of the later placement assertions unchanged.
    const collisionMainBooked = await urgent(reception, collisionMainPatient);
    const collisionEmergencyBooked = await emergency(owner, collisionEmergencyPatient);
    const collisionMainEntry = (await queueOf(owner, today, "MAIN")).entries
      .find(entry => entry.appointment_id === collisionMainBooked.id)!;
    const collisionEmergencyEntry = (await queueOf(owner, today, "EMERGENCY")).entries
      .find(entry => entry.appointment_id === collisionEmergencyBooked.id)!;
    expect(collisionMainEntry.booking_number).toBe(collisionMainBooked.number);
    expect(collisionEmergencyEntry.booking_number).toBe(collisionEmergencyBooked.number);
    expect(collisionMainEntry.booking_number).not.toBe(collisionEmergencyEntry.booking_number);
    await owner.goto("/reception");
    await expect(owner.getByRole("heading", { name: "Reception queue", exact: true })).toBeVisible();
    const collisionText = collisionName.join(" ");
    const collisionCopy = {
      en: { dir: "ltr", panel: "Doctor queue controls", close: "Close", refresh: "Refresh queues",
        lane: { MAIN: "MAIN lane", EMERGENCY: "Emergency lane" },
        doctor: (lane: string, number: number) =>
          `Doctor controls for ${collisionText} in ${lane}, booking #${number}`,
        admit: (lane: string, number: number) =>
          `Admit ${collisionText} in ${lane}, booking #${number}`,
        booking: (number: number) => `Booking # ${number}` },
      ar: { dir: "rtl", panel: "تحكم الطبيب في الطابور", close: "إغلاق", refresh: "تحديث الطوابير",
        lane: { MAIN: "المسار الرئيسي", EMERGENCY: "مسار الطوارئ" },
        doctor: (lane: string, number: number) =>
          `تحكم الطبيب في الحالة لـ ${collisionText} في ${lane}، رقم الحجز ${number}`,
        admit: (lane: string, number: number) =>
          `قبول ${collisionText} في ${lane}، رقم الحجز ${number}`,
        booking: (number: number) => `رقم الحجز ${number}` },
    } as const;
    type CollisionLocale = keyof typeof collisionCopy;
    const assertCollisionNames = async (locale: CollisionLocale, mainNumber: number, emergencyNumber: number) => {
      const copy = collisionCopy[locale];
      await expect(owner.locator("html")).toHaveAttribute("lang", locale);
      await expect(owner.locator("html")).toHaveAttribute("dir", copy.dir);
      const names: Record<"MAIN" | "EMERGENCY", { doctor: string; admit: string }> = {
        MAIN: { doctor: "", admit: "" }, EMERGENCY: { doctor: "", admit: "" } };
      for (const [lane, number] of [["MAIN", mainNumber], ["EMERGENCY", emergencyNumber]] as const) {
        const row = laneRegion(owner, lane, locale).getByRole("listitem").filter({ hasText: collisionText });
        await expect(row).toHaveCount(1);
        await expect(row).toContainText(collisionText);
        await expect(row).toContainText(copy.booking(number));
        names[lane] = { doctor: copy.doctor(copy.lane[lane], number),
          admit: copy.admit(copy.lane[lane], number) };
        const doctorControl = row.getByRole("button", { name: names[lane].doctor, exact: true });
        const admitControl = row.getByRole("button", { name: names[lane].admit, exact: true });
        await expect(doctorControl).toHaveCount(1);
        await expect(admitControl).toHaveCount(1);
        expect(await doctorControl.getAttribute("aria-label")).toBe(names[lane].doctor);
        expect(await admitControl.getAttribute("aria-label")).toBe(names[lane].admit);
      }
      expect(names.MAIN.doctor).not.toBe(names.EMERGENCY.doctor);
      expect(names.MAIN.admit).not.toBe(names.EMERGENCY.admit);
      return names;
    };
    const discoveryUrls: string[] = [];
    const keyboardCollision = async (locale: CollisionLocale, mainNumber: number, emergencyNumber: number) => {
      const copy = collisionCopy[locale];
      for (const [lane, number, appointmentId] of [
        ["MAIN", mainNumber, collisionMainBooked.id],
        ["EMERGENCY", emergencyNumber, collisionEmergencyBooked.id]] as const) {
        const control = laneRegion(owner, lane, locale)
          .getByRole("button", { name: copy.doctor(copy.lane[lane], number), exact: true });
        discoveryUrls.length = 0;
        await control.focus();
        await expect(control).toBeFocused();
        await owner.keyboard.press("Enter");
        const panel = owner.getByRole("region", { name: copy.panel, exact: true });
        await expect(panel).toBeVisible();
        await expect(panel.getByRole("heading", { name: copy.panel, exact: true })).toBeFocused();
        await expect.poll(() => discoveryUrls.length).toBeGreaterThan(0);
        const discovery = new URL(discoveryUrls[discoveryUrls.length - 1]);
        expect(discovery.searchParams.get("appointment_id")).toBe(appointmentId);
        expect(discovery.searchParams.get("lane")).toBe(lane);
        await panel.getByRole("button", { name: copy.close, exact: true }).focus();
        await owner.keyboard.press("Enter");
        await expect(panel).toHaveCount(0);
        await expect(control).toBeFocused();
      }
    };
    await owner.route("**/api/queue/admission-confirmations/revocable?*", route => {
      discoveryUrls.push(route.request().url());
      return route.continue();
    });
    try {
      await assertCollisionNames("en", collisionMainEntry.booking_number, collisionEmergencyEntry.booking_number);
      await keyboardCollision("en", collisionMainEntry.booking_number, collisionEmergencyEntry.booking_number);
      await owner.getByRole("button", { name: "العربية", exact: true }).click();
      await assertCollisionNames("ar", collisionMainEntry.booking_number, collisionEmergencyEntry.booking_number);
      await keyboardCollision("ar", collisionMainEntry.booking_number, collisionEmergencyEntry.booking_number);
      await owner.getByRole("button", { name: "English", exact: true }).click();
      await expect(owner.locator("html")).toHaveAttribute("lang", "en");
      await expect(owner.locator("html")).toHaveAttribute("dir", "ltr");
      // Synthetic projection only, not server state: rewrite the Emergency
      // entry's rendered booking_number to the MAIN value in the real fetched
      // response, so both lanes render the same name and number and differ
      // only by lane. The allocator makes this state impossible server-side.
      await owner.route("**/api/queue?*", async route => {
        if (new URL(route.request().url()).searchParams.get("lane") !== "EMERGENCY") {
          await route.continue();
          return;
        }
        const response = await route.fetch();
        const payload = await response.json() as Envelope<Queue>;
        const projected = payload.data.entries
          .find(entry => entry.appointment_id === collisionEmergencyBooked.id);
        if (projected) projected.booking_number = collisionMainEntry.booking_number;
        await route.fulfill({ status: response.status(), contentType: "application/json",
          body: JSON.stringify(payload) });
      });
      try {
        await owner.getByRole("button", { name: collisionCopy.en.refresh, exact: true }).click();
        const syntheticEn = await assertCollisionNames("en",
          collisionMainEntry.booking_number, collisionMainEntry.booking_number);
        expect(syntheticEn.MAIN.doctor.replace("MAIN lane", "Emergency lane"))
          .toBe(syntheticEn.EMERGENCY.doctor);
        expect(syntheticEn.MAIN.admit.replace("MAIN lane", "Emergency lane"))
          .toBe(syntheticEn.EMERGENCY.admit);
        await keyboardCollision("en", collisionMainEntry.booking_number, collisionMainEntry.booking_number);
        await owner.getByRole("button", { name: "العربية", exact: true }).click();
        const syntheticAr = await assertCollisionNames("ar",
          collisionMainEntry.booking_number, collisionMainEntry.booking_number);
        expect(syntheticAr.MAIN.doctor.replace("المسار الرئيسي", "مسار الطوارئ"))
          .toBe(syntheticAr.EMERGENCY.doctor);
        expect(syntheticAr.MAIN.admit.replace("المسار الرئيسي", "مسار الطوارئ"))
          .toBe(syntheticAr.EMERGENCY.admit);
        await keyboardCollision("ar", collisionMainEntry.booking_number, collisionMainEntry.booking_number);
        await owner.getByRole("button", { name: "English", exact: true }).click();
        await expect(owner.locator("html")).toHaveAttribute("lang", "en");
        await expect(owner.locator("html")).toHaveAttribute("dir", "ltr");
      } finally {
        await owner.unroute("**/api/queue?*");
      }
      await owner.getByRole("button", { name: collisionCopy.en.refresh, exact: true }).click();
      await assertCollisionNames("en", collisionMainEntry.booking_number, collisionEmergencyEntry.booking_number);
    } finally {
      await owner.unroute("**/api/queue/admission-confirmations/revocable?*");
    }

    console.log("US5_PHASE pause-resume");
    // Hold the genuine Refresh responses: no queue control may act on a loading snapshot.
    let releaseRefresh!: () => void;
    const refreshGate = new Promise<void>(resolve => { releaseRefresh = resolve; });
    let heldRequests = 0;
    await owner.route(/\/api\/queue\?/, async route => {
      if (heldRequests < 2) { heldRequests += 1; await refreshGate; }
      await route.continue();
    });
    await owner.getByRole("button", { name: "Refresh queues" }).click();
    await expect.poll(() => heldRequests).toBe(2);
    await expect(owner.getByRole("button", { name: "Queue controls" })).toBeDisabled();
    releaseRefresh();
    await expect(owner.getByRole("button", { name: "Queue controls" })).toBeEnabled();
    await owner.unroute(/\/api\/queue\?/);

    const controlOf = async () => {
      const lane = await queueOf(owner, today, "MAIN");
      return { paused: lane.paused, revision: lane.control_revision };
    };
    await owner.getByRole("button", { name: "Queue controls" }).click();
    doctor = owner.getByRole("region", { name: "Doctor queue controls" });
    await expect(doctor).toBeVisible();
    const shownRevision = async () => Number((await doctor.locator("dt", { hasText: "Doctor control revision" })
      .locator("xpath=following-sibling::dd").first().innerText()).trim());
    expect((await controlOf()).revision).toBe(await shownRevision());

    // Committed initial Pause reply loss: the server commits, the reply is
    // lost as a 502, and the exact original command (body, key, marker) is
    // replayed for one durable effect. Distinct from the verified-receipt
    // recovery below, where no repeat POST may occur.
    const beforePauseLoss = await controlOf();
    // U-05: success live region stays mounted before command execution; same node announces.
    const pauseLiveRegion = doctor.locator("p[role='status'][tabindex='-1']");
    await expect(pauseLiveRegion).toHaveCount(1);
    await pauseLiveRegion.evaluate(node => { (node as HTMLElement & { __u05?: string }).__u05 = "pause-live"; });
    const pauseLossRequests: { body: string; key: string; marker: string }[] = [];
    const pauseLossBodies: string[] = [];
    await owner.route("**/api/queue/pause", async route => {
      if (route.request().method() !== "POST") { await route.continue(); return; }
      const headers = route.request().headers();
      pauseLossRequests.push({ body: route.request().postData() ?? "",
        key: headers["idempotency-key"] ?? "", marker: headers["x-carepulse-expected-session"] ?? "" });
      const response = await route.fetch();
      pauseLossBodies.push(await response.text());
      if (pauseLossRequests.length === 1) await route.fulfill({ status: 502, body: "{}" });
      else await route.fulfill({ response });
    });
    await doctor.getByRole("button", { name: "Pause admission" }).focus();
    await owner.keyboard.press("Enter");
    await expect(doctor.getByRole("button", { name: "Retry the uncertain change" })).toBeVisible();
    const committedPause = await controlOf();
    expect(committedPause).toEqual({ paused: true, revision: beforePauseLoss.revision + 1 });
    // Unknown outcome: the command displaced focus to body, and the first
    // Tab must still land on Retry.
    await expect.poll(() => owner.evaluate(() => document.activeElement === document.body)).toBe(true);
    await owner.keyboard.press("Tab");
    await expect(doctor.getByRole("button", { name: "Retry the uncertain change" })).toBeFocused();
    await owner.keyboard.press("Enter");
    await expect(doctor.getByRole("button", { name: "Resume admission" })).toBeVisible();
    // Successful retry: the committed-result message is the panel's last
    // tabbable element here (no entry, so no revoke section follows it),
    // so focus returns to the panel heading and the next Tab reaches
    // Close inside the panel; the result stays in its live region.
    const committedStatus = doctor.locator("p[role='status']", { hasText: "Requested change committed" });
    await expect(committedStatus).toBeVisible();
    // Same mounted live-region node announced the committed success (U-05).
    expect(await pauseLiveRegion.evaluate(node => (node as HTMLElement & { __u05?: string }).__u05)).toBe("pause-live");
    await expect(doctor.locator("#doctor-controls-title")).toBeFocused();
    await owner.keyboard.press("Tab");
    await expect(doctor.getByRole("button", { name: "Close", exact: true })).toBeFocused();
    await owner.unroute("**/api/queue/pause");
    expect(pauseLossRequests).toHaveLength(2);
    expect(pauseLossRequests[1]).toEqual(pauseLossRequests[0]);
    expect(pauseLossBodies[1]).toBe(pauseLossBodies[0]);
    await expect(doctor.getByText(/Requested change committed: Paused/)).toBeVisible();
    await expect(doctor.getByText(/Current state after a newer authorized change/)).toHaveCount(0);
    const pausedState = await controlOf();
    expect(pausedState.revision).toBe(beforePauseLoss.revision + 1);
    expect(pausedState.paused).toBe(true);
    expect(pausedState.revision).toBe(await shownRevision());
    await reception.getByRole("button", { name: "Refresh queues" }).click();
    await expect(reception.getByText(/Admission is paused by the Doctor/)).toBeVisible();
    await expect(laneRegion(reception, "MAIN").getByRole("button", { name: "Admit" }).first()).toBeDisabled();

    // Stale Doctor Pause: an intervening authorized change makes the open
    // panel stale; submitting it must publish the localized conflict alert
    // (the S1 native witness) and refresh to the current facts.
    const staleBase = await controlOf();
    await request(owner, "/api/queue/pause", "POST", {
      paused: false, expected_control_revision: staleBase.revision });
    await doctor.getByRole("button", { name: "Resume admission" }).focus();
    await owner.keyboard.press("Enter");
    await expect(owner.getByRole("alert").filter({
      hasText: "The queue changed. The current facts were refreshed; review them before trying again.",
    })).toBeVisible();
    await expect(doctor.getByRole("button", { name: "Pause admission" })).toBeVisible();
    // Conflict: once the refreshed controls are ready, focus returns to the
    // panel title and the next Tab reaches Close.
    await expect(doctor.locator("#doctor-controls-title")).toBeFocused();
    await owner.keyboard.press("Tab");
    await expect(doctor.getByRole("button", { name: "Close", exact: true })).toBeFocused();
    const resumedState = await controlOf();
    expect(resumedState.paused).toBe(false);
    expect(resumedState.revision).toBe(await shownRevision());
    await reception.getByRole("button", { name: "Refresh queues" }).click();
    await expect(laneRegion(reception, "MAIN").getByRole("button", { name: "Admit" }).first()).toBeEnabled();

    // R02: a validated Pause receipt, a held verification that fails, then a real
    // intervening authorized Resume. Recovery must reconcile both facts and must
    // not repeat the original POST.
    let holdVerifies = true;
    let heldVerifies = 0;
    let releaseVerify!: () => void;
    const verifyGate = new Promise<void>(resolve => { releaseVerify = resolve; });
    let pausePosts = 0;
    await owner.route(/\/api\/queue\?/, async route => {
      if (holdVerifies) { heldVerifies += 1; await verifyGate; await route.fulfill({ status: 503, body: "{}" }); return; }
      await route.continue();
    });
    await owner.route("**/api/queue/pause", async route => {
      if (route.request().method() === "POST") pausePosts += 1;
      await route.continue();
    });
    await doctor.getByRole("button", { name: "Pause admission" }).click();
    await expect.poll(() => heldVerifies).toBe(2);
    // Only the panel's original Pause has been posted so far.
    expect(pausePosts).toBe(1);
    holdVerifies = false;
    const heldControl = await controlOf();
    expect(heldControl.paused).toBe(true);
    await request(owner, "/api/queue/pause", "POST", {
      paused: false, expected_control_revision: heldControl.revision });
    const postsAfterIntervening = pausePosts;
    releaseVerify();
    await expect(doctor.getByRole("button", { name: "Retry the uncertain change" })).toBeVisible();
    await doctor.getByRole("button", { name: "Retry the uncertain change" }).click();
    await expect(doctor.getByText(/Requested change committed/)).toBeVisible();
    await expect(doctor.getByText(/Current state after a newer authorized change/)).toBeVisible();
    // Same live region node, repeated success announcement (U-05).
    expect(await pauseLiveRegion.evaluate(node => (node as HTMLElement & { __u05?: string }).__u05)).toBe("pause-live");
    // The receipt-driven retry added no POST of its own.
    expect(pausePosts).toBe(postsAfterIntervening);
    await owner.unroute(/\/api\/queue\?/);
    await owner.unroute("**/api/queue/pause");
    await expect.poll(async () => (await controlOf()).paused).toBe(false);

    // Async completion must not steal focus: hold the retry replay, move
    // focus to the page heading while it is in flight (panel controls are
    // disabled while recovery is locked, so Close cannot take focus),
    // then let focus fall back to body. Restoration for that command is
    // cancelled permanently: the committed result renders without focus
    // being pulled to the panel heading.
    const noStealRetry = async (panel: typeof doctor, pauseName: string, resumeName: string,
      retryName: string, committedText: string) => {
      const status = panel.locator("p[role='status']", { hasText: committedText });
      const before = await controlOf();
      expect(before.paused).toBe(false);
      let posts = 0;
      let heldRetry = 0;
      let releaseRetry!: () => void;
      const retryGate = new Promise<void>(resolve => { releaseRetry = resolve; });
      await owner.route("**/api/queue/pause", async route => {
        if (route.request().method() !== "POST") { await route.continue(); return; }
        posts += 1;
        if (posts === 1) { await route.fulfill({ status: 502, body: "{}" }); return; }
        heldRetry += 1;
        await retryGate;
        await route.continue();
      });
      try {
        await panel.getByRole("button", { name: pauseName, exact: true }).focus();
        await owner.keyboard.press("Enter");
        await expect(panel.getByRole("button", { name: retryName, exact: true })).toBeVisible();
        // Unknown outcome: first Tab still lands on Retry (preserved witness).
        await expect.poll(() => owner.evaluate(() => document.activeElement === document.body)).toBe(true);
        await owner.keyboard.press("Tab");
        await expect(panel.getByRole("button", { name: retryName, exact: true })).toBeFocused();
        await owner.keyboard.press("Enter");
        await expect.poll(() => heldRetry).toBe(1);
        // Prove the retry is genuinely held in the UI, not just at the route:
        // command button locked, no new committed status rendered yet.
        await expect(panel.getByRole("button", { name: pauseName, exact: true })).toBeDisabled();
        await expect(status).toHaveCount(0);
        // User deliberately moves focus away while held, then lets it fall to body.
        await owner.locator("h1").focus();
        await expect(owner.locator("h1")).toBeFocused();
        await owner.evaluate(() => (document.activeElement as HTMLElement).blur());
        await expect.poll(() => owner.evaluate(() => document.activeElement === document.body)).toBe(true);
        expect(heldRetry).toBe(1);
        // Start observing focus BEFORE releasing the retry. Any focusin during
        // completion is recorded, classified for the Doctor heading/result.
        await owner.evaluate((text: string) => {
          const host = window as FocusProbeWindow;
          if (host.__doctorFocusProbe) throw new Error("Doctor focus probe already installed");
          const events: string[] = [];
          const record = (event: FocusEvent) => {
            const target = event.target;
            if (!(target instanceof HTMLElement)) { events.push("non-element"); return; }
            if (target.id === "doctor-controls-title") events.push("doctor-heading");
            else if (target.matches("p[role='status'][tabindex='-1']") &&
              target.closest("section[aria-labelledby='doctor-controls-title']") &&
              target.textContent?.includes(text)) events.push("doctor-result");
            else events.push(`${target.tagName.toLowerCase()}#${target.id || "(no-id)"}`);
          };
          document.addEventListener("focusin", record, true);
          host.__doctorFocusProbe = { events, stop: () => {
            document.removeEventListener("focusin", record, true);
            delete host.__doctorFocusProbe;
            return [...events];
          } };
        }, committedText);
        try {
          releaseRetry();
          // New committed status, anchored to the exact new control revision.
          await expect(status).toHaveCount(1);
          await expect(status).toContainText(
            new RegExp(`(?:^|\\D)${before.revision + 1}(?:\\D|$)`));
          await expect(panel.getByRole("button", { name: retryName, exact: true })).toHaveCount(0);
          // Refreshed panel: Resume enabled proves stale cleared, busy false,
          // recovery unlocked -- the state in which the focus effect can run.
          await expect(panel.getByRole("button", { name: resumeName, exact: true })).toBeEnabled();
          await settleFrames(owner);
          const focusEvents = await owner.evaluate(() =>
            (window as FocusProbeWindow).__doctorFocusProbe?.stop() ?? ["probe-missing"]);
          // Focus never moved during completion -- not to the Doctor heading,
          // not to the result, not anywhere -- and still rests on body.
          expect(focusEvents).toEqual([]);
          await expect.poll(() => owner.evaluate(() => document.activeElement === document.body)).toBe(true);
          await expect(panel.locator("#doctor-controls-title")).not.toBeFocused();
        } finally {
          await owner.evaluate(() =>
            (window as FocusProbeWindow).__doctorFocusProbe?.stop()).catch(() => undefined);
        }
      } finally {
        releaseRetry();
        await owner.unroute("**/api/queue/pause");
      }
      const committed = await controlOf();
      expect(committed).toEqual({ paused: true, revision: before.revision + 1 });
      await request(owner, "/api/queue/pause", "POST", {
        paused: false, expected_control_revision: committed.revision });
      await expect.poll(async () => (await controlOf()).paused).toBe(false);
    };
    await noStealRetry(doctor, "Pause admission", "Resume admission",
      "Retry the uncertain change", "Requested change committed");
    // The API restore left the open panel stale; reopen it for the AR pass.
    await doctor.getByRole("button", { name: "Close", exact: true }).click();
    await owner.getByRole("button", { name: "Queue controls" }).click();
    doctor = owner.getByRole("region", { name: "Doctor queue controls" });
    await expect(doctor).toBeVisible();

    // AR keyboard focus restoration for the same two Owner Pause outcomes:
    // conflict returns focus to the panel title (next Tab: Close), the
    // unknown outcome keeps the first-Tab path to Retry, and a successful
    // retry returns focus to the panel title (next Tab: Close) because the
    // committed result is the last tabbable element in this panel.
    await owner.getByRole("button", { name: "العربية", exact: true }).click();
    await expect(owner.locator("html")).toHaveAttribute("lang", "ar");
    const doctorAr = owner.getByRole("region", { name: "تحكم الطبيب في الطابور", exact: true });
    await expect(doctorAr).toBeVisible();
    const arConflictBase = await controlOf();
    await request(owner, "/api/queue/pause", "POST", {
      paused: true, expected_control_revision: arConflictBase.revision });
    await doctorAr.getByRole("button", { name: "إيقاف القبول", exact: true }).focus();
    await owner.keyboard.press("Enter");
    await expect(owner.getByRole("alert").filter({
      hasText: "تغيّر الطابور. تم تحديث الحالة الحالية؛ راجعها قبل إعادة المحاولة.",
    })).toBeVisible();
    await expect(doctorAr.getByRole("button", { name: "استئناف القبول", exact: true })).toBeVisible();
    await expect(doctorAr.locator("#doctor-controls-title")).toBeFocused();
    await owner.keyboard.press("Tab");
    await expect(doctorAr.getByRole("button", { name: "إغلاق", exact: true })).toBeFocused();
    let arLossArmed = true;
    await owner.route("**/api/queue/pause", async route => {
      if (arLossArmed && route.request().method() === "POST") {
        arLossArmed = false;
        await route.fulfill({ status: 502, body: "{}" });
        return;
      }
      await route.continue();
    });
    await doctorAr.getByRole("button", { name: "استئناف القبول", exact: true }).focus();
    await owner.keyboard.press("Enter");
    await expect(doctorAr.getByRole("button",
      { name: "أعد محاولة التغيير غير المؤكد", exact: true })).toBeVisible();
    await expect.poll(() => owner.evaluate(() => document.activeElement === document.body)).toBe(true);
    await owner.keyboard.press("Tab");
    await expect(doctorAr.getByRole("button",
      { name: "أعد محاولة التغيير غير المؤكد", exact: true })).toBeFocused();
    await owner.keyboard.press("Enter");
    const committedStatusAr = doctorAr.locator("p[role='status']",
      { hasText: "تم تنفيذ التغيير المطلوب" });
    await expect(committedStatusAr).toBeVisible();
    await expect(doctorAr.locator("#doctor-controls-title")).toBeFocused();
    await owner.keyboard.press("Tab");
    await expect(doctorAr.getByRole("button", { name: "إغلاق", exact: true })).toBeFocused();
    await owner.unroute("**/api/queue/pause");
    await expect.poll(async () => (await controlOf()).paused).toBe(false);
    await noStealRetry(doctorAr, "إيقاف القبول", "استئناف القبول",
      "أعد محاولة التغيير غير المؤكد", "تم تنفيذ التغيير المطلوب");
    await doctorAr.getByRole("button", { name: "إغلاق", exact: true }).click();
    await owner.getByRole("button", { name: "English", exact: true }).click();
    await expect(owner.locator("html")).toHaveAttribute("lang", "en");

    console.log("US5_PHASE placement-after-admission");
    await reception.getByRole("button", { name: "Manual Routine placement" }).click();
    placement = reception.getByRole("region", { name: "Manual Routine placement" });
    await expect(placement).toBeVisible();
    // The admitted Routine case leaves a rank gap; the snapshot must still validate.
    await expect(placement.getByRole("listitem")).toHaveCount(2);
    await placement.getByRole("button", { name: `Move ${nameOf(foxtrot)} up` }).click();
    await placement.getByLabel("Reason").fill("Synthetic U-05 placement after admission");
    await placement.getByRole("button", { name: "Save placement" }).click();
    await expect(placement).toHaveCount(0);
    await expect(placementStatusRegion).toHaveText("The change was confirmed and the queue was refreshed.");
    await expect(placementStatusRegion).toBeVisible();
    expect(await placementStatusRegion.evaluate(node => (node as HTMLElement & { __u05?: string }).__u05)).toBe("placement-live");
    const afterAdmittedPlacement = await queueOf(reception, today, "MAIN");
    expect(afterAdmittedPlacement.entries.filter(entry => entry.classification === "ROUTINE")
      .map(entry => entry.appointment_id)).toEqual([foxtrotBooked.id, alphaBooked.id]);

    console.log("US5_PHASE detached-recovery");
    // A legitimate same-layout history entry, then Back while the request is unresolved.
    await reception.getByRole("link", { name: "Patients", exact: true }).click();
    await expect(reception).toHaveURL(/\/patients$/);
    await reception.getByRole("link", { name: "Reception", exact: true }).click();
    await expect(reception.getByRole("heading", { name: "Reception queue", exact: true })).toBeVisible();
    const detachedRequests: { body: string; key: string; marker: string }[] = [];
    await reception.route("**/api/queue/placement", async route => {
      if (route.request().method() !== "POST") { await route.continue(); return; }
      const headers = route.request().headers();
      detachedRequests.push({ body: route.request().postData() ?? "", key: headers["idempotency-key"] ?? "",
        marker: headers["x-carepulse-expected-session"] ?? "" });
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      await route.fulfill({ status: 502, body: "{}" });
    });
    await reception.getByRole("button", { name: "Manual Routine placement" }).click();
    placement = reception.getByRole("region", { name: "Manual Routine placement" });
    await expect(placement).toBeVisible();
    await placement.getByRole("button", { name: `Move ${nameOf(alpha)} up` }).click();
    await placement.getByLabel("Reason").fill("Synthetic U-05 detached placement");
    const detachedBeforeSave = markerState();
    await placement.getByRole("button", { name: "Save placement" }).click();
    await expect(placement.getByRole("button", { name: "Retry the uncertain change" })).toBeVisible();
    // The committed-but-unseen placement adds exactly one idempotency receipt
    // (effects[4]) and one sensitive-audit row (effects[5]); every other
    // durable effect count is unchanged.
    const detachedAfterCommit = markerState();
    expect(detachedAfterCommit.effects).toEqual(detachedBeforeSave.effects
      .map((count: number, index: number) => index === 4 || index === 5 ? count + 1 : count));
    await reception.goBack();
    await expect(reception).toHaveURL(/\/patients$/);
    await expect(reception.getByRole("heading", { name: "Unresolved clinic request" })).toBeVisible();
    // R02: owned exits stay blocked while the original request is unresolved.
    const recoveryRegion = reception.getByRole("region", { name: "Unresolved clinic request" });
    await reception.getByRole("link", { name: "Reception", exact: true }).click();
    await expect(reception).toHaveURL(/\/patients$/);
    await expect(recoveryRegion).toBeFocused();
    await reception.getByRole("link", { name: "CarePulse", exact: true }).click();
    await expect(reception).toHaveURL(/\/patients$/);
    await reception.goForward();
    await expect(reception).toHaveURL(/\/reception$/);
    await expect(recoveryRegion).toBeVisible();
    await reception.unroute("**/api/queue/placement");
    await reception.getByRole("button", { name: "Check original request" }).click();
    await expect(reception.getByRole("button", { name: "Review complete — continue" })).toBeVisible();
    await reception.getByRole("button", { name: "Review complete — continue" }).click();
    await expect(reception.getByRole("heading", { name: "Unresolved clinic request" })).toHaveCount(0);
    // Recovery reconciles through authorized reads and adds no durable effect:
    // the counts are identical to the post-commit snapshot, so the single
    // placement POST above produced exactly one receipt and one audit row.
    expect(markerState().effects).toEqual(detachedAfterCommit.effects);
    expect(detachedRequests).toHaveLength(1);
    expect(typeof detachedRequests[0].key === "string" && detachedRequests[0].key.length > 0,
      "detached request key captured").toBe(true);
    expect(typeof detachedRequests[0].marker === "string" && detachedRequests[0].marker.length > 0,
      "detached request marker captured").toBe(true);
    const detachedRoutine = (await queueOf(owner, today, "MAIN")).entries
      .filter(entry => entry.classification === "ROUTINE");
    expect(detachedRoutine.slice(0, 2).map(entry => entry.appointment_id)).toEqual([alphaBooked.id, foxtrotBooked.id]);
    const detachedRanks = detachedRoutine.map(entry => entry.routine_rank);
    expect(new Set(detachedRanks).size).toBe(detachedRanks.length);

    console.log("US5_PHASE exit-inventory");
    // Every exit class is exercised while one real Placement is held on its
    // committed response, so the same guarded context must survive each attempt.
    await expect(reception.getByRole("heading", { name: "Reception queue", exact: true })).toBeVisible();
    // Detached recovery remounted the page; mark its persistent announcement for the held placement.
    await expect(placementStatusRegion).toHaveCount(1);
    await placementStatusRegion.evaluate(node => { (node as HTMLElement & { __u05?: string }).__u05 = "placement-live"; });
    const routineBeforeExit = (await queueOf(owner, today, "MAIN")).entries
      .filter(entry => entry.classification === "ROUTINE");
    expect(routineBeforeExit.length).toBeGreaterThanOrEqual(2);
    await reception.getByRole("button", { name: "Manual Routine placement" }).click();
    placement = reception.getByRole("region", { name: "Manual Routine placement" });
    await expect(placement).toBeVisible();
    await expect(reception.getByRole("button", { name: "Refresh queues" })).toBeEnabled();
    await expect(laneRegion(reception, "MAIN").getByRole("button", { name: /^Admit / }).first()).toBeEnabled();
    await placement.getByRole("button", { name: `Move ${routineBeforeExit[1].patient_name} up` }).click();
    await placement.getByLabel("Reason").fill("Synthetic U-05 exit inventory");
    const releasePlacement = await heldPost(reception, "**/api/queue/placement");
    await placement.getByRole("button", { name: "Save placement" }).click();
    await expect(recoveryRegion).toBeVisible();
    await expect(reception.getByLabel("Service date")).toBeDisabled();
    await expect(reception.getByRole("button", { name: "Refresh queues" })).toBeDisabled();
    await expect(laneRegion(reception, "MAIN").getByRole("button", { name: "Manual Routine placement" })).toBeDisabled();
    await expect(laneRegion(reception, "MAIN").getByRole("button", { name: /^Admit / }).first()).toBeDisabled();
    await expect(placement.getByRole("button", { name: "Close", exact: true })).toBeDisabled();
    await expect(placement.getByRole("button", { name: `Move ${routineBeforeExit[1].patient_name} down` })).toBeDisabled();
    await expect(placement.getByRole("button", { name: `Move ${routineBeforeExit[0].patient_name} up` })).toBeDisabled();
    await expect(placement.getByLabel("Reason")).toBeDisabled();
    await expect(placement.getByRole("button", { name: "Saving…", exact: true })).toBeDisabled();
    // Locale switch is a router.refresh exit: defer it rather than replace the pending context.
    await reception.getByRole("button", { name: "العربية", exact: true }).click();
    await expect(reception.locator("html")).toHaveAttribute("lang", "en");
    await expect(reception.locator(".locale-switcher")).toHaveAttribute("aria-busy", "false");
    expect((await reception.evaluate(() => document.cookie)).includes("NEXT_LOCALE=ar"),
      "deferred locale response does not switch the locale").toBe(false);
    await expect(recoveryRegion).toBeFocused();
    // Programmatic activation of an owned shell link is the same exit as a pointer.
    await reception.getByRole("link", { name: "Patients", exact: true }).evaluate(link => (link as HTMLElement).click());
    await expect(reception).toHaveURL(/\/reception$/);
    await expect(recoveryRegion).toBeFocused();
    releasePlacement();
    await expect(placement).toHaveCount(0);
    await expect(placementStatusRegion).toHaveText("The change was confirmed and the queue was refreshed.");
    await expect(placementStatusRegion).toBeVisible();
    expect(await placementStatusRegion.evaluate(node => (node as HTMLElement & { __u05?: string }).__u05)).toBe("placement-live");
    await reception.unroute("**/api/queue/placement");
    const routineAfterExit = (await queueOf(owner, today, "MAIN")).entries
      .filter(entry => entry.classification === "ROUTINE");
    expect(routineAfterExit.slice(0, 2).map(entry => entry.appointment_id))
      .toEqual([routineBeforeExit[1].appointment_id, routineBeforeExit[0].appointment_id]);

    console.log("US5_PHASE late-response-session-loss");
    privateFixture(["clear-source"]);
    const originalLate = (await request<Session>(reception, "/api/session")).data;
    const routineBeforeLoss = (await queueOf(owner, today, "MAIN")).entries
      .filter(entry => entry.classification === "ROUTINE");
    await reception.getByRole("button", { name: "Manual Routine placement" }).click();
    placement = reception.getByRole("region", { name: "Manual Routine placement" });
    await expect(placement).toBeVisible();
    await placement.getByRole("button", { name: `Move ${routineBeforeLoss[1].patient_name} up` }).click();
    await placement.getByLabel("Reason").fill("Synthetic U-05 late response");
    const lateResponse = await holdQueueResponse(reception, "/api/queue/placement", "POST");
    await placement.getByRole("button", { name: "Save placement" }).click();
    const held = await lateResponse.committed();
    expect(held.status).toBe(200);
    expect(held.body).toContain(routineBeforeLoss[1].queue_entry_id);
    await expect(recoveryRegion).toBeVisible();
    await request(reception, "/api/auth/login", "POST", { email: receptionEmail, password });
    const replacement = (await request<Session>(reception, "/api/session")).data;
    expect(replacement.id).toBe(originalLate.id);
    expect(replacement.session_marker !== originalLate.session_marker,
      "distinct session markers").toBe(true);
    await lateResponse.release();
    await expect(reception.getByRole("heading", { name: "Sign in to your clinic" })).toBeVisible();
    expect((await request<Session>(reception, "/api/session")).data.session_marker === replacement.session_marker,
      "session marker unchanged").toBe(true);
    // The committed response arrived after authority changed and may not revive state.
    await expect(recoveryRegion).toHaveCount(0);
    await expect(reception.getByText("The change was confirmed and the queue was refreshed.", { exact: true })).toHaveCount(0);
    await expect(reception.getByRole("heading", { name: "Reception queue", exact: true })).toHaveCount(0);
    await expect(reception.locator("#clinic-content")).toHaveCount(0);
    const routineAfterLoss = (await queueOf(owner, today, "MAIN")).entries
      .filter(entry => entry.classification === "ROUTINE");
    expect(routineAfterLoss.slice(0, 2).map(entry => entry.appointment_id))
      .toEqual([routineBeforeLoss[1].appointment_id, routineBeforeLoss[0].appointment_id]);
    await reception.goto("/reception");
    await expect(reception.getByRole("heading", { name: "Reception queue", exact: true })).toBeVisible();

    console.log("US5_PHASE pagehide-bfcache");
    const sessionBeforePageExit = (await request<Session>(reception, "/api/session")).data;
    const routineBeforePageExit = (await queueOf(owner, today, "MAIN")).entries
      .filter(entry => entry.classification === "ROUTINE");
    await reception.getByRole("button", { name: "Manual Routine placement" }).click();
    placement = reception.getByRole("region", { name: "Manual Routine placement" });
    await expect(placement).toBeVisible();
    await placement.getByRole("button", { name: `Move ${routineBeforePageExit[1].patient_name} up` }).click();
    await placement.getByLabel("Reason").fill("Synthetic U-05 page exit");
    const dispatch = await holdMutationDispatch(reception, "/api/queue/placement");
    await placement.getByRole("button", { name: "Save placement" }).click();
    await dispatch.wait();
    await expect(recoveryRegion).toBeVisible();
    // Real cross-document exit and return; a persisted pageshow must reauthorize.
    const persisted = await persistedHistoryReturn(reception);
    await dispatch.release().catch(() => {});
    await expect(reception.getByRole("heading", { name: "Reception queue", exact: true })).toBeVisible();
    await expect(recoveryRegion).toHaveCount(0);
    await expect(reception.getByText("The change was confirmed and the queue was refreshed.", { exact: true })).toHaveCount(0);
    const routineAfterPageExit = (await queueOf(owner, today, "MAIN")).entries
      .filter(entry => entry.classification === "ROUTINE");
    expect(routineAfterPageExit.map(entry => entry.appointment_id)).toEqual(routineBeforePageExit.map(entry => entry.appointment_id));
    expect((await request<Session>(reception, "/api/session")).data.session_marker === sessionBeforePageExit.session_marker,
      "session marker unchanged across page exit").toBe(true);
    console.log("US5_BFCACHE " + (persisted ? "persisted-pageshow-observed" : "not-restored"));

    console.log("US5_PHASE offline-checking");
    const sessionBeforeOffline = (await request<Session>(reception, "/api/session")).data;
    await receptionContext.setOffline(true);
    try {
      await expect(reception.getByText("Your session could not be verified. Reconnect or try again.", { exact: true })).toBeVisible();
      await expect(reception.getByRole("heading", { name: "Reception queue", exact: true })).toBeHidden();
      await expect(reception.getByRole("button", { name: "Refresh queues" })).toBeHidden();
    } finally { await receptionContext.setOffline(false); }
    await expect(reception.getByRole("heading", { name: "Reception queue", exact: true })).toBeVisible();
    expect((await request<Session>(reception, "/api/session")).data.session_marker === sessionBeforeOffline.session_marker,
      "session marker unchanged across offline check").toBe(true);
    const checkGate = Promise.withResolvers<void>();
    await reception.route("**/api/session", async route => { await checkGate.promise; await route.continue(); }, { times: 1 });
    await reception.bringToFront();
    await reception.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect(reception.getByRole("heading", { name: "Checking session…", exact: true })).toBeVisible();
    await expect(reception.getByRole("heading", { name: "Reception queue", exact: true })).toBeHidden();
    checkGate.resolve();
    await expect(reception.getByRole("heading", { name: "Reception queue", exact: true })).toBeVisible();
    await reception.unroute("**/api/session");

    console.log("US5_PHASE doctor-panel-pending");
    await owner.goto("/reception");
    await expect(owner.getByRole("heading", { name: "Reception queue", exact: true })).toBeVisible();
    const doctorEntry = (await queueOf(owner, today, "MAIN")).entries[0];
    if (!doctorEntry) throw new Error("Missing Doctor control target");
    const controlBeforePending = await queueOf(owner, today, "MAIN");
    expect(controlBeforePending.paused).toBe(false);
    type PendingDiscovery = {
      appointment_id: string; date: string; lane: string; control_revision: number;
      limit: number; offset: number; total: number;
      items: { id: string; issued_at?: string; expires_at: string }[];
    };
    const discoveryPath = (offset: number) =>
      `/api/queue/admission-confirmations/revocable?appointment_id=${doctorEntry.appointment_id}` +
      `&date=${today}&lane=MAIN&limit=10&offset=${offset}`;
    // The real authorized discovery GET for this exact disposable
    // Owner/appointment/date/lane succeeds before any projection exists.
    // Server ordering, pagination and authorization remain proven by the
    // signed API/DB tests; the projection below only gives the browser a
    // three-page pager to lock.
    const realDiscovery = await request<PendingDiscovery>(owner, discoveryPath(0));
    expect(realDiscovery.data).toMatchObject({
      appointment_id: doctorEntry.appointment_id, date: today, lane: "MAIN", limit: 10, offset: 0 });
    expect(realDiscovery.data.control_revision).toBeGreaterThanOrEqual(0);
    expect(realDiscovery.data.items.length).toBeLessThanOrEqual(10);

    // TEST-ONLY three-page projection (total 25: pages of 10/10/5), not
    // server state. Each projected page is served only after the real
    // authorized GET for that exact offset succeeds, and preserves its
    // appointment/date/lane/control_revision/limit/offset and envelope
    // revision; only total and items are synthetic. The synthetic ids are
    // never selected or revoked.
    const projectedTotal = 25;
    const projectedId = (n: number) =>
      `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
    const projectedIssuedAt = new Date().toISOString();
    const projectedExpiresAt = new Date(Date.now() + 30 * 60_000).toISOString();
    const discoveryOffsets: number[] = [];
    const unexpectedDiscovery: string[] = [];
    const discoveryPattern = /\/api\/queue\/admission-confirmations\/revocable(?:\?|$)/;
    const discoveryHandler = async (route: Route) => {
      const url = new URL(route.request().url());
      const params = url.searchParams;
      const exact = route.request().method() === "GET" && url.origin === origin &&
        url.pathname === "/api/queue/admission-confirmations/revocable" &&
        [...params.keys()].join(",") === "appointment_id,date,lane,limit,offset" &&
        params.get("appointment_id") === doctorEntry.appointment_id &&
        params.get("date") === today && params.get("lane") === "MAIN" &&
        params.get("limit") === "10" && ["0", "10", "20"].includes(params.get("offset") ?? "");
      if (!exact) {
        unexpectedDiscovery.push(route.request().method() + " " + url.pathname + url.search);
        await route.continue();
        return;
      }
      const offset = Number(params.get("offset"));
      discoveryOffsets.push(offset);
      const response = await route.fetch();
      const payload = response.status() === 200
        ? await response.json() as Envelope<PendingDiscovery> : null;
      if (!payload || payload.data.appointment_id !== doctorEntry.appointment_id ||
          payload.data.date !== today || payload.data.lane !== "MAIN" ||
          payload.data.limit !== 10 || payload.data.offset !== offset) {
        unexpectedDiscovery.push(`real-discovery:${response.status()}:${offset}`);
        await route.fulfill({ response });
        return;
      }
      const items = Array.from(
        { length: Math.min(10, projectedTotal - offset) }, (_, index) => {
          const n = offset + index + 1;
          return { id: projectedId(n), issued_at: projectedIssuedAt, expires_at: projectedExpiresAt };
        });
      await route.fulfill({ status: 200, contentType: "application/json",
        body: JSON.stringify({ ...payload, data: { ...payload.data, total: projectedTotal, items } }) });
    };
    let releasePause: (() => void) | undefined;
    await owner.route(discoveryPattern, discoveryHandler);
    try {
      const doctorPanel = await openDoctor(owner, doctorEntry.patient_name, "MAIN");
      const previous = doctorPanel.getByRole("button", { name: "Previous", exact: true });
      const next = doctorPanel.getByRole("button", { name: "Next", exact: true });
      await expect(doctorPanel.getByRole("button", { name: "Issue additional-case approval" })).toBeEnabled();
      await expect(doctorPanel.getByText("1\u201310 / 25", { exact: true })).toBeVisible();
      await expect(previous).toBeDisabled();
      await expect(next).toBeEnabled();
      // Navigate to the second page: rendered, with both pager buttons enabled.
      await next.click();
      await expect(doctorPanel.getByText("11\u201320 / 25", { exact: true })).toBeVisible();
      await expect(doctorPanel.getByRole("radio")).toHaveCount(10);
      await expect(doctorPanel.getByRole("radio",
        { name: `Additional-case approval ${projectedId(11)}`, exact: true })).toBeVisible();
      await expect(doctorPanel.getByRole("radio",
        { name: `Additional-case approval ${projectedId(20)}`, exact: true })).toBeVisible();
      await expect(previous).toBeEnabled();
      await expect(next).toBeEnabled();
      expect(unexpectedDiscovery).toEqual([]);
      expect(discoveryOffsets[discoveryOffsets.length - 1]).toBe(10);

      // Hold a real committed Pause response; the pending guarded context
      // must lock the pager from a both-enabled state, not from page bounds.
      releasePause = await heldPost(owner, "**/api/queue/pause");
      await doctorPanel.getByRole("button", { name: "Pause admission" }).click();
      try {
        await expect(doctorPanel.getByRole("button", { name: "Pause admission" })).toBeDisabled();
        await expect(doctorPanel.getByRole("button", { name: "Issue additional-case approval" })).toBeDisabled();
        // The Owner's own lane-level control is part of the same guarded context.
        await expect(owner.getByRole("button", { name: "Queue controls" })).toBeDisabled();
        await expect(previous).toBeDisabled();
        await expect(next).toBeDisabled();
        await expect(doctorPanel.getByRole("button", { name: "Close", exact: true })).toBeDisabled();
        await expect(doctorPanel.getByRole("radio").first()).toBeDisabled();
        // Attempting to page while held sends no paging request and the
        // second page stays put. Force clicks deliver real mouse events to
        // the disabled buttons; a disabled button fires no click.
        const offsetsWhileHeld = [...discoveryOffsets];
        await next.click({ force: true });
        await previous.click({ force: true });
        await settleFrames(owner);
        expect(discoveryOffsets).toEqual(offsetsWhileHeld);
        await expect(doctorPanel.getByText("11\u201320 / 25", { exact: true })).toBeVisible();
        await expect(previous).toBeDisabled();
        await expect(next).toBeDisabled();
        expect(unexpectedDiscovery).toEqual([]);
      } finally {
        releasePause();
      }

      // Pager unlocks on the same second page and navigates again both ways.
      await expect(doctorPanel.getByRole("button", { name: "Resume admission" })).toBeEnabled();
      await expect(owner.getByRole("button", { name: "Queue controls" })).toBeEnabled();
      await expect(doctorPanel.getByText("11\u201320 / 25", { exact: true })).toBeVisible();
      await expect(previous).toBeEnabled();
      await expect(next).toBeEnabled();
      await next.click();
      await expect(doctorPanel.getByText("21\u201325 / 25", { exact: true })).toBeVisible();
      await expect(doctorPanel.getByRole("radio")).toHaveCount(5);
      await expect(previous).toBeEnabled();
      await expect(next).toBeDisabled();
      await previous.click();
      await expect(doctorPanel.getByText("11\u201320 / 25", { exact: true })).toBeVisible();
      await expect(previous).toBeEnabled();
      await expect(next).toBeEnabled();
      expect(discoveryOffsets[discoveryOffsets.length - 1]).toBe(10);
      expect(unexpectedDiscovery).toEqual([]);

      // Restore the unpaused state through the UI, with server readback:
      // exactly the Pause and Resume transitions (+2 control revisions).
      await doctorPanel.getByRole("button", { name: "Resume admission" }).click();
      await expect(doctorPanel.getByRole("button", { name: "Pause admission" })).toBeEnabled();
      const restored = await queueOf(owner, today, "MAIN");
      expect(restored.paused).toBe(false);
      expect(restored.control_revision).toBe(controlBeforePending.control_revision + 2);
      await doctorPanel.getByRole("button", { name: "Close", exact: true }).click();
      await expect(doctorPanel).toHaveCount(0);
    } finally {
      releasePause?.();
      await owner.unroute("**/api/queue/pause");
      await owner.unroute(discoveryPattern, discoveryHandler);
    }

    console.log("US5_PHASE explicit-sign-out");
    // Explicit Sign out with queue state and an unresolved recovery present:
    // protected content unmounts immediately, before the held logout reply.
    await reception.goto("/reception");
    await expect(reception.getByRole("heading", { name: "Reception queue", exact: true })).toBeVisible();
    const signOutRoutine = (await queueOf(owner, today, "MAIN")).entries
      .filter(entry => entry.classification === "ROUTINE");
    expect(signOutRoutine.length).toBeGreaterThanOrEqual(2);
    await expect(laneRegion(reception, "MAIN").getByText(signOutRoutine[0].patient_name).first()).toBeVisible();
    await reception.route("**/api/queue/placement", async route => {
      if (route.request().method() !== "POST") { await route.continue(); return; }
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      await route.fulfill({ status: 502, body: "{}" });
    });
    await reception.getByRole("button", { name: "Manual Routine placement" }).click();
    placement = reception.getByRole("region", { name: "Manual Routine placement" });
    await expect(placement).toBeVisible();
    await placement.getByRole("button", { name: `Move ${signOutRoutine[1].patient_name} up` }).click();
    await placement.getByLabel("Reason").fill("Synthetic U-05 sign out clearing");
    await placement.getByRole("button", { name: "Save placement" }).click();
    await expect(placement.getByRole("button", { name: "Retry the uncertain change" })).toBeVisible();
    await expect(recoveryRegion).toBeVisible();
    const releaseLogout = await heldPost(reception, "**/api/auth/logout");
    await reception.getByRole("button", { name: "Sign out", exact: true }).click();
    await expect(reception.getByRole("heading", { name: "Signing out…", exact: true })).toBeVisible();
    await expect(reception.getByRole("heading", { name: "Reception queue", exact: true })).toHaveCount(0);
    await expect(reception.locator("#clinic-content")).toHaveCount(0);
    await expect(recoveryRegion).toHaveCount(0);
    await expect(reception.getByText(signOutRoutine[0].patient_name)).toHaveCount(0);
    await expect(reception.getByRole("button", { name: "Sign out", exact: true })).toHaveCount(0);
    await expect(reception).toHaveURL(/\/reception$/);
    releaseLogout();
    await expect(reception.getByRole("heading", { name: "Sign in to your clinic" })).toBeVisible();
    await request(reception, "/api/session", "GET", undefined, 401);
    await reception.unroute("**/api/queue/placement");
    await reception.unroute("**/api/auth/logout");
    // The committed placement effect exists exactly once after sign out.
    const routineAfterSignOut = (await queueOf(owner, today, "MAIN")).entries
      .filter(entry => entry.classification === "ROUTINE");
    expect(routineAfterSignOut.slice(0, 2).map(entry => entry.appointment_id))
      .toEqual([signOutRoutine[1].appointment_id, signOutRoutine[0].appointment_id]);
  } finally {
    await ownerContext.close();
    await receptionContext.close();
  }
});
