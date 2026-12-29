import { execFileSync } from "node:child_process";
import { randomBytes, randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Page, type Request, type Response } from "@playwright/test";
import { holdMutationDispatch } from "./session-continuity";
import { captureNativeMatrix } from "./native-evidence";

const origin = "http://127.0.0.1:3000";
const repository = resolve(__dirname, "../..");
const ownerEmail = "wave5-us3-owner@example.invalid";
const receptionEmail = "wave5-us3-receptionist@example.invalid";
const reason = "Synthetic U-03 acceptance";
const none = { discount_type: "NONE", discount_value: "0.00", discount_reason: null };

// Fixed checkpoints locate stalled awaits without logging request data.
async function observeAwait<T>(stage: string, run: () => Promise<T>): Promise<T> {
  const started = performance.now();
  console.log("US3_AWAIT begin " + stage);
  try {
    const completed = await run();
    console.log("US3_AWAIT end " + stage + " ms=" + Math.round(performance.now() - started));
    return completed;
  } catch (error) {
    console.log("US3_AWAIT reject " + stage + " ms=" + Math.round(performance.now() - started));
    throw error;
  }
}

type Envelope<T> = { data: T; revision: number };
type Patient = { id: string; name_parts: string[] };
type Session = { id: string; organization_id: string; role: string; operational_manager: boolean; revision: number; session_marker: string };
type Quote = { base_egp: string; net_egp: string; price_revision: number; followup_revision?: number };
type Candidate = { starts_at: string; ends_at: string; available: boolean; origin: string };
type Slots = { booking_mode: string; open_eligible: boolean; candidates: Candidate[]; schedule_revision: number };
type Appointment = {
  id: string; patient_id: string; service_date: string; status: string; service_type: string;
  number: number;
  booking_mode: string; starts_at: string | null; ends_at: string | null;
  base_egp: string; net_egp: string; creation_standard_base_egp: string; discount_type: string;
  discount_value: string; discount_reason: string | null; is_free: boolean; pricing_version: number;
  decision_control?: { source_visit_id: string };
};
type CalendarPage = { items: (Appointment & { patient_name: string })[]; next_cursor: string | null };
type Qualification = {
  preferential_available: boolean; actual_service_type: string; source_visit_id: string;
  source_decision_revision: number; visit_revision: number; followup_revision: number;
  decision_control: { completion_local_date: string; actor_role: string; kind: string };
};
type Source = { appointment: Appointment; visitId: string };
type Queue = { control_revision: number; capacity_policy_version: number; entries: {
  appointment_id: string; appointment_revision: number; queue_entry_revision: number;
}[] };

function disposableProject() {
  const project = process.env.CP_CI_PROJECT ?? "";
  if (process.env.CI !== "true" || !/^carepulse-ci-[0-9]+-[0-9]+$/.test(project) ||
      process.env.COMPOSE_PROJECT_NAME !== project) throw new Error("U-03 requires disposable Compose CI");
  return project;
}

function compose(profile: "test" | "sender", args: string[]) {
  try {
    return execFileSync("docker", ["compose", "-p", disposableProject(), "--profile", profile, "run", "--rm", "--no-deps", "-T", ...args], {
      cwd: repository, encoding: "utf8", timeout: 30_000, maxBuffer: 64 * 1024, stdio: ["ignore", "pipe", "pipe"],
    }).trim();
  } catch { throw new Error("Disposable U-03 fixture process failed"); }
}

function privateFixture(args: string[]) {
  const migration = process.env.CP_MIGRATION_SECRET_FILE;
  const config = process.env.CP_WAVE5_COMPOSE_CONFIG_PATH;
  if (!migration || !config) throw new Error("Missing private U-03 fixture inputs");
  return compose("test", ["-e", "CI=true", "-e", "CP_CI_PROJECT=" + disposableProject(),
    "-e", "COMPOSE_PROJECT_NAME=" + disposableProject(), "-e", "CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json",
    "-v", migration + ":/run/secrets/migration_password:ro", "-v", config + ":/tmp/foundation-compose.json:ro",
    "test", "python", "tests/e2e/wave5-us1-fixture.py", ...args]);
}

async function request<T>(page: Page, path: string, method: "GET" | "POST" | "PATCH" = "GET", body?: object, expected = 200): Promise<Envelope<T>> {
  const reply = await page.evaluate(async ({ path, method, body, key }) => {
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
      proof: params.get("proof"), name: "Synthetic U-03 staff", password };
    if (!intent.organization_id || !intent.invitation_id || !intent.proof) throw new Error();
    if (privateFixture(["clear-source"]) !== "SOURCE_RESET") throw new Error();
    await page.goto("/auth/login");
    await request(page, "/api/auth/invite-accept", "POST", intent);
    await request(page, "/api/auth/login", "POST", { email, password });
    await page.goto("/appointments");
    await expect(page.getByRole("heading", { name: "Appointments", exact: true })).toBeVisible();
  } catch { throw new Error("Synthetic U-03 activation/login failed"); }
}

async function inviteReceptionist(owner: Page, reception: Page, organization: string, password: string) {
  const { data: staff } = await request<{ id: string; revision: number; security_revision: number }>(
    owner, "/api/staff/receptionists", "POST", { email: receptionEmail, name: "Synthetic U-03 Receptionist", reason }, 201);
  await request(owner, "/api/staff/receptionists/" + staff.id + "/invite", "POST", {
    reason, expected_revision: staff.revision, expected_security_revision: staff.security_revision,
  });
  if (!/^[0-9a-f-]{36}$/i.test(organization) ||
      compose("sender", ["sender", "--organization-id", organization]) !== "SENT") throw new Error("Synthetic U-03 invitation unavailable");
  const link = compose("test", ["test", "python", "tests/e2e/extract_mailpit_invitation.py", "--recipient", receptionEmail, "--kind", "invite"]);
  await activate(reception, link, receptionEmail, password);
  const actor = (await request<Session>(reception, "/api/session")).data;
  expect(actor).toMatchObject({ organization_id: organization, role: "RECEPTIONIST", operational_manager: false });
  return actor;
}

async function pricing(owner: Page, standard: string, initialize = false) {
  const current = await request<{ followup_revision: number; followup_last_day_inclusive: number }>(owner, "/api/settings/pricing");
  return request(owner, "/api/settings/pricing", "PATCH", {
    standard_new_exam_egp: standard, expected_price_revision: current.revision, reason,
    ...(initialize ? { preferential_followup_egp: "40.00" } : {}),
    ...(initialize && current.data.followup_last_day_inclusive !== 7 ?
      { followup_last_day_inclusive: 7, expected_followup_revision: current.data.followup_revision } : {}),
  });
}

async function schedule(owner: Page, mode: "OPEN" | "EXACT_TIME", holiday: string) {
  const current = await request(owner, "/api/settings/schedule");
  const weekdays = [1, 2, 3, 4, 5, 6, 7];
  const timed = mode === "EXACT_TIME";
  const config = {
    booking_mode: mode, duration_minutes: timed ? "30" : null, holiday_booking_enabled: false, allow_overlap: false,
    no_show_cutoff: { enabled: false, local_time: null }, working_weekdays: weekdays,
    weekly_work_periods: timed ? weekdays.map(weekday => ({ weekday, starts_at: "09:00", ends_at: "12:00" })) : [],
    weekly_breaks: timed ? weekdays.map(weekday => ({ weekday, starts_at: "10:00", ends_at: "10:30" })) : [],
    weekly_manual_slots: [], open_override_dates: [], override_work_periods: [], manual_slots_by_date: {}, holidays: [holiday],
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
    name_parts: ["Synthetic", "Booking", suffix], phone_raw: "01012345678", date_of_birth: "1990-01-01",
  }, 201)).data;
}

async function completedSource(owner: Page, record: Patient, priceRevision: number): Promise<Source> {
  const { data: appointment } = await request<Appointment>(owner, "/api/intake/emergency", "POST", {
    patient_id: record.id, physical_presence_confirmed: true, discount: none,
    expected_base_egp: "100.00", expected_net_egp: "100.00", expected_price_revision: priceRevision,
  }, 201);
  const queue = await request<Queue>(owner, "/api/queue?date=" + appointment.service_date + "&lane=EMERGENCY");
  const selected = queue.data.entries.find(entry => entry.appointment_id === appointment.id);
  if (!selected) throw new Error("Synthetic source queue entry missing");
  const admission = await request(owner, "/api/settings/admission");
  const { data: admitted } = await request<{ visit_id: string; status: string }>(owner, "/api/queue/admit", "POST", {
    appointment_id: appointment.id, patient_id: record.id, date: appointment.service_date, lane: "EMERGENCY",
    expected_appointment_revision: selected.appointment_revision, expected_queue_day_revision: queue.revision,
    expected_control_revision: queue.data.control_revision, expected_capacity_revision: queue.data.capacity_policy_version,
    expected_admission_revision: admission.revision, expected_queue_entry_revision: selected.queue_entry_revision,
    expected_head_appointment_id: selected.appointment_id, physical_presence_confirmed: true,
  });
  expect(admitted.status).toBe("In Examination");
  const detail = await request(owner, "/api/appointments/" + appointment.id);
  const visit = await request(owner, "/api/visits/" + admitted.visit_id);
  const completed = await request<{ status: string }>(owner, "/api/visits/" + admitted.visit_id + "/complete", "POST", {
    expected_appointment_revision: detail.revision, expected_visit_revision: visit.revision, examination_occurred: true,
  });
  expect(completed.data.status).toBe("Completed");
  return { appointment, visitId: admitted.visit_id };
}

function dayAfter(date: string, days: number) {
  const fixtureDate = new Date(date + "T12:00:00Z");
  fixtureDate.setUTCDate(fixtureDate.getUTCDate() + days);
  return fixtureDate.toISOString().slice(0, 10);
}

const slotRegion = (page: Page) => page.getByRole("region", { name: "Choose booking availability" });
const slotRadios = (page: Page) => slotRegion(page).getByRole("radio");
const confirm = (page: Page) => page.getByRole("button", { name: "Confirm booking", exact: true });
const quoteButton = (page: Page) => page.getByRole("button", { name: "Get price quote", exact: true });

async function choosePatient(page: Page, record: Patient) {
  await page.goto("/appointments");
  await selectBookingPatient(page, record);
}

async function selectBookingPatient(page: Page, record: Patient) {
  await page.getByRole("button", { name: "New booking", exact: true }).click();
  const heading = page.getByRole("heading", { name: "New booking", exact: true });
  await expect(heading).toBeFocused();
  await expect(heading).toBeInViewport({ ratio: 1 });
  await page.getByLabel("Search by phone", { exact: true }).fill("01012345678");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await page.getByRole("button", { name: "Select patient " + record.name_parts.join(" ") + ", record " + record.id, exact: true }).click();
  await expect(page.getByRole("heading", { name: "Selected patient" })).toBeVisible();
}

async function selectDate(page: Page, date: string) {
  const field = page.getByLabel("Cairo service date", { exact: true });
  const same = await field.inputValue() === date;
  // A conflict triggers its own read. Let that read settle before observing an explicit refresh.
  if (same) await expect(slotRegion(page).getByText("Booking mode:", { exact: false })).toBeVisible();
  const [response] = await Promise.all([
    page.waitForResponse(reply => {
      const url = new URL(reply.url());
      return url.pathname === "/api/slots" && url.searchParams.get("service_date") === date;
    }),
    same ? page.getByRole("button", { name: "Refresh slots" }).click() : field.fill(date),
  ]);
  expect(response.status()).toBe(200);
  const { data: slots } = await response.json() as Envelope<Slots>;
  await expect(slotRegion(page).getByText("Booking mode:", { exact: false })).toBeVisible();
  await expect(page.locator('input[name="booking-slot"]:checked')).toHaveCount(0);
  await expect(confirm(page)).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Review booking details" })).toHaveCount(0);
  return slots;
}

async function chooseExact(page: Page, slots: Slots, index: number) {
  expect(slots.booking_mode).toBe("EXACT_TIME");
  await expect(slotRadios(page)).toHaveCount(slots.candidates.length);
  for (const [position, candidate] of slots.candidates.entries()) {
    if (candidate.available) await expect(slotRadios(page).nth(position)).toBeEnabled();
    else await expect(slotRadios(page).nth(position)).toBeDisabled();
  }
  expect(slots.candidates[index]?.available).toBe(true);
  await slotRadios(page).nth(index).check();
  return slots.candidates[index];
}

async function quote(page: Page, service: string, kind = "NONE", value = "0.00") {
  const [response] = await Promise.all([
    page.waitForResponse(reply => {
      const url = new URL(reply.url());
      return url.pathname === "/api/settings/pricing" && url.searchParams.get("service_type") === service &&
        url.searchParams.get("discount_type") === kind && url.searchParams.get("discount_value") === value;
    }),
    page.getByRole("button", { name: displayMessages(await page.locator("html").getAttribute("lang") === "ar" ? "ar" : "en").booking.quoteRequest, exact: true }).click(),
  ]);
  expect(response.status()).toBe(200);
  const { data } = await response.json() as Envelope<{ price_quote: Quote }>;
  const labels = displayMessages(await page.locator("html").getAttribute("lang") === "ar" ? "ar" : "en").booking;
  await expect(page.getByRole("region", { name: labels.readback }).getByText(labels.net, { exact: true })).toBeVisible();
  return data.price_quote;
}

function terms(record: Patient, date: string, slots: Slots, current: Quote, candidate?: Candidate) {
  return {
    patient_id: record.id, service_date: date, requested_service_type: "NEW_EXAMINATION", discount: none,
    expected_base_egp: current.base_egp, expected_net_egp: current.net_egp, expected_price_revision: current.price_revision,
    expected_schedule_revision: slots.schedule_revision,
    ...(candidate ? { starts_at: candidate.starts_at, ends_at: candidate.ends_at } : {}),
  };
}

async function bookingReply(page: Page, body: object, status: number) {
  const [response] = await Promise.all([
    page.waitForResponse(reply => new URL(reply.url()).pathname === "/api/appointments" && reply.request().method() === "POST"),
    confirm(page).click(),
  ]);
  expect(response.status()).toBe(status);
  expect(response.headers()["cache-control"]).toContain("no-store");
  expect(response.request().postDataJSON()).toEqual(body);
  expect(Boolean(await response.request().headerValue("Idempotency-Key"))).toBe(true);
  return response;
}

function snapshot(appointment: Appointment) {
  const { base_egp, net_egp, creation_standard_base_egp, discount_type, discount_value, discount_reason, is_free, pricing_version } = appointment;
  return { base_egp, net_egp, creation_standard_base_egp, discount_type, discount_value, discount_reason, is_free, pricing_version };
}

function displayMessages(locale: "en" | "ar") {
  return JSON.parse(readFileSync(resolve(repository, "apps/web/i18n/messages", locale + ".json"), "utf8")) as {
    appointments: { daily: string; date: string; cairoDay: string; chooseDate: string; refresh: string; nextPage: string; previousPage: string; openNamed: string; unavailable: string; openDay: string; pageResults: string; title: string; newBooking: string; returnToBooking: string; backToAppointments: string; selectedPatient: string };
    booking: Record<string, string>;
    patientHistory: { appointmentDetail: string; openNamed: string; starts: string; ends: string; date: string };
  };
}

async function switchLocale(page: Page, locale: "en" | "ar") {
  if (await page.locator("html").getAttribute("lang") !== locale) {
    await page.locator(`.locale-switcher button[lang="${locale}"]`).click();
  }
  await expect(page.locator("html")).toHaveAttribute("lang", locale);
  await expect(page.locator("html")).toHaveAttribute("dir", locale === "ar" ? "rtl" : "ltr");
  await expect(page.locator(".locale-switcher")).toHaveAttribute("aria-busy", "false");
}

async function bookingReachability(page: Page, record: Patient) {
  for (const locale of ["en", "ar"] as const) {
    await switchLocale(page, locale);
    const labels = displayMessages(locale).appointments;
    const booking = page.getByRole("region", { name: labels.newBooking, exact: true });
    const heading = booking.getByRole("heading", { name: labels.newBooking, exact: true });
    await booking.getByRole("button", { name: labels.backToAppointments, exact: true }).click();
    const pageHeading = page.getByRole("heading", { name: labels.title, level: 1, exact: true });
    await expect(pageHeading).toBeFocused();
    await expect(pageHeading).toBeInViewport({ ratio: 1 });
    await page.getByRole("button", { name: labels.returnToBooking, exact: true }).click();
    await expect(heading).toBeFocused();
    await expect(heading).toBeInViewport({ ratio: 1 });
    await expect(booking.getByRole("region", { name: labels.selectedPatient, exact: true }).getByText(record.id, { exact: true })).toBeVisible();
  }
  await switchLocale(page, "en");
}

function calendarResponse(page: Page, date: string) {
  return page.waitForResponse(reply => {
    const url = new URL(reply.url());
    return url.pathname === "/api/appointments" && url.searchParams.get("service_date") === date && reply.request().method() === "GET";
  });
}

async function collectionOnly(page: Page, exercise: () => Promise<void>) {
  let forbiddenReads = 0;
  const observe = (entry: Request) => {
    const path = new URL(entry.url()).pathname;
    if (entry.method() === "GET" && (/^\/api\/patients(?:\/|$)/.test(path) || /^\/api\/appointments\//.test(path))) forbiddenReads++;
  };
  page.on("request", observe);
  try { await exercise(); } finally { page.off("request", observe); }
  expect(forbiddenReads).toBe(0);
}

async function calendarDay(page: Page, date: string, locale: "en" | "ar") {
  await switchLocale(page, locale);
  const labels = displayMessages(locale).appointments;
  const region = page.getByRole("region", { name: labels.daily, exact: true });
  const field = region.getByLabel(labels.date, { exact: true });
  const same = await field.inputValue() === date;
  const [response] = await Promise.all([calendarResponse(page, date),
    same ? region.getByRole("button", { name: labels.refresh }).click() : field.fill(date)]);
  expect(response.status()).toBe(200);
  expect(response.headers()["cache-control"]).toContain("no-store");
  const localized = await page.evaluate(({ date, locale }) => new Intl.DateTimeFormat(locale, {
    dateStyle: "long", timeZone: "Africa/Cairo", calendar: "gregory",
  }).format(new Date(date + "T12:00:00Z")), { date, locale });
  await expect(field).toHaveAttribute("type", "date");
  await expect(field).toHaveValue(date);
  await expect(field).toHaveAccessibleDescription(labels.cairoDay.replace("{date}", localized));
  return (await response.json() as Envelope<CalendarPage>).data;
}

async function calendarRows(page: Page, listed: CalendarPage, locale: "en" | "ar") {
  const labels = displayMessages(locale).appointments;
  const region = page.getByRole("region", { name: labels.daily, exact: true });
  const rows = region.getByRole("listitem");
  await expect(rows).toHaveCount(listed.items.length);
  await expect(rows.getByRole("heading", { level: 3 })).toHaveText(listed.items.map(appointment => appointment.patient_name));
  await expect(rows.locator("h3 bdi")).toHaveText(listed.items.map(appointment => appointment.patient_name));
  await expect(rows.locator('bdi[dir="ltr"]')).toHaveText(listed.items.map(appointment => appointment.patient_id));
  const links = rows.getByRole("link");
  await expect(links).toHaveCount(listed.items.length);
  for (const [index, appointment] of listed.items.entries()) {
    await expect(links.nth(index)).toHaveAccessibleName(labels.openNamed.replace("{name}", appointment.patient_name).replace("{id}", appointment.patient_id));
  }
  expect(await links.evaluateAll(nodes => nodes.map(node => node.getAttribute("href")))).toEqual(listed.items.map(appointment => "/patients/" + appointment.patient_id));
}

async function pagedCalendar(page: Page, date: string, locale: "en" | "ar", expected: Map<string, string>) {
  const labels = displayMessages(locale).appointments;
  const region = page.getByRole("region", { name: labels.daily, exact: true });
  const first = await calendarDay(page, date, locale);
  expect(first.items).toHaveLength(25);
  expect(Boolean(first.next_cursor)).toBe(true);
  await calendarRows(page, first, locale);
  const previous = region.getByRole("button", { name: labels.previousPage, exact: true });
  const forward = region.getByRole("button", { name: labels.nextPage, exact: true });
  const status = region.getByRole("status");
  await expect(status).toHaveText(labels.pageResults.replace("{count}", "25"));
  await region.getByRole("button", { name: labels.refresh, exact: true }).focus();
  await page.keyboard.press("Tab");
  await expect(previous).toBeFocused();
  await expect(previous).toBeDisabled();
  await page.keyboard.press("Tab");
  await expect(forward).toBeFocused();
  const [reply] = await Promise.all([calendarResponse(page, date), page.keyboard.press("Enter")]);
  expect(reply.status()).toBe(200);
  const next = (await reply.json() as Envelope<CalendarPage>).data;
  expect(next.items).toHaveLength(1);
  expect(next.next_cursor).toBeNull();
  await calendarRows(page, next, locale);
  await expect(forward).toBeFocused();
  await expect(forward).toBeDisabled();
  await expect(status).toHaveText(labels.pageResults.replace("{count}", "1"));
  expect(new Map([...first.items, ...next.items].map(row => [row.patient_id, row.patient_name]))).toEqual(expected);
  await page.keyboard.press("Shift+Tab");
  await expect(previous).toBeFocused();
  const [back] = await Promise.all([calendarResponse(page, date), page.keyboard.press("Enter")]);
  expect((await back.json() as Envelope<CalendarPage>).data.items.map(row => row.id)).toEqual(first.items.map(row => row.id));
  await calendarRows(page, first, locale);
  await expect(previous).toBeFocused();
}

async function malformedCalendar(page: Page, date: string) {
  const labels = displayMessages("en").appointments;
  const region = page.getByRole("region", { name: labels.daily, exact: true });
  const match = (url: URL) => url.pathname === "/api/appointments" && url.searchParams.get("service_date") === date;
  for (const invalid of [undefined, null, 123, " "]) {
    await page.route(match, async route => {
      const response = await route.fetch();
      const envelope = await response.json() as Envelope<CalendarPage>;
      // Corrupt one row at the HTTP boundary; all other rows are real and valid.
      const rows = envelope.data.items.map((row, index) => index === 1 ? { ...row, patient_name: invalid } : row);
      await route.fulfill({ response, json: { ...envelope, data: { ...envelope.data, items: rows } } });
    });
    try {
      await region.getByRole("button", { name: labels.refresh }).click();
      await expect(region.getByRole("status")).toHaveText(labels.unavailable);
      await expect(region.getByRole("button", { name: labels.refresh, exact: true })).toBeFocused();
      await expect(region.getByRole("listitem")).toHaveCount(0);
      await expect(region.getByRole("link")).toHaveCount(0);
      await expect(region.getByRole("button", { name: labels.nextPage })).toBeDisabled();
    } finally { await page.unroute(match); }
    await calendarDay(page, date, "en");
    await expect(region.getByRole("listitem")).toHaveCount(25);
    await expect(region.getByRole("button", { name: labels.refresh, exact: true })).toBeFocused();
  }
}

async function invalidCalendarDate(page: Page, date: string) {
  const labels = displayMessages("en").appointments;
  const region = page.getByRole("region", { name: labels.daily, exact: true });
  const field = region.getByLabel(labels.date, { exact: true });
  let invalidReads = 0;
  const observe = (entry: Request) => {
    const url = new URL(entry.url());
    if (["/api/appointments", "/api/slots"].includes(url.pathname) && !/^\d{4}-\d{2}-\d{2}$/.test(url.searchParams.get("service_date") ?? "")) invalidReads++;
  };
  page.on("request", observe);
  try {
    for (const value of ["", "10000-01-01"]) {
      await field.fill(value);
      await expect(field).toHaveValue("");
      await expect(region.getByText(labels.chooseDate, { exact: true })).toBeVisible();
      await expect(region.getByRole("listitem")).toHaveCount(0);
      await expect(region.locator("#calendar-cairo-day")).toHaveCount(0);
      await calendarDay(page, date, "en");
      await expect(region.getByRole("listitem")).toHaveCount(25);
    }
  } finally { page.off("request", observe); }
  expect(invalidReads).toBe(0);
}

async function calendarIdentityProof(owner: Page, reception: Page, existing: Patient, booking: { date: string; slots: Slots; quote: Quote }) {
  const expected = new Map([[existing.id, existing.name_parts.join(" ")]]);
  const duplicate = await patient(owner, "Ordinary");
  expect(duplicate.name_parts).toEqual(existing.name_parts);
  expect(duplicate.id).not.toBe(existing.id);
  const duplicateReceipt = (await request<Appointment>(owner, "/api/appointments", "POST", terms(duplicate, booking.date, booking.slots, booking.quote), 201)).data;
  expected.set(duplicate.id, duplicate.name_parts.join(" "));
  for (let i = 0; i < 24; i++) {
    const record = (await request<Patient>(owner, "/api/patients", "POST", {
      name_parts: ["Synthetic", "Calendar", `Record${i}`], phone_raw: "01087654321", date_of_birth: "1990-01-01",
    }, 201)).data;
    await request(owner, "/api/appointments", "POST", terms(record, booking.date, booking.slots, booking.quote), 201);
    expected.set(record.id, record.name_parts.join(" "));
  }
  await owner.goto("/appointments");
  await reception.goto("/appointments");
  await collectionOnly(owner, () => pagedCalendar(owner, booking.date, "en", expected));
  await collectionOnly(reception, () => pagedCalendar(reception, booking.date, "ar", expected));
  const path = "/api/patients/" + duplicate.id;
  const before = (await request<Patient & { demographic_revision: number; lifecycle_revision: number }>(owner, path)).data;
  const renamed = (await request<typeof before>(owner, path, "PATCH", {
    name_parts: ["Synthetic", "Booking", "ليلى"], expected_demographic_revision: before.demographic_revision,
  })).data;
  expect(renamed.name_parts).toEqual(["Synthetic", "Booking", "ليلى"]);
  const archived = await request<{ archived: boolean }>(owner, path + "/archive", "POST", { reason, expected_lifecycle_revision: renamed.lifecycle_revision });
  expect(archived.data.archived).toBe(true);
  expected.set(duplicate.id, renamed.name_parts.join(" "));
  for (const page of [owner, reception]) {
    for (const locale of ["en", "ar"] as const) await collectionOnly(page, () => pagedCalendar(page, booking.date, locale, expected));
    const detail = (await request<Appointment>(page, "/api/appointments/" + duplicateReceipt.id)).data;
    expect(detail).toMatchObject({ id: duplicateReceipt.id, patient_id: duplicate.id, status: "Booked", ...snapshot(duplicateReceipt) });
    expect(detail).not.toHaveProperty("patient_name");
    await switchLocale(page, "en");
  }
  await narrowBookingDuringCalendarRead(reception);
  await collectionOnly(owner, async () => {
    await malformedCalendar(owner, booking.date);
    await invalidCalendarDate(owner, booking.date);
  });
}

async function narrowBookingDuringCalendarRead(page: Page) {
  const original = page.viewportSize()!;
  await switchLocale(page, "ar");
  const labels = displayMessages("ar").appointments;
  await page.setViewportSize({ width: 320, height: 844 });
  const calendar = page.getByRole("region", { name: labels.daily, exact: true });
  await expect(calendar.getByRole("listitem")).toHaveCount(25);
  const path = /\/api\/appointments\?/;
  const intercepted = Promise.withResolvers<void>();
  const release = Promise.withResolvers<void>();
  await page.route(path, async route => {
    const response = await observeAwait("narrow-calendar-transport", () => route.fetch());
    intercepted.resolve();
    await release.promise;
    await route.fulfill({ response });
  });
  try {
    await calendar.getByRole("button", { name: labels.refresh, exact: true }).click();
    await observeAwait("narrow-calendar-intercepted", () => intercepted.promise);
    await expect(calendar.getByRole("listitem")).toHaveCount(0);
    await page.getByRole("button", { name: labels.newBooking, exact: true }).click();
    const heading = page.getByRole("heading", { name: labels.newBooking, exact: true });
    await expect(heading).toBeFocused();
    await expect(heading).toBeInViewport({ ratio: 1 });
    await page.getByRole("button", { name: labels.backToAppointments, exact: true }).click();
    await page.getByRole("button", { name: labels.returnToBooking, exact: true }).click();
    await expect(heading).toBeFocused();
    await expect(heading).toBeInViewport({ ratio: 1 });
    release.resolve();
    await expect(calendar.getByRole("listitem")).toHaveCount(25);
    await expect(heading).toBeFocused();
    await expect(heading).toBeInViewport({ ratio: 1 });
  } finally {
    release.resolve();
    await observeAwait("narrow-calendar-unroute", () => page.unroute(path));
    await page.setViewportSize(original);
    await switchLocale(page, "en");
  }
}

async function commitmentReadback(page: Page, commitment: { record: Patient; date: string; quote: Quote; service: string; candidate?: Candidate }) {
  for (const locale of ["en", "ar"] as const) {
    await switchLocale(page, locale);
    const labels = displayMessages(locale);
    const region = page.getByRole("region", { name: labels.booking.readback, exact: true });
    await expect(region).toBeVisible();
    await expect(region.locator("bdi").filter({ hasText: commitment.record.name_parts.join(" ") })).toHaveCount(1);
    await expect(region.locator('bdi[dir="ltr"]')).toHaveText(commitment.record.id);
    const localized = await page.evaluate(({ date, quote, candidate, locale }) => {
      const clock = new Intl.DateTimeFormat(locale, { timeZone: "Africa/Cairo", hour: "2-digit", minute: "2-digit", timeZoneName: "shortOffset" });
      return {
        date: new Intl.DateTimeFormat(locale, { dateStyle: "long", timeZone: "Africa/Cairo", calendar: "gregory" }).format(new Date(date + "T12:00:00Z")),
        net: new Intl.NumberFormat(locale, { style: "currency", currency: "EGP", minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Number(quote.net_egp)),
        slot: candidate ? clock.format(new Date(candidate.starts_at)) + " – " + clock.format(new Date(candidate.ends_at)) : null,
      };
    }, { ...commitment, locale });
    await expect(region.locator("time")).toHaveText(localized.date);
    await expect(region.locator("time")).toHaveAttribute("datetime", commitment.date);
    await expect(region.getByText(localized.slot ?? labels.appointments.openDay, { exact: true })).toBeVisible();
    await expect(region.getByText(commitment.service === "FOLLOW_UP" ? labels.booking.followUp : labels.booking.newExamination, { exact: true })).toBeVisible();
    await expect(region.getByText(labels.booking.net, { exact: true }).locator("xpath=following-sibling::dd")).toHaveText(localized.net);
  }
  await switchLocale(page, "en");
}

async function intervalDisplay(page: Page, appointment: Appointment, surface: "receipt" | "history") {
  const role = (await request<Session>(page, "/api/session")).data.role === "DOCTOR_OWNER" ? "owner" : "receptionist";
  for (const locale of ["en", "ar"] as const) {
    await observeAwait("interval-display-locale", () => switchLocale(page, locale));
    const { booking, patientHistory: h } = displayMessages(locale);
    if (surface === "history") {
      const row = page.getByRole("listitem").filter({ has: page.getByText(appointment.id, { exact: true }) });
      const date = await page.evaluate(({ date, locale }) => new Intl.DateTimeFormat(locale, {
        dateStyle: "medium", timeZone: "Africa/Cairo", calendar: "gregory",
      }).format(new Date(date + "T12:00:00Z")), { date: appointment.service_date, locale });
      const [detail] = await Promise.all([
        page.waitForResponse(reply => new URL(reply.url()).pathname === "/api/appointments/" + appointment.id && reply.request().method() === "GET"),
        row.getByRole("button", { name: h.openNamed.replace("{date}", date).replace("{number}", String(appointment.number)).replace("{id}", appointment.id), exact: true }).click(),
      ]);
      expect(detail.status()).toBe(200);
      const { data } = await detail.json() as Envelope<Appointment>;
      expect(data).toMatchObject({ id: appointment.id, booking_mode: appointment.booking_mode });
      for (const key of ["starts_at", "ends_at"] as const) {
        const instant = appointment[key];
        if (instant === null) expect(data[key]).toBeNull();
        else {
          expect(data[key]).toMatch(/(?:Z|[+-]\d{2}:\d{2})$/);
          expect(Date.parse(data[key]!)).toBe(Date.parse(instant));
        }
      }
    }
    const region = page.getByRole("region", { name: surface === "receipt" ? booking.snapshot : h.appointmentDetail, exact: true });
    console.log("US3_PHASE interval-display-checks");
    await expect(region).toBeVisible();
    if (surface === "history") await expect(region.getByText(appointment.id, { exact: true })).toBeVisible();
    for (const [label, instant] of [[h.starts, appointment.starts_at], [h.ends, appointment.ends_at]] as const) {
      const field = region.getByText(label, { exact: true });
      if (instant === null) {
        await expect(field).toHaveCount(0);
      } else {
        const expected = await page.evaluate(({ instant, locale }) => new Intl.DateTimeFormat(locale, {
          dateStyle: "medium", timeStyle: "short", timeZone: "Africa/Cairo", calendar: "gregory",
        }).format(new Date(instant)), { instant, locale });
        await expect(field.locator("xpath=following-sibling::dd")).toHaveText(expected);
      }
    }
    await captureNativeMatrix(page, ["r01", role, appointment.booking_mode, appointment.service_type, surface].join("-").toLowerCase().replaceAll("_", "-"));
  }
  await observeAwait("interval-display-restore-locale", () => switchLocale(page, "en"));
}

type SearchObservation = {
  request: Request; search: boolean; phase: "deselect" | "fill" | "submit";
  start: number; responseOrder: number; finish: number; failed: boolean; response?: Response;
};

function observeReceiptSearch(page: Page) {
  const observed = new Map<Request, SearchObservation>();
  let phase: SearchObservation["phase"] = "deselect";
  let count = 0, order = 0;
  const started = (incoming: Request) => {
    const url = new URL(incoming.url());
    if (url.origin !== origin || incoming.method() !== "GET" || !["/api/patients", "/api/session"].includes(url.pathname)) return;
    count++;
    const start = ++order;
    if (observed.size < 32) observed.set(incoming, { request: incoming, search: url.pathname === "/api/patients", phase, start, responseOrder: 0, finish: 0, failed: false });
  };
  const replied = (response: Response) => {
    const entry = observed.get(response.request());
    if (entry) { entry.response = response; entry.responseOrder = ++order; }
  };
  const finished = (incoming: Request) => {
    const entry = observed.get(incoming);
    if (entry) entry.finish = ++order;
  };
  const failed = (incoming: Request) => {
    const entry = observed.get(incoming);
    if (entry) { entry.failed = true; entry.finish = ++order; }
  };
  page.on("request", started); page.on("response", replied);
  page.on("requestfinished", finished); page.on("requestfailed", failed);
  return {
    mark(next: SearchObservation["phase"]) { phase = next; },
    stop() {
      page.off("request", started); page.off("response", replied);
      page.off("requestfinished", finished); page.off("requestfailed", failed);
    },
    snapshot() { return { count, entries: [...observed.values()] }; },
  };
}

async function reportSearchObservation(entry: SearchObservation, expected: Session, other: Patient, matched?: Response) {
  const query = new URL(entry.request.url()).searchParams;
  const http200 = entry.response?.status() === 200;
  const prefix = `US3_SEARCH_EVENT search=${entry.search} phase=${entry.phase} start=${entry.start} response=${entry.responseOrder} finish=${entry.finish} failed=${entry.failed} http200=${http200}`;
  if (entry.search) {
    const markerMatch = entry.request.headers()["x-carepulse-expected-session"] === expected.session_marker;
    const filters = `phoneMatch=${query.get("phone") === "01012345678"} nameEmpty=${!query.has("name")} activeMatch=${query.get("archived") === "false"} limitMatch=${query.get("limit") === "25"} cursorAbsent=${!query.has("cursor")} parameterCount=${[...query].length}`;
    console.log(`${prefix} ${filters} markerMatch=${markerMatch} matched=${entry.response !== undefined && entry.response === matched}`);
  } else console.log(prefix);
  if (!entry.response || !http200 || !entry.finish || entry.failed) return;
  try {
    if (entry.search) {
      const items = ((await entry.response.json()) as Envelope<{ items: { id: string; archived: boolean }[] }>).data.items;
      console.log(`US3_SEARCH_BODY start=${entry.start} items=${items.length} containsOther=${items.some(record => record.id === other.id)} archived=${items.filter(record => record.archived).length}`);
    } else {
      const actor = ((await entry.response.json()) as Envelope<Session>).data;
      console.log(`US3_SEARCH_SESSION start=${entry.start} actorMatch=${actor.id === expected.id} tenantMatch=${actor.organization_id === expected.organization_id} roleMatch=${actor.role === expected.role} markerMatch=${actor.session_marker === expected.session_marker} revisionMatch=${actor.revision === expected.revision} managerMatch=${actor.operational_manager === expected.operational_manager}`);
    }
  } catch { console.log(`US3_SEARCH_BODY_UNAVAILABLE start=${entry.start}`); }
}

async function reportReceiptSearchFailure(page: Page, observer: ReturnType<typeof observeReceiptSearch>, proof: { other: Patient; expected: Session; matched?: Response }) {
  observer.stop();
  const { count, entries } = observer.snapshot();
  console.log(`US3_SEARCH_TRACE count=${count} captured=${entries.length} truncated=${count > entries.length}`);
  for (const entry of entries) await reportSearchObservation(entry, proof.expected, proof.other, proof.matched);
  try {
    const empty = await page.evaluate(() => document.querySelector('section[aria-labelledby="chooser-title"] [role="status"]')?.textContent === "No patients match these filters.");
    console.log(`US3_SEARCH_CHOOSER empty=${empty}`);
  } catch { console.log("US3_SEARCH_CHOOSER_UNAVAILABLE"); }
  try {
    const witness = privateFixture(["observe-us3-patient-state", proof.expected.organization_id, proof.other.id, proof.expected.id, proof.expected.role]);
    if (!/^US3_POST_FAILURE_DB exists=[01] active=[01] phone=[01] family=\d+ actor=[01] enabled=[01]$/.test(witness)) throw new Error("Invalid diagnostic projection");
    console.log(witness);
  } catch { console.log("US3_POST_FAILURE_DB_UNAVAILABLE"); }
}

async function receiptContinuity(page: Page, original: Patient, receipt: Appointment, proof: { other: Patient; expected: Session }) {
  const { other, expected } = proof;
  const labels = displayMessages("en");
  for (const locale of ["ar", "en"] as const) {
    await observeAwait("receipt-continuity-locale", () => switchLocale(page, locale));
    const { booking } = displayMessages(locale);
    const confirmed = page.getByRole("region", { name: booking.confirmedSummary, exact: true });
    await expect(confirmed).toBeVisible();
    await expect(confirmed.getByRole("heading", { name: booking.booked, exact: true })).toHaveAccessibleDescription(new RegExp(original.id));
    await expect(page.getByRole("region", { name: booking.booked, exact: true })).toHaveCount(0);
  }
  const summary = page.getByRole("region", { name: labels.booking.confirmedSummary, exact: true });
  const snapshot = summary.getByRole("region", { name: labels.booking.snapshot, exact: true });
  const verifyReceipt = async () => {
    await expect(summary.getByText(original.name_parts.join(" "), { exact: true })).toBeVisible();
    await expect(summary.getByText(original.id, { exact: true })).toBeVisible();
    await expect(summary.getByRole("heading", { name: labels.booking.booked, exact: true })).toHaveAccessibleDescription(new RegExp(original.id));
    const formatted = await page.evaluate(({ receipt }) => ({
      date: new Intl.DateTimeFormat("en", { dateStyle: "medium", timeZone: "Africa/Cairo", calendar: "gregory" }).format(new Date(receipt.service_date + "T12:00:00Z")),
      net: new Intl.NumberFormat("en", { style: "currency", currency: "EGP", minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Number(receipt.net_egp)),
    }), { receipt });
    await expect(snapshot.getByText(labels.patientHistory.date, { exact: true }).locator("xpath=following-sibling::dd")).toHaveText(formatted.date);
    await expect(snapshot.getByText(labels.booking.net, { exact: true }).locator("xpath=following-sibling::dd")).toHaveText(formatted.net);
  };
  await observeAwait("receipt-continuity-before-change", verifyReceipt);
  await observeAwait("receipt-continuity-calendar-date", () => calendarDay(page, dayAfter(receipt.service_date, 1), "en"));
  const observer = observeReceiptSearch(page);
  let searchReply: Response | undefined;
  try {
    await observeAwait("receipt-continuity-change-patient", () => page.getByRole("button", { name: "Change patient", exact: true }).click());
    observer.mark("fill");
    await observeAwait("receipt-continuity-fill-search", () => page.getByLabel("Search by phone", { exact: true }).fill("01012345678"));
    observer.mark("submit");
    const [reply] = await Promise.all([
      observeAwait("receipt-continuity-search-response", () => page.waitForResponse(reply => {
        const url = new URL(reply.url());
        return url.pathname === "/api/patients" && url.searchParams.get("phone") === "01012345678" && reply.request().method() === "GET";
      })),
      observeAwait("receipt-continuity-submit-search", () => page.getByRole("button", { name: "Search", exact: true }).click()),
    ]);
    searchReply = reply;
    expect(searchReply.status()).toBe(200);
    const selectPatient = page.getByRole("button", { name: "Select patient " + other.name_parts.join(" ") + ", record " + other.id, exact: true });
    await observeAwait("receipt-continuity-select-patient", async () => {
      await expect(selectPatient).toBeVisible();
      await selectPatient.click();
    });
  } catch (error) {
    try { await reportReceiptSearchFailure(page, observer, { other, expected, matched: searchReply }); }
    catch { console.log("US3_SEARCH_TRACE_UNAVAILABLE"); }
    throw error;
  } finally { observer.stop(); }
  await observeAwait("receipt-continuity-after-change", verifyReceipt);
  await expect(confirm(page)).toHaveCount(0);
  await observeAwait("receipt-continuity-new-booking", () => summary.getByRole("button", { name: labels.booking.newBooking, exact: true }).click());
  await expect(summary).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "New booking", exact: true })).toBeFocused();
  await expect(page.getByRole("heading", { name: "Selected patient", exact: true })).toHaveCount(0);
  await expect(confirm(page)).toHaveCount(0);
}

async function lostReceiptRead(page: Page, body: object) {
  const detailPath = (url: URL) => /^\/api\/appointments\/[0-9a-f-]{36}$/.test(url.pathname) && !url.search;
  let lost = false;
  let mutations = 0;
  const countMutation = (request: import("@playwright/test").Request) => {
    if (new URL(request.url()).pathname === "/api/appointments" && request.method() === "POST") mutations++;
  };
  page.on("request", countMutation);
  await page.route(detailPath, async route => {
    if (lost || route.request().method() !== "GET") return route.continue();
    const response = await route.fetch();
    if (response.status() !== 200) return route.fulfill({ response });
    lost = true;
    await route.abort();
  });
  try {
    const response = await bookingReply(page, body, 201);
    await expect(page.getByRole("button", { name: "Reconcile booking", exact: true })).toBeVisible();
    expect(lost).toBe(true);
    const [refetched] = await Promise.all([
      page.waitForResponse(reply => detailPath(new URL(reply.url())) && reply.request().method() === "GET"),
      page.getByRole("button", { name: "Reconcile booking", exact: true }).click(),
    ]);
    await expect(page.getByRole("heading", { name: "Price at booking" })).toBeVisible();
    expect(mutations).toBe(1);
    expect((await refetched.request().headerValue("X-CarePulse-Expected-Session")) ===
      (await response.request().headerValue("X-CarePulse-Expected-Session"))).toBe(true);
    return [response, refetched] as const;
  } finally {
    page.off("request", countMutation);
    await page.unroute(detailPath);
  }
}

async function booked(page: Page, organization: string, body: object, service: string, loss: false | "post" | "detail" = false) {
  const loseResponse = loss === "post";
  let first: { body: string | null; key: string; marker: string; id: string } | undefined;
  let replayMatched = false;
  const routePath = origin + "/api/appointments";
  if (loseResponse) {
    await page.route(routePath, async route => {
      const original = route.request();
      if (original.method() !== "POST") return route.continue();
      const response = await observeAwait("booked-post-transport", () => route.fetch());
      const key = await original.headerValue("Idempotency-Key");
      const marker = await original.headerValue("X-CarePulse-Expected-Session");
      if (response.status() !== 201 || !key || !marker) {
        await observeAwait("booked-post-other-fulfill", () => route.fulfill({ response })); return;
      }
      expect(response.headers()["cache-control"]).toContain("no-store");
      const { data: receipt } = await observeAwait("booked-post-transport-json", () => response.json()) as Envelope<Appointment>;
      if (!first) {
        first = { body: original.postData(), key, marker, id: receipt.id };
        await observeAwait("booked-post-first-abort", () => route.abort());
      } else {
        replayMatched = first.body === original.postData() && first.key === key && first.marker === marker && first.id === receipt.id;
        await observeAwait("booked-post-replay-fulfill", () => route.fulfill({ response }));
      }
    });
    await observeAwait("booked-post-confirm", () => confirm(page).click());
    await observeAwait("booked-post-reconcile-visible", () => expect(page.getByRole("button", { name: "Reconcile booking", exact: true })).toBeVisible());
    await observeAwait("booked-post-exit-guards", () => bookingExitGuards(page));
  }
  const detail = () => page.waitForResponse(reply => {
    const url = new URL(reply.url());
    return /^\/api\/appointments\/[0-9a-f-]{36}$/.test(url.pathname) && !url.search && reply.request().method() === "GET";
  });
  const replay = async () => {
    const [response] = await Promise.all([
      observeAwait("booked-post-replay-response", () => page.waitForResponse(reply => new URL(reply.url()).pathname === "/api/appointments" && reply.request().method() === "POST")),
      observeAwait("booked-post-replay-click", () => page.getByRole("button", { name: "Reconcile booking", exact: true }).click()),
    ]);
    expect(response.status()).toBe(201);
    expect(response.request().postDataJSON()).toEqual(body);
    expect(replayMatched).toBe(true);
    return response;
  };
  const [response, refetched] = loss === "detail" ? await lostReceiptRead(page, body) :
    await Promise.all([loseResponse ? replay() : bookingReply(page, body, 201), observeAwait("booked-detail-response", detail)]);
  if (loseResponse) await observeAwait("booked-post-unroute", () => page.unroute(routePath));
  const { data: receipt } = await observeAwait("booked-receipt-json", () => response.json()) as Envelope<Appointment>;
  expect(receipt).not.toHaveProperty("patient_name");
  expect(new URL(refetched.url()).pathname).toBe("/api/appointments/" + receipt.id);
  expect(refetched.status()).toBe(200);
  const { data: current } = await observeAwait("booked-detail-json", () => refetched.json()) as Envelope<Appointment>;
  expect(current).not.toHaveProperty("patient_name");
  expect(current).toMatchObject({ id: receipt.id, status: "Booked", service_type: service, ...snapshot(receipt) });
  expect(current.decision_control).toBeUndefined();
  await observeAwait("booked-confirmed-text", () => expect(page.getByText("Appointment booked. No attendance is recorded by booking.", { exact: true })).toBeVisible());
  await observeAwait("booked-confirmed-focus", () => expect(page.getByRole("heading", { name: "Appointment booked. No attendance is recorded by booking.", exact: true })).toBeFocused());
  await observeAwait("booked-price-visible", () => expect(page.getByRole("heading", { name: "Price at booking" })).toBeVisible());
  const queue = await observeAwait("booked-queue-read", () => request<Queue>(page, "/api/queue?date=" + receipt.service_date + "&lane=MAIN"));
  expect(queue.data.entries.some(entry => entry.appointment_id === receipt.id)).toBe(false);
  console.log("US3_PHASE booked-fixture-begin");
  expect(privateFixture(["assert-booked-only", organization, receipt.id])).toBe("BOOKED_ONLY");
  console.log("US3_PHASE booked-fixture-complete");
  if (loss) {
    const current = (await observeAwait("booked-collection-read", () => request<{ items: Appointment[] }>(page, "/api/appointments?patient_id=" + receipt.patient_id + "&service_date=" + receipt.service_date))).data;
    expect(current.items.map(appointment => appointment.id)).toEqual([receipt.id]);
  }
  return receipt;
}

async function bookingExitGuards(page: Page) {
  const recovery = page.getByRole("region", { name: "Unresolved clinic request" });
  console.log("US3_PHASE booking-exit-guards-disabled-controls");
  await expect(recovery).toBeVisible();
  for (const name of ["Close booking", "Return to booking", "Change patient", "Refresh appointments", "Refresh slots", "Get price quote"]) {
    await expect(page.getByRole("button", { name, exact: true })).toBeDisabled();
  }
  await expect(page.getByText("Back to appointments", { exact: true })).toBeDisabled();
  await expect(page.getByLabel("Cairo service date", { exact: true })).toBeDisabled();
  for (const name of ["Status", "Lane", "Service type", "Discount"]) {
    await expect(page.getByRole("combobox", { name, exact: true })).toBeDisabled();
  }
  for (const slot of await slotRadios(page).all()) await expect(slot).toBeDisabled();
  await expect(page.getByRole("button", { name: "Book another appointment", exact: true })).toHaveCount(0);
  for (const name of ["CarePulse", "Workspace", "Patients", "Appointments", "Day reconciliation"]) {
    await observeAwait("booking-exit-guard-link-focus", () => page.getByRole("link", { name, exact: true }).focus());
    await observeAwait("booking-exit-guard-link-enter", () => page.keyboard.press("Enter"));
    await expect(page).toHaveURL(origin + "/appointments");
    await expect(recovery).toBeFocused();
  }
  await observeAwait("booking-exit-guard-locale-click", () => page.getByRole("button", { name: "العربية", exact: true }).click());
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(recovery).toBeFocused();
}

async function holdCommittedBooking(page: Page) {
  const routePath = origin + "/api/appointments";
  const held = Promise.withResolvers<{ id: string; key: string; body: string | null; marker: string }>();
  const release = Promise.withResolvers<void>();
  const delivered = Promise.withResolvers<void>();
  let first: { id: string; key: string; body: string | null; marker: string } | undefined;
  let replayMatched = false;
  await page.route(routePath, async route => {
    if (route.request().method() !== "POST") return route.continue();
    try {
      const response = await observeAwait("committed-booking-transport", () => route.fetch());
      const key = await route.request().headerValue("Idempotency-Key");
      const marker = await route.request().headerValue("X-CarePulse-Expected-Session");
      if (response.status() !== 201 || !key || !marker) throw new Error("Booking did not commit");
      const { data: receipt } = await response.json() as Envelope<Appointment>;
      const observed = { id: receipt.id, key, body: route.request().postData(), marker };
      if (first) {
        replayMatched = first.id === observed.id && first.key === observed.key && first.body === observed.body && first.marker === observed.marker;
        await route.fulfill({ response });
        return;
      }
      first = observed;
      held.resolve(observed);
      await release.promise;
      // Navigation or terminal invalidation may already have aborted the browser request.
      await route.fulfill({ response }).catch(() => {});
    } catch {
      held.reject(new Error("Controlled committed booking unavailable"));
      await route.abort().catch(() => {});
    } finally { delivered.resolve(); }
  });
  return {
    committed: held.promise,
    release: async () => { release.resolve(); await delivered.promise; },
    matched: () => replayMatched,
    dispose: async () => { release.resolve(); await page.unroute(routePath); },
  };
}

async function bookingAcrossHistory(page: Page, record: Patient, date: string, organization: string) {
  await page.goto("/");
  await page.getByRole("link", { name: "Open appointments", exact: true }).click();
  await selectBookingPatient(page, record);
  const slots = await selectDate(page, date);
  await chooseExact(page, slots, 3);
  await quote(page, "NEW_EXAMINATION");
  const gate = await holdCommittedBooking(page);
  try {
    await confirm(page).click();
    const committed = await observeAwait("history-booking-committed", () => gate.committed);
    await bookingExitGuards(page);
    const rowLink = page.getByRole("region", { name: "Daily appointments", exact: true }).getByRole("listitem").first().getByRole("link");
    await expect(rowLink).toHaveAttribute("aria-disabled", "true");
    await rowLink.focus();
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(origin + "/appointments");
    await page.goBack();
    await expect(page).toHaveURL(origin + "/");
    const recovery = page.getByRole("region", { name: "Unresolved clinic request" });
    await expect(recovery.getByRole("button", { name: "Check original request" })).toBeVisible();
    await page.getByRole("link", { name: "Open appointments", exact: true }).click();
    await expect(page).toHaveURL(origin + "/");
    await page.goForward();
    await expect(page).toHaveURL(origin + "/appointments");
    await observeAwait("history-booking-release", () => gate.release());
    await expect(page.getByRole("button", { name: "New booking", exact: true })).toBeDisabled();
    const check = recovery.getByRole("button", { name: "Check original request" });
    await check.focus();
    await page.keyboard.press("Enter");
    await expect(recovery.getByRole("heading", { name: "Price at booking" })).toBeVisible();
    expect(gate.matched()).toBe(true);
    await recovery.getByRole("button", { name: "Review complete — continue" }).click();
    await expect(recovery).toHaveCount(0);
    await expect(page.getByRole("button", { name: "New booking", exact: true })).toBeEnabled();
    await page.getByRole("link", { name: "Workspace", exact: true }).click();
    await expect(page).toHaveURL(origin + "/");
    const current = (await request<{ items: Appointment[] }>(page, "/api/appointments?patient_id=" + record.id + "&service_date=" + date)).data;
    expect(current.items.map(appointment => appointment.id)).toEqual([committed.id]);
    expect(privateFixture(["assert-booked-only", organization, committed.id])).toBe("BOOKED_ONLY");
  } finally { await observeAwait("history-booking-dispose", () => gate.dispose()); }
}

async function conflict(page: Page, record: Patient, date: string, body: object) {
  await bookingReply(page, body, 409);
  await expect(page.getByText("Booking not confirmed. Refresh current facts, reselect the slot and request a new quote.", { exact: true })).toBeVisible();
  await expect(page.locator('input[name="booking-slot"]:checked')).toHaveCount(0);
  await expect(confirm(page)).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Review booking details" })).toHaveCount(0);
  const { data } = await request<{ items: Appointment[] }>(page, "/api/appointments?patient_id=" + record.id + "&service_date=" + date);
  expect(data.items).toEqual([]);
}

async function replacementDuringRecovery(page: Page, record: Patient, date: string, password: string) {
  await choosePatient(page, record);
  const slots = await selectDate(page, date);
  await chooseExact(page, slots, 0);
  await quote(page, "NEW_EXAMINATION");
  const original = (await request<Session>(page, "/api/session")).data;
  const path = origin + "/api/appointments";
  let committed: { id: string; key: string; body: string | null } | undefined;
  await page.route(path, async route => {
    if (route.request().method() !== "POST") return route.continue();
    const response = await route.fetch();
    const key = await route.request().headerValue("Idempotency-Key");
    const marker = await route.request().headerValue("X-CarePulse-Expected-Session");
    if (response.status() !== 201 || !key || marker !== original.session_marker) { await route.fulfill({ response }); return; }
    const { data: receipt } = await response.json() as Envelope<Appointment>;
    committed = { id: receipt.id, key, body: route.request().postData() };
    await route.abort();
  });
  try {
    await confirm(page).click();
    await expect(page.getByRole("button", { name: "Reconcile booking", exact: true })).toBeVisible();
  } finally { await observeAwait("replacement-booking-unroute", () => page.unroute(path)); }
  if (!committed) throw new Error("Original booking receipt unavailable");
  if (privateFixture(["clear-source"]) !== "SOURCE_RESET") throw new Error("Synthetic source isolation unavailable");
  const gate = await holdMutationDispatch(page, "/api/appointments");
  try {
    const currentFacts = observeAwait("replacement-facts-response", () => page.waitForResponse(reply => new URL(reply.url()).pathname === "/api/appointments" &&
      reply.request().method() === "GET" && new URL(reply.url()).searchParams.get("patient_id") === record.id));
    await page.getByRole("button", { name: "Reconcile booking", exact: true }).click();
    const facts = await currentFacts;
    expect(facts.status()).toBe(200);
    expect((await facts.request().headerValue("X-CarePulse-Expected-Session")) === original.session_marker).toBe(true);
    await observeAwait("replacement-dispatch-held", () => gate.wait());
    await request(page, "/api/auth/login", "POST", { email: receptionEmail, password });
    const replacement = (await request<Session>(page, "/api/session")).data;
    expect(replacement.id === original.id && replacement.organization_id === original.organization_id &&
      replacement.revision === original.revision && replacement.session_marker !== original.session_marker).toBe(true);
    const denial = observeAwait("replacement-denial-response", () => page.waitForResponse(reply => new URL(reply.url()).pathname === "/api/appointments" && reply.request().method() === "POST"));
    await observeAwait("replacement-dispatch-release", () => gate.release());
    const response = await denial;
    expect(response.status()).toBe(401);
    const replay = response.request();
    expect((await replay.headerValue("X-CarePulse-Expected-Session")) === original.session_marker &&
      (await replay.headerValue("Idempotency-Key")) === committed.key && replay.postData() === committed.body).toBe(true);
    await expect(page.getByRole("heading", { name: "Sign in to your clinic" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Price at booking" })).toHaveCount(0);
    await page.goto("/appointments");
    await expect(page.getByRole("region", { name: "Unresolved clinic request" })).toHaveCount(0);
    const current = (await request<{ items: Appointment[] }>(page, "/api/appointments?patient_id=" + record.id + "&service_date=" + date)).data;
    expect(current.items.map(appointment => appointment.id)).toEqual([committed.id]);
  } finally { await observeAwait("replacement-final-release", () => gate.release()).catch(() => {}); }
}

async function lateBookingAfterReplacement(page: Page, record: Patient, date: string, password: string) {
  await choosePatient(page, record);
  const slots = await selectDate(page, date);
  await chooseExact(page, slots, 0);
  await quote(page, "NEW_EXAMINATION");
  const original = (await request<Session>(page, "/api/session")).data;
  const gate = await holdCommittedBooking(page);
  try {
    await confirm(page).click();
    const committed = await observeAwait("late-booking-committed", () => gate.committed);
    expect(committed.marker === original.session_marker).toBe(true);
    if (privateFixture(["clear-source"]) !== "SOURCE_RESET") throw new Error("Synthetic source isolation unavailable");
    await request(page, "/api/auth/login", "POST", { email: receptionEmail, password });
    const replacement = (await request<Session>(page, "/api/session")).data;
    expect(replacement.id === original.id && replacement.organization_id === original.organization_id &&
      replacement.revision === original.revision && replacement.session_marker !== original.session_marker).toBe(true);
    await observeAwait("late-booking-release", () => gate.release());
    await expect(page.getByRole("heading", { name: "Sign in to your clinic" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Price at booking" })).toHaveCount(0);
    await expect(page.getByRole("region", { name: "Unresolved clinic request" })).toHaveCount(0);
    await expect(page.getByRole("heading", { name: "Selected patient" })).toHaveCount(0);
    expect(await page.evaluate(() => !document.activeElement?.closest("#clinic-content"))).toBe(true);
    await page.goto("/appointments");
    await expect(page.getByRole("button", { name: "New booking", exact: true })).toBeEnabled();
    await expect(page.getByRole("heading", { name: "Price at booking" })).toHaveCount(0);
    await expect(page.getByRole("region", { name: "Unresolved clinic request" })).toHaveCount(0);
    const current = (await request<{ items: Appointment[] }>(page, "/api/appointments?patient_id=" + record.id + "&service_date=" + date)).data;
    expect(current.items.map(appointment => appointment.id)).toEqual([committed.id]);
  } finally { await observeAwait("late-booking-dispose", () => gate.dispose()); }
}

async function qualification(page: Page, source: Source, date: string) {
  return (await request<{ followup_qualification: Qualification }>(page,
    "/api/appointments/" + source.appointment.id + "?intended_service_date=" + date)).data.followup_qualification;
}

async function chooseSource(page: Page, source: Source, date: string, eligible: boolean) {
  const labels = displayMessages(await page.locator("html").getAttribute("lang") === "ar" ? "ar" : "en").booking;
  await page.getByRole("combobox", { name: labels.service, exact: true }).selectOption("FOLLOW_UP");
  const [response] = await Promise.all([
    page.waitForResponse(reply => {
      const url = new URL(reply.url());
      return url.pathname === "/api/appointments/" + source.appointment.id && url.searchParams.get("intended_service_date") === date;
    }),
    page.getByRole("combobox", { name: labels.sourceSelect, exact: true }).selectOption(source.appointment.id),
  ]);
  expect(response.status()).toBe(200);
  const { data } = await response.json() as Envelope<{ followup_qualification: Qualification }>;
  expect(data.followup_qualification).toMatchObject({ preferential_available: eligible, source_visit_id: source.visitId });
  await expect(page.getByText(eligible ? labels.sourceEligible : labels.sourceIneligible, { exact: true })).toBeVisible();
  return data.followup_qualification;
}

function followupTerms(base: object, source: Qualification) {
  return { ...base, requested_service_type: "FOLLOW_UP", source_visit_id: source.source_visit_id,
    expected_followup_revision: source.followup_revision, expected_source_decision_revision: source.source_decision_revision,
    expected_visit_revision: source.visit_revision };
}

async function followupPrerequisites(page: Page, proof: { record: Patient; source: Source; day7: string; day8: string; role: "owner" | "receptionist" }) {
  const before = await qualification(page, proof.source, proof.day8);
  let writes = 0;
  const countWrite = (incoming: Request) => {
    if (new URL(incoming.url()).pathname.startsWith("/api/") && incoming.method() !== "GET") writes++;
  };
  page.on("request", countWrite);
  try {
    for (const locale of ["en", "ar"] as const) {
      // The two independently accepted Owner EN cells retain their native provenance.
      if (proof.role !== "owner" || locale !== "en") {
        await prepareFollowup(page, proof, proof.day7, locale);
        const qualified = await chooseSource(page, proof.source, proof.day7, true);
        expect(qualified.source_visit_id === proof.source.visitId).toBe(true);
        const current = await quote(page, "FOLLOW_UP");
        const labels = displayMessages(locale).booking;
        await expect(page.getByRole("button", { name: labels.submit, exact: true })).toBeEnabled();
        await captureNativeMatrix(page, "r15-qualified-" + proof.role);
        expect(current.net_egp).toBe("40.00");

        await prepareFollowup(page, proof, proof.day8, locale);
        const outside = await chooseSource(page, proof.source, proof.day8, false);
        expect(outside.decision_control.kind).toBe("NO_DECISION");
        await page.getByRole("radio", { name: labels.newDate, exact: true }).check();
        const field = page.getByRole("textbox", { name: labels[proof.role === "owner" ? "exceptionReason" : "exceptionReasonOptional"], exact: true });
        await expect(field).toHaveValue("");
        if (proof.role === "owner") await expect(field).toHaveAttribute("required", "");
        else await expect(field).not.toHaveAttribute("required");
        await quote(page, "FOLLOW_UP");
        const submit = page.getByRole("button", { name: labels.submit, exact: true });
        if (proof.role === "owner") {
          await expect(field).toHaveAttribute("aria-invalid", "true");
          await expect(field).toHaveAccessibleDescription(labels.confirmNeedsReason);
          await expect(submit).toBeDisabled();
          await field.focus();
          await expect(field).toBeFocused();
          await captureNativeMatrix(page, "r10-empty-reason-" + proof.role);
          await field.fill(reason);
        }
        await expect(submit).toBeEnabled();
        await captureNativeMatrix(page, "r10-ready-" + proof.role);
      }

      await prepareFollowup(page, proof, proof.day8, locale);
      await chooseSource(page, proof.source, proof.day8, false);
      const labels = displayMessages(locale).booking;
      await page.getByRole("radio", { name: labels.fallback, exact: true }).check();
      await quote(page, "NEW_EXAMINATION");
      const submit = page.getByRole("button", { name: labels.submit, exact: true });
      await expect(submit).toBeDisabled();
      await expect(submit).toHaveAccessibleDescription(labels.confirmNeedsFallback);
      const acknowledgment = page.getByRole("checkbox", { name: labels.fallbackAck, exact: true });
      await acknowledgment.focus();
      await page.keyboard.press("Space");
      await expect(acknowledgment).toBeChecked();
      await expect(submit).toBeEnabled();
      await captureNativeMatrix(page, "r15-fallback-" + proof.role);
    }
    expect(JSON.stringify(await qualification(page, proof.source, proof.day8)) === JSON.stringify(before)).toBe(true);
    for (const day of [proof.day7, proof.day8]) {
      const listed = await request<{ items: Appointment[] }>(page, "/api/appointments?patient_id=" + proof.record.id + "&service_date=" + day);
      expect(listed.data.items.length).toBe(0);
    }
    expect(writes).toBe(0);
  } finally {
    page.off("request", countWrite);
    await switchLocale(page, "en");
  }
}

async function prepareFollowup(page: Page, proof: { record: Patient }, date: string, locale: "en" | "ar") {
  await switchLocale(page, "en");
  await choosePatient(page, proof.record);
  await selectDate(page, date);
  await slotRegion(page).getByRole("radio", { name: "Open day · no fixed time" }).check();
  await switchLocale(page, locale);
}

async function timedGeometry(page: Page, proof: { record: Patient; date: string; role: string }) {
  await switchLocale(page, "en");
  await choosePatient(page, proof.record);
  const slots = await selectDate(page, proof.date);
  expect(slots.booking_mode).toBe("EXACT_TIME");
  expect(slots.candidates.some(candidate => candidate.available)).toBe(true);
  for (const locale of ["en", "ar"] as const) {
    await switchLocale(page, locale);
    const listed = await calendarDay(page, proof.date, locale);
    expect(listed.items.some(appointment => appointment.booking_mode === "EXACT_TIME")).toBe(true);
    await calendarRows(page, listed, locale);
    await expect(page.locator('input[name="booking-slot"]')).toHaveCount(slots.candidates.length);
    await captureNativeMatrix(page, "r18-timed-" + proof.role);
  }
  await switchLocale(page, "en");
}

async function browseWithBookingDraft(page: Page, date: string, record: Patient, source: Source) {
  const calendar = page.getByRole("region", { name: "Daily appointments", exact: true });
  const filters = calendar.getByRole("combobox");
  await expect(filters).toHaveCount(2);
  const patientFilter = calendar.getByRole("checkbox");
  const readback = page.getByRole("region", { name: "Review booking details" });
  await expect(calendar.getByRole("status")).toHaveText(/^(Appointments on this page: \d+|No appointments match this date and filters\.)$/);
  // R16: browsing calendar rows must not discard a prepared follow-up booking.
  for (const [stage, key, value, change] of [
    ["status-apply", "status", "Booked", () => filters.nth(0).selectOption("Booked")],
    ["lane-apply", "lane", "MAIN", () => filters.nth(1).selectOption("MAIN")],
    ["patient-apply", "patient_id", record.id, () => patientFilter.check()],
    ["patient-clear", "patient_id", null, () => patientFilter.uncheck()],
    ["lane-clear", "lane", null, () => filters.nth(1).selectOption("")],
    ["status-clear", "status", null, () => filters.nth(0).selectOption("")],
  ] as const) {
    const [reply] = await Promise.all([
      observeAwait("r16-" + stage + "-response", () => calendarResponse(page, date)),
      observeAwait<unknown>("r16-" + stage + "-action", change),
    ]);
    expect(reply.status()).toBe(200);
    expect(new URL(reply.url()).searchParams.get(key)).toBe(value);
    const { data: listed } = await reply.json() as Envelope<CalendarPage>;
    await expect(calendar.getByRole("status")).toHaveText(listed.items.length
      ? "Appointments on this page: " + listed.items.length : "No appointments match this date and filters.");
    await expect(slotRadios(page).nth(0)).toBeChecked();
    await expect(page.getByRole("combobox", { name: "Service type", exact: true })).toHaveValue("FOLLOW_UP");
    await expect(page.getByRole("combobox", { name: "Select completed examination", exact: true })).toHaveValue(source.appointment.id);
    await expect(readback).toBeVisible();
    await expect(confirm(page)).toBeEnabled();
    console.log("US3_PHASE r16-" + stage + "-verified");
  }
}

test("calendar booking confirms server slots, frozen terms and explicit follow-up fallback after conflicts", async ({ browser }) => {
  test.setTimeout(180_000);
  disposableProject();
  const file = process.env.CP_WAVE5_US3_INVITE_LINK_FILE;
  if (!file) throw new Error("Missing private U-03 Owner invitation");
  const password = "Synthetic!" + randomBytes(24).toString("base64url");
  const ownerContext = await observeAwait("owner-context", () => browser.newContext({ baseURL: origin, locale: "en-US" }));
  const receptionContext = await observeAwait("reception-context", () => browser.newContext({ baseURL: origin, locale: "en-US" }));
  try {
    const owner = await observeAwait("owner-page", () => ownerContext.newPage());
    const reception = await observeAwait("reception-page", () => receptionContext.newPage());
    await observeAwait("owner-activation", () => activate(owner, readFileSync(file, "utf8").trim(), ownerEmail, password));
    const session = (await request<Session>(owner, "/api/session")).data;
    expect(session.role).toBe("DOCTOR_OWNER");
    const receptionSession = await observeAwait("receptionist-invitation", () => inviteReceptionist(owner, reception, session.organization_id, password));
    console.log("US3_PHASE fixture-setup");
    const configured = await pricing(owner, "100.00", true);
    const ordinary = await patient(owner, "Ordinary");
    const preferential = await patient(owner, "Preferential");
    const fallback = await patient(owner, "Fallback");
    const source = await completedSource(owner, preferential, configured.revision);
    const otherSource = await completedSource(owner, fallback, configured.revision);
    const historyPatient = await patient(owner, "History");
    const completion = (await qualification(owner, source, source.appointment.service_date)).decision_control.completion_local_date;
    const day7 = dayAfter(completion, 7);
    const day8 = dayAfter(completion, 8);
    const openDate = dayAfter(completion, 2);
    const holiday = dayAfter(completion, 3);
    expect((await qualification(owner, source, completion)).preferential_available).toBe(true);
    expect((await qualification(owner, source, day7)).preferential_available).toBe(true);
    expect((await qualification(owner, source, day8)).preferential_available).toBe(false);

    console.log("US3_PHASE open-booking");
    await schedule(owner, "OPEN", holiday);
    for (const [page, role] of [[owner, "owner"], [reception, "receptionist"]] as const) {
      await observeAwait("followup-prerequisites-" + role, () => followupPrerequisites(page, { record: preferential, source, day7, day8, role }));
    }
    const originalViewport = reception.viewportSize()!;
    await reception.setViewportSize({ width: 390, height: 844 });
    await choosePatient(reception, ordinary);
    await bookingReachability(reception, ordinary);
    await reception.setViewportSize({ width: 1440, height: 900 });
    const calendarBounds = (await reception.getByRole("region", { name: "Daily appointments", exact: true }).boundingBox())!;
    const bookingBounds = (await reception.getByRole("region", { name: "New booking", exact: true }).boundingBox())!;
    expect(calendarBounds.x + calendarBounds.width).toBeLessThan(bookingBounds.x);
    expect(calendarBounds.y).toBe(bookingBounds.y);
    await expect(reception.getByRole("button", { name: "Back to appointments", exact: true })).toHaveCount(0);
    await reception.setViewportSize(originalViewport);
    const openSlots = await selectDate(reception, openDate);
    expect(openSlots).toMatchObject({ booking_mode: "OPEN", open_eligible: true, candidates: [] });
    await expect(slotRadios(reception)).toHaveCount(1);
    await slotRegion(reception).getByRole("radio", { name: "Open day · no fixed time" }).check();
    const openQuote = await quote(reception, "NEW_EXAMINATION");
    await observeAwait("open-readback", () => commitmentReadback(reception, { record: ordinary, date: openDate, quote: openQuote, service: "NEW_EXAMINATION" }));
    // Explicit calendar refresh still invalidates the selected slot and its quote.
    const [refreshedSlots] = await Promise.all([
      observeAwait("r16-refresh-slots-response", () => reception.waitForResponse(reply => {
        const url = new URL(reply.url());
        return url.pathname === "/api/slots" && url.searchParams.get("service_date") === openDate && reply.request().method() === "GET";
      })),
      observeAwait("r16-calendar-refresh", () => calendarDay(reception, openDate, "en")),
    ]);
    expect(refreshedSlots.status()).toBe(200);
    await expect(slotRegion(reception).getByText("Booking mode:", { exact: false })).toBeVisible();
    await expect(slotRadios(reception).first()).not.toBeChecked();
    await expect(confirm(reception)).toHaveCount(0);
    await expect(reception.getByRole("region", { name: "Review booking details" })).toHaveCount(0);
    await slotRegion(reception).getByRole("radio", { name: "Open day · no fixed time" }).check();
    expect(await quote(reception, "NEW_EXAMINATION")).toEqual(openQuote);
    console.log("US3_PHASE open-confirmation");
    const openReceipt = await observeAwait("open-booked-post", () => booked(reception, session.organization_id, terms(ordinary, openDate, openSlots, openQuote), "NEW_EXAMINATION", "post"));
    expect(openReceipt).toMatchObject({ booking_mode: "OPEN", starts_at: null, ends_at: null, base_egp: "100.00", net_egp: "100.00" });
    await expect(reception.getByRole("region", { name: "Price at booking" }).getByText("Starts (Cairo time)", { exact: true })).toHaveCount(0);
    await observeAwait("open-interval-display", () => intervalDisplay(reception, openReceipt, "receipt"));
    await observeAwait("open-receipt-continuity", () => receiptContinuity(reception, ordinary, openReceipt, { other: preferential, expected: receptionSession }));
    await choosePatient(owner, ordinary);
    const ownerOpenDate = dayAfter(completion, 6);
    const ownerOpenSlots = await selectDate(owner, ownerOpenDate);
    await slotRegion(owner).getByRole("radio", { name: "Open day · no fixed time" }).check();
    const ownerOpenQuote = await quote(owner, "NEW_EXAMINATION");
    const ownerOpenReceipt = await booked(owner, session.organization_id, terms(ordinary, ownerOpenDate, ownerOpenSlots, ownerOpenQuote), "NEW_EXAMINATION");
    await intervalDisplay(owner, ownerOpenReceipt, "receipt");
    await observeAwait("open-close-narrow-viewport", () => reception.setViewportSize({ width: 390, height: 844 }));
    await observeAwait("open-close-booking-click", () => reception.getByRole("button", { name: "Close booking", exact: true }).click());
    await expect(reception.getByRole("region", { name: "New booking", exact: true })).toHaveCount(0);
    await expect(reception.getByRole("button", { name: "New booking", exact: true })).toBeFocused();
    await expect(reception.getByRole("button", { name: "New booking", exact: true })).toBeInViewport({ ratio: 1 });
    await observeAwait("open-close-restore-viewport", () => reception.setViewportSize(originalViewport));
    await observeAwait("calendar-identity-proof", () => calendarIdentityProof(owner, reception, ordinary, { date: openDate, slots: openSlots, quote: openQuote }));

    console.log("US3_PHASE exact-booking");
    await schedule(owner, "EXACT_TIME", holiday);
    await choosePatient(reception, preferential);
    let slots = await selectDate(reception, day7);
    expect(slots.candidates).toHaveLength(5);
    await chooseExact(reception, slots, 0);
    const closed = await selectDate(reception, holiday);
    expect(closed.candidates).toEqual([]);
    await expect(slotRadios(reception)).toHaveCount(0);
    slots = await selectDate(reception, day7);
    let candidate = await chooseExact(reception, slots, 0);
    let evidence = await chooseSource(reception, source, day7, true);
    let current = await quote(reception, "FOLLOW_UP");
    await observeAwait("r16-browse-draft", () => browseWithBookingDraft(reception, day7, preferential, source));
    await commitmentReadback(reception, { record: preferential, date: day7, quote: current, service: "FOLLOW_UP", candidate });
    await chooseExact(reception, slots, 1);
    await expect(reception.getByRole("region", { name: "Review booking details" })).toHaveCount(0);
    await expect(confirm(reception)).toBeDisabled();
    candidate = await chooseExact(reception, slots, 0);
    current = await quote(reception, "FOLLOW_UP");
    // Change the real policy after quote but before the browser command.
    console.log("US3_PHASE price-conflict");
    await pricing(owner, "120.00");
    await conflict(reception, preferential, day7, followupTerms(terms(preferential, day7, slots, current, candidate), evidence));
    slots = await selectDate(reception, day7);
    candidate = await chooseExact(reception, slots, 0);
    evidence = await chooseSource(reception, source, day7, true);
    current = await quote(reception, "FOLLOW_UP");

    // Another authorized actor takes the exact offered interval; no simulated response.
    console.log("US3_PHASE slot-conflict");
    await choosePatient(owner, ordinary);
    const ownerSlots = await selectDate(owner, day7);
    const ownerCandidate = await chooseExact(owner, ownerSlots, 0);
    expect(ownerCandidate).toMatchObject({ starts_at: candidate.starts_at, ends_at: candidate.ends_at });
    const competingQuote = await quote(owner, "NEW_EXAMINATION");
    await commitmentReadback(owner, { record: ordinary, date: day7, quote: competingQuote, service: "NEW_EXAMINATION", candidate: ownerCandidate });
    const ownerReceipt = await booked(owner, session.organization_id, terms(ordinary, day7, ownerSlots, competingQuote, ownerCandidate), "NEW_EXAMINATION", "detail");
    await intervalDisplay(owner, ownerReceipt, "receipt");
    await receiptContinuity(owner, ordinary, ownerReceipt, { other: preferential, expected: session });
    await conflict(reception, preferential, day7, followupTerms(terms(preferential, day7, slots, current, candidate), evidence));
    slots = await selectDate(reception, day7);
    expect(slots.candidates[0].available).toBe(false);
    candidate = await chooseExact(reception, slots, 1);
    evidence = await chooseSource(reception, source, day7, true);
    current = await quote(reception, "FOLLOW_UP");
    await commitmentReadback(reception, { record: preferential, date: day7, quote: current, service: "FOLLOW_UP", candidate });
    const exactReceipt = await booked(reception, session.organization_id,
      followupTerms(terms(preferential, day7, slots, current, candidate), evidence), "FOLLOW_UP");
    expect(exactReceipt).toMatchObject({ booking_mode: "EXACT_TIME", base_egp: "40.00", net_egp: "40.00", creation_standard_base_egp: "120.00" });
    expect(Date.parse(exactReceipt.starts_at!)).toBe(Date.parse(candidate.starts_at));
    expect(Date.parse(exactReceipt.ends_at!)).toBe(Date.parse(candidate.ends_at));
    await intervalDisplay(reception, exactReceipt, "receipt");

    console.log("US3_PHASE source-conflict-fallback");
    await choosePatient(reception, fallback);
    slots = await selectDate(reception, day7);
    candidate = await chooseExact(reception, slots, 2);
    evidence = await chooseSource(reception, otherSource, day7, true);
    current = await quote(reception, "FOLLOW_UP");
    await request(owner, "/api/visits/" + otherSource.visitId, "PATCH", {
      followup_decision: { kind: "OPTED_OUT", reason }, expected_visit_revision: evidence.visit_revision,
      expected_source_decision_revision: evidence.source_decision_revision, expected_followup_revision: evidence.followup_revision,
    });
    await conflict(reception, fallback, day7, followupTerms(terms(fallback, day7, slots, current, candidate), evidence));
    slots = await selectDate(reception, day7);
    candidate = await chooseExact(reception, slots, 2);
    evidence = await chooseSource(reception, otherSource, day7, false);
    expect(evidence.decision_control).toMatchObject({ kind: "OPTED_OUT", actor_role: "DOCTOR_OWNER" });
    await expect(reception.getByRole("radio", { name: "Request follow-up on this date as an exception" })).toHaveCount(0);
    await expect(quoteButton(reception)).toBeDisabled();
    await expect(quoteButton(reception)).toHaveAccessibleDescription(displayMessages("en").booking.quoteNeedsChoice);
    await reception.getByRole("radio", { name: "Book a new examination instead" }).check();
    await reception.getByRole("combobox", { name: "Discount", exact: true }).selectOption("PERCENT");
    const discountValue = reception.getByRole("textbox", { name: "Discount value (%)", exact: true });
    const discountReason = reception.getByRole("textbox", { name: "Discount reason", exact: true });
    await discountValue.fill("100.00000000000000000001");
    await expect(discountValue).toHaveAttribute("aria-invalid", "true");
    await expect(discountValue).toHaveAccessibleDescription(displayMessages("en").booking.discountPercentFormat);
    await expect(quoteButton(reception)).toHaveAccessibleDescription(displayMessages("en").booking.quoteNeedsDiscount);
    await expect(quoteButton(reception)).toBeDisabled();
    await discountValue.fill("25");
    await expect(discountReason).toHaveAttribute("aria-invalid", "true");
    await expect(discountReason).toHaveAccessibleDescription(displayMessages("en").booking.discountReasonRequired);
    await expect(quoteButton(reception)).toBeDisabled();
    await discountReason.fill(reason);
    current = await quote(reception, "NEW_EXAMINATION", "PERCENT", "25");
    await commitmentReadback(reception, { record: fallback, date: day7, quote: current, service: "NEW_EXAMINATION", candidate });
    await expect(confirm(reception)).toBeDisabled();
    await expect(confirm(reception)).toHaveAccessibleDescription(displayMessages("en").booking.confirmNeedsFallback);
    await reception.getByRole("checkbox", { name: "I confirm the new examination and the selected discount again." }).check();
    await reception.getByRole("textbox", { name: "Discount value (%)", exact: true }).fill("20");
    await expect(reception.getByRole("region", { name: "Review booking details" })).toHaveCount(0);
    await expect(confirm(reception)).toBeDisabled();
    await expect(reception.getByRole("checkbox", { name: "I confirm the new examination and the selected discount again." })).not.toBeChecked();
    await reception.getByRole("textbox", { name: "Discount value (%)", exact: true }).fill("25");
    current = await quote(reception, "NEW_EXAMINATION", "PERCENT", "25");
    await expect(confirm(reception)).toBeDisabled();
    await reception.getByRole("checkbox", { name: "I confirm the new examination and the selected discount again." }).check();
    const fallbackReceipt = await booked(reception, session.organization_id, {
      ...followupTerms(terms(fallback, day7, slots, current, candidate), evidence),
      discount: { discount_type: "PERCENT", discount_value: "25", discount_reason: reason },
      fallback_acknowledgment: { service_type: "NEW_EXAMINATION", discount_reaffirmed: true },
    }, "NEW_EXAMINATION");
    expect(fallbackReceipt).toMatchObject({ base_egp: "120.00", net_egp: "90.00", discount_type: "PERCENT", discount_value: "25" });
    await expect(reception.getByRole("region", { name: "Price at booking" }).getByText("25%", { exact: true })).toBeVisible();
    console.log("US3_PHASE frozen-price-history");
    await pricing(owner, "150.00");
    for (const receipt of [openReceipt, exactReceipt, fallbackReceipt]) {
      const current = (await request<Appointment>(owner, "/api/appointments/" + receipt.id)).data;
      expect(snapshot(current)).toEqual(snapshot(receipt));
      expect(current.status).toBe("Booked");
    }
    // R01: actual booked detail DTOs must render without losing the explicit offset or inventing an Open time.
    for (const page of [owner, reception]) {
      for (const receipt of [ownerReceipt, openReceipt, exactReceipt]) {
        await page.goto("/patients/" + receipt.patient_id);
        await intervalDisplay(page, receipt, "history");
      }
    }
    for (const [page, role] of [[owner, "owner"], [reception, "receptionist"]] as const) {
      await timedGeometry(page, { record: ordinary, date: day7, role });
    }
    await observeAwait("booking-history-recovery", () => bookingAcrossHistory(reception, historyPatient, day7, session.organization_id));
    await observeAwait("replacement-during-recovery", () => replacementDuringRecovery(reception, ordinary, dayAfter(completion, 4), password));
    await observeAwait("late-booking-replacement", () => lateBookingAfterReplacement(reception, ordinary, dayAfter(completion, 5), password));
    console.log("US3_PHASE body-complete");
  } finally {
    await Promise.all([
      observeAwait("owner-context-cleanup", () => ownerContext.close()),
      observeAwait("reception-context-cleanup", () => receptionContext.close()),
    ]);
  }
});
