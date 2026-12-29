import { execFileSync } from "node:child_process";
import { randomBytes, randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Locator, type Page } from "@playwright/test";
import { captureNativeMatrix, type ReviewWitness } from "./native-evidence";

const origin = "http://127.0.0.1:3000";
const repository = resolve(__dirname, "../..");
const ownerEmail = "wave5-us4-owner@example.invalid";
const receptionEmail = "wave5-us4-receptionist@example.invalid";
const reason = "Synthetic U-04 acceptance";
const none = { discount_type: "NONE", discount_value: "0.00", discount_reason: null };
const presenceLabel = "I confirm the patient is physically present now.";

async function observeAwait<T>(stage: string, run: () => Promise<T>): Promise<T> {
  const started = performance.now();
  console.log("US4_AWAIT begin " + stage);
  try {
    const completed = await run();
    console.log("US4_AWAIT end " + stage + " ms=" + Math.round(performance.now() - started));
    return completed;
  } catch (error) {
    console.log("US4_AWAIT reject " + stage + " ms=" + Math.round(performance.now() - started));
    throw error;
  }
}

type Envelope<T> = { data: T; revision: number };
type Patient = { id: string; name_parts: string[] };
type Session = { id: string; organization_id: string; role: string; operational_manager: boolean; revision: number; session_marker: string };
type Quote = { base_egp: string; net_egp: string; price_revision: number; followup_revision?: number; classification?: string };
type Slots = { booking_mode: string; open_eligible: boolean; candidates: unknown[]; schedule_revision: number; capacity_revision?: number };
type FollowupControl = {
  claim_revision: number; authorization_revision: number; source_decision_revision: number;
  visit_revision: number; followup_revision: number; approved_deadline: string | null;
  current_extension: { event_id: string; extended_deadline: string } | null;
};
type Appointment = {
  id: string; patient_id: string; service_date: string; status: string; service_type: string;
  classification: string; lane: string; number: number; revision: number;
  base_egp: string; net_egp: string; is_free: boolean;
  followup_control?: FollowupControl | null;
  followup_qualification?: {
    source_visit_id: string; source_decision_revision: number; visit_revision: number;
    followup_revision: number; price_quote: Quote;
  };
};
type Source = { appointment: Appointment; visitId: string };
type Queue = { control_revision: number; capacity_policy_version: number; entries: {
  appointment_id: string; appointment_revision: number; queue_entry_revision: number;
}[] };

function disposableProject() {
  const project = process.env.CP_CI_PROJECT ?? "";
  if (process.env.CI !== "true" || !/^carepulse-ci-[0-9]+-[0-9]+$/.test(project) ||
      process.env.COMPOSE_PROJECT_NAME !== project) throw new Error("U-04 requires disposable Compose CI");
  return project;
}

function compose(profile: "test" | "sender", args: string[]) {
  try {
    return execFileSync("docker", ["compose", "-p", disposableProject(), "--profile", profile, "run", "--rm", "--no-deps", "-T", ...args], {
      cwd: repository, encoding: "utf8", timeout: 30_000, maxBuffer: 64 * 1024, stdio: ["ignore", "pipe", "pipe"],
    }).trim();
  } catch { throw new Error("Disposable U-04 fixture process failed"); }
}

function privateFixture(args: string[]) {
  const migration = process.env.CP_MIGRATION_SECRET_FILE;
  const config = process.env.CP_WAVE5_COMPOSE_CONFIG_PATH;
  if (!migration || !config) throw new Error("Missing private U-04 fixture inputs");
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
      proof: params.get("proof"), name: "Synthetic U-04 staff", password };
    if (!intent.organization_id || !intent.invitation_id || !intent.proof) throw new Error();
    if (privateFixture(["clear-source"]) !== "SOURCE_RESET") throw new Error();
    await page.goto("/auth/login");
    await request(page, "/api/auth/invite-accept", "POST", intent);
    await request(page, "/api/auth/login", "POST", { email, password });
    await page.goto("/appointments");
    await expect(page.getByRole("heading", { name: "Appointments", exact: true })).toBeVisible();
  } catch { throw new Error("Synthetic U-04 activation/login failed"); }
}

async function inviteReceptionist(owner: Page, reception: Page, organization: string, password: string) {
  const { data: staff } = await request<{ id: string; revision: number; security_revision: number }>(
    owner, "/api/staff/receptionists", "POST", { email: receptionEmail, name: "Synthetic U-04 Receptionist", reason }, 201);
  await request(owner, "/api/staff/receptionists/" + staff.id + "/invite", "POST", {
    reason, expected_revision: staff.revision, expected_security_revision: staff.security_revision,
  });
  if (!/^[0-9a-f-]{36}$/i.test(organization) ||
      compose("sender", ["sender", "--organization-id", organization]) !== "SENT") throw new Error("Synthetic U-04 invitation unavailable");
  const link = compose("test", ["test", "python", "tests/e2e/extract_mailpit_invitation.py", "--recipient", receptionEmail, "--kind", "invite"]);
  await activate(reception, link, receptionEmail, password);
  const actor = (await request<Session>(reception, "/api/session")).data;
  expect(actor).toMatchObject({ organization_id: organization, role: "RECEPTIONIST", operational_manager: false });
}

async function readPricing(page: Page) {
  return request<{ price_revision: number; followup_revision: number }>(page, "/api/settings/pricing");
}

async function pricing(page: Page, standard: string, initialize = false) {
  const current = await readPricing(page);
  const full = await request<{ followup_last_day_inclusive: number; followup_revision: number }>(page, "/api/settings/pricing");
  return request(page, "/api/settings/pricing", "PATCH", {
    standard_new_exam_egp: standard, expected_price_revision: current.revision, reason,
    ...(initialize ? { preferential_followup_egp: "40.00" } : {}),
    ...(initialize && full.data.followup_last_day_inclusive !== 7 ?
      { followup_last_day_inclusive: 7, expected_followup_revision: full.data.followup_revision } : {}),
  });
}

async function setUrgent(owner: Page, base: string) {
  const current = await readPricing(owner);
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
    name_parts: ["Synthetic", "Intake", suffix], phone_raw: "01012345678", date_of_birth: "1990-01-01",
  }, 201)).data;
}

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

async function detailOf(page: Page, id: string) {
  return (await request<Appointment>(page, "/api/appointments/" + id)).data;
}

async function completedSource(owner: Page, record: Patient): Promise<Source> {
  const priceRevision = (await readPricing(owner)).data.price_revision;
  const { data: appointment } = await request<Appointment>(owner, "/api/intake/emergency", "POST", {
    patient_id: record.id, physical_presence_confirmed: true, discount: none,
    expected_base_egp: "100.00", expected_net_egp: "100.00", expected_price_revision: priceRevision,
  }, 201);
  const queue = await request<Queue>(owner, "/api/queue?date=" + appointment.service_date + "&lane=EMERGENCY");
  const selected = queue.data.entries.find(entry => entry.appointment_id === appointment.id);
  const head = queue.data.entries[0]?.appointment_id;
  if (!selected || !head) throw new Error("Synthetic source queue entry missing");
  const admission = await request(owner, "/api/settings/admission");
  const { data: admitted } = await request<{ visit_id: string; status: string }>(owner, "/api/queue/admit", "POST", {
    appointment_id: appointment.id, patient_id: record.id, date: appointment.service_date, lane: "EMERGENCY",
    expected_appointment_revision: selected.appointment_revision, expected_queue_day_revision: queue.revision,
    expected_control_revision: queue.data.control_revision, expected_capacity_revision: queue.data.capacity_policy_version,
    expected_admission_revision: admission.revision, expected_queue_entry_revision: selected.queue_entry_revision,
    expected_head_appointment_id: head,
    ...(head !== appointment.id ? { non_head_reason: "Synthetic U-04 source completion" } : {}),
    physical_presence_confirmed: true,
  });
  expect(admitted.status).toBe("In Examination");
  const detail = await detailOf(owner, appointment.id);
  const visit = await request(owner, "/api/visits/" + admitted.visit_id);
  const completed = await request<{ status: string }>(owner, "/api/visits/" + admitted.visit_id + "/complete", "POST", {
    expected_appointment_revision: detail.revision, expected_visit_revision: visit.revision, examination_occurred: true,
  });
  expect(completed.data.status).toBe("Completed");
  return { appointment, visitId: admitted.visit_id };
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

async function followupBook(page: Page, sourceId: string, date: string) {
  const source = await request<Appointment & { followup_qualification: NonNullable<Appointment["followup_qualification"]> }>(
    page, "/api/appointments/" + sourceId + "?intended_service_date=" + date);
  const q = source.data.followup_qualification;
  return (await request<Appointment>(page, "/api/appointments", "POST", {
    patient_id: source.data.patient_id, service_date: date, requested_service_type: "FOLLOW_UP", discount: none,
    expected_base_egp: q.price_quote.base_egp, expected_net_egp: q.price_quote.net_egp,
    expected_price_revision: q.price_quote.price_revision, expected_schedule_revision: (await request<Slots>(page, "/api/slots?service_date=" + date)).data.schedule_revision,
    expected_followup_revision: q.followup_revision, source_visit_id: q.source_visit_id,
    expected_source_decision_revision: q.source_decision_revision, expected_visit_revision: q.visit_revision,
  }, 201)).data;
}

async function gotoIntake(page: Page, mode: string) {
  await page.goto("/intake");
  await expect(page.getByRole("heading", { name: "Patient intake", exact: true })).toBeVisible();
  await page.getByRole("radio", { name: mode, exact: true }).check();
}

async function selectPatient(page: Page, record: Patient) {
  const heading = page.getByRole("heading", { name: "Selected patient" });
  if (await heading.isVisible().catch(() => false)) return;
  await page.getByLabel("Search by phone", { exact: true }).fill("01012345678");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await page.getByRole("button", { name: "Select patient " + record.name_parts.join(" ") + ", record " + record.id, exact: true }).click();
  await expect(heading).toBeVisible();
}

async function continueIntake(page: Page, action: "Record another attendance" | "Book another appointment") {
  const continuation = page.getByRole("button", { name: action, exact: true });
  await continuation.focus();
  await expect(continuation).toBeFocused();
  await continuation.press("Enter");
  await expect(page.getByRole("button", { name: action, exact: true })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Selected patient", exact: true })).toHaveCount(0);
  await expect(page.getByLabel("Search by name", { exact: true })).toBeFocused();
}

async function chooseFollowupSource(page: Page, sourceId: string, date: string) {
  await page.getByRole("combobox", { name: "Service type", exact: true }).selectOption("FOLLOW_UP");
  const [response] = await Promise.all([
    page.waitForResponse(reply => {
      const url = new URL(reply.url());
      return url.pathname === "/api/appointments/" + sourceId && url.searchParams.get("intended_service_date") === date;
    }),
    page.getByRole("combobox", { name: "Select completed examination", exact: true }).selectOption(sourceId),
  ]);
  expect(response.status()).toBe(200);
  return response;
}

async function openSlotIn(scope: Page | import("@playwright/test").Locator) {
  await scope.getByRole("radio", { name: "Open day · no fixed time" }).check();
}

async function capturePost(page: Page, pathname: string, action: () => Promise<unknown>) {
  const [response] = await Promise.all([
    page.waitForResponse(reply => new URL(reply.url()).pathname === pathname && reply.request().method() === "POST"),
    action(),
  ]);
  return response;
}

async function captureQuote(page: Page, scope: Page | import("@playwright/test").Locator) {
  const [response] = await Promise.all([
    page.waitForResponse(reply => {
      const url = new URL(reply.url());
      return url.pathname === "/api/settings/pricing" && reply.request().method() === "GET";
    }),
    scope.getByRole("button", { name: "Get price quote", exact: true }).click(),
  ]);
  expect(response.status()).toBe(200);
  return response.json() as Promise<Envelope<{ price_quote: Quote; urgent_base_egp?: string }>>;
}

const moveForm = (page: Page) => page.locator("form", { has: page.getByRole("heading", { name: "Move appointment", exact: true }) });
const cancelForm = (page: Page) => page.locator("form", { has: page.getByRole("heading", { name: "Cancel appointment", exact: true }) });
const replacementForm = (page: Page) => page.locator("form", { has: page.getByRole("heading", { name: "Replace with paid urgent", exact: true }) });

async function openChange(page: Page, date: string, record: Patient, number: number) {
  await page.goto("/appointments");
  await expect(page.getByRole("heading", { name: "Appointments", exact: true })).toBeVisible();
  const field = page.getByLabel("Cairo service date", { exact: true });
  if ((await field.inputValue()) !== date) await field.fill(date);
  const button = page.getByRole("button", {
    name: "Change appointment for " + record.name_parts.join(" ") + ", number " + number, exact: true,
  });
  await expect(button).toBeVisible();
  await button.click();
  await expect(page.getByRole("heading", { name: "Change appointment", exact: true })).toBeVisible();
}

async function switchLocale(page: Page, locale: "en" | "ar") {
  if (await page.locator("html").getAttribute("lang") !== locale) {
    await page.locator(`.locale-switcher button[lang="${locale}"]`).click();
  }
  await expect(page.locator("html")).toHaveAttribute("lang", locale);
  await expect(page.locator("html")).toHaveAttribute("dir", locale === "ar" ? "rtl" : "ltr");
}

const witness = (name: string, locator: Locator, context = false): ReviewWitness => ({ name, locator, context });
const labelled = (control: Locator) => control.locator("..");

async function captureReviewState(page: Page, state: string, witnesses: ReviewWitness[], verify: () => Promise<void>) {
  await captureNativeMatrix(page, state, { witnesses, verify });
}

async function captureIntakeState(page: Page, state: "u04-intake-ready" | "u04-intake" | "u04-urgent-quoted", locale: "en" | "ar") {
  const ar = locale === "ar";
  const emergency = state === "u04-intake-ready";
  const quoted = state !== "u04-intake";
  const mode = emergency ? (ar ? "طارئ" : "Emergency") : (ar ? "عاجل مدفوع" : "Paid urgent");
  const form = page.getByRole("form", { name: mode, exact: true });
  const presence = form.getByLabel(ar ? "أؤكد أن المريض حاضر جسديًا الآن." : presenceLabel, { exact: true });
  const submit = form.getByRole("button", { name: ar ? "تأكيد الحضور" : "Confirm attendance", exact: true });
  const quote = form.getByText(ar ? "صافي قيمة الخدمة" : "Net service value", { exact: true });
  const quoteHeading = form.getByRole("heading", { name: ar ? "عرض السعر الحالي" : "Current price quote", exact: true });
  const quoteAction = form.getByRole("button", { name: ar ? "الحصول على عرض السعر" : "Get price quote", exact: true });
  const witnesses = [
    ...(quoted ? [witness("net-quote", quote.locator("..")), witness("net-value", quote.locator("xpath=following-sibling::dd"))] :
      [witness("quote-heading", quoteHeading), witness("request-quote", quoteAction)]),
    witness("presence", labelled(presence)),
    witness("confirm-attendance", submit),
    witness("quote-context", quoted ? quoteHeading : form.getByRole("heading", { name: mode, exact: true }), true),
    ...(!emergency ? [witness("selected-slot", labelled(page.getByRole("radio", { name: ar ? "يوم مفتوح · دون وقت محدد" : "Open day · no fixed time" })), true)] : []),
    witness("patient-context", page.getByRole("heading", { name: ar ? "المريض المحدد" : "Selected patient", exact: true }), true),
    witness("intake-mode", labelled(page.getByRole("radio", { name: mode, exact: true })), true),
  ];
  await captureReviewState(page, state, witnesses, async () => {
    await expect(page.getByRole("radio", { name: mode, exact: true })).toBeChecked();
    await expect(page.getByRole("heading", { name: ar ? "المريض المحدد" : "Selected patient", exact: true })).toBeVisible();
    if (!emergency) await expect(page.getByRole("radio", { name: ar ? "يوم مفتوح · دون وقت محدد" : "Open day · no fixed time" })).toBeChecked();
    if (quoted) {
      await expect(quote).toBeVisible();
      await expect(presence).toBeEnabled();
    } else {
      await expect(quote).toHaveCount(0);
      await expect(presence).toBeDisabled();
    }
    if (state === "u04-urgent-quoted") {
      await expect(presence).toBeChecked();
      await expect(submit).toBeEnabled();
    } else {
      await expect(presence).not.toBeChecked();
      await expect(submit).toBeDisabled();
    }
  });
}

function changeWitnesses(page: Page, ar: boolean, confirmed: boolean): ReviewWitness[] {
  const panel = page.getByRole("region", { name: ar ? "تغيير الموعد" : "Change appointment", exact: true });
  const facts = panel.locator("dl").first();
  const row = (label: string) => facts.getByText(label, { exact: true }).locator("..");
  return [
    witness("appointment-number", row(ar ? "الرقم" : "Number")),
    witness("appointment-status", row(ar ? "الحالة" : "Status")),
    witness("service-date", row(ar ? "تاريخ الخدمة" : "Service date")),
    witness("appointment-id", row(ar ? "معرّف الموعد" : "Appointment ID"), confirmed),
    witness("change-heading", panel.getByRole("heading", { name: ar ? "تغيير الموعد" : "Change appointment", exact: true }), confirmed),
  ];
}

function moveWitnesses(form: Locator, ar: boolean, state: "ready" | "reconfirmed"): ReviewWitness[] {
  const date = labelled(form.getByLabel(ar ? "تاريخ القاهرة الجديد" : "New Cairo service date", { exact: true }));
  const slot = labelled(form.getByRole("radio", { name: ar ? "يوم مفتوح · دون وقت محدد" : "Open day · no fixed time" }));
  const reason = labelled(form.getByLabel(ar ? "السبب" : "Reason", { exact: true }));
  const submit = form.getByRole("button", { name: ar ? "تأكيد النقل" : "Confirm move", exact: true });
  const reconfirmed = state === "reconfirmed";
  return [
    witness("frozen-deadline", form.getByText(ar ? /الموعد النهائي المجمد للمتابعة:/ : /Frozen follow-up deadline:/), reconfirmed),
    witness("extension-deadline", form.getByText(ar ? /التمديد الحالي حتى:/ : /Current extension until:/), reconfirmed),
    witness("destination-date", date, reconfirmed),
    witness("selected-slot", slot),
    witness("move-reason", reason, !reconfirmed),
    witness("confirm-move", submit, !reconfirmed),
  ];
}

function refreshWitnesses(page: Page, form: Locator, ar: boolean): ReviewWitness[] {
  // The reset controls lie below the cancellation form. Record them only when
  // they fit alongside the conflict and refresh action; never infer their pixels.
  return [
    witness("conflict-notice", page.getByText(ar ? "لم يُؤكّد التغيير. حدّث التفاصيل وأكّد التغيير المقصود مرة أخرى." : "Change not confirmed. Refresh the details and reconfirm the intended change.", { exact: true })),
    witness("refresh-details", page.getByRole("button", { name: ar ? "تحديث التفاصيل" : "Refresh details", exact: true })),
    ...changeWitnesses(page, ar, true).map(item => ({ ...item, context: true })),
    witness("reset-destination", labelled(form.getByLabel(ar ? "تاريخ القاهرة الجديد" : "New Cairo service date", { exact: true })), true),
    witness("reset-slot", labelled(form.getByRole("radio", { name: ar ? "يوم مفتوح · دون وقت محدد" : "Open day · no fixed time" })), true),
    witness("reset-reason", labelled(form.getByLabel(ar ? "السبب" : "Reason", { exact: true })), true),
    witness("disabled-confirm-move", form.getByRole("button", { name: ar ? "تأكيد النقل" : "Confirm move", exact: true }), true),
  ];
}

async function expectConfirmedFacts(page: Page, appointment: Appointment, locale: "en" | "ar" = "en") {
  const ar = locale === "ar";
  const panel = page.getByRole("region", { name: ar ? "تغيير الموعد" : "Change appointment", exact: true });
  const facts = panel.locator("dl").first();
  const field = (label: string) => facts.getByText(label, { exact: true }).locator("xpath=following-sibling::dd");
  const statuses: Record<string, string> = { Booked: "محجوز", Waiting: "في الانتظار", Cancelled: "ملغى" };
  await expect(field(ar ? "الحالة" : "Status")).toHaveText(ar ? statuses[appointment.status] : appointment.status);
  await expect(field(ar ? "الرقم" : "Number")).toHaveText(String(appointment.number));
  await expect(field(ar ? "معرّف الموعد" : "Appointment ID")).toHaveText(appointment.id);
  const date = field(ar ? "تاريخ الخدمة" : "Service date").locator("time");
  await expect(date).toHaveAttribute("datetime", appointment.service_date);
  await expect(date).toHaveText(new Intl.DateTimeFormat(locale, { dateStyle: "long", timeZone: "Africa/Cairo", calendar: "gregory" }).format(new Date(appointment.service_date + "T12:00:00Z")));
}

test("intake and individual changes confirm attendance replacement and reschedule evidence", async ({ browser }) => {
  test.setTimeout(300_000);
  disposableProject();
  const file = process.env.CP_WAVE5_US4_INVITE_LINK_FILE;
  if (!file) throw new Error("Missing private U-04 Owner invitation");
  const password = "Synthetic!" + randomBytes(24).toString("base64url");
  const ownerContext = await observeAwait("owner-context", () => browser.newContext({ baseURL: origin, locale: "en-US" }));
  const receptionContext = await observeAwait("reception-context", () => browser.newContext({ baseURL: origin, locale: "en-US" }));
  try {
    const owner = await observeAwait("owner-page", () => ownerContext.newPage());
    const reception = await observeAwait("reception-page", () => receptionContext.newPage());
    await observeAwait("owner-activation", () => activate(owner, readFileSync(file, "utf8").trim(), ownerEmail, password));
    const session = (await request<Session>(owner, "/api/session")).data;
    expect(session.role).toBe("DOCTOR_OWNER");
    await observeAwait("receptionist-invitation", () => inviteReceptionist(owner, reception, session.organization_id, password));

    console.log("US4_PHASE fixture-setup");
    await pricing(owner, "100.00", true);
    await scheduleOpen(owner);
    expect(privateFixture(["enable-walk-in", session.organization_id])).toBe("WALK_IN_ENABLED");
    await setUrgent(owner, "150.00");
    const today = cairoToday();
    const patientA = await patient(owner, "Alpha");
    const patientB = await patient(owner, "Bravo");
    const patientC = await patient(owner, "Charlie");
    const patientD = await patient(owner, "Delta");

    console.log("US4_PHASE emergency-intake");
    {
      await gotoIntake(reception, "Emergency");
      await selectPatient(reception, patientA);
      const priced = (await readPricing(reception)).data.price_revision;
      const quoteReply = await captureQuote(reception, reception);
      expect(quoteReply.data.price_quote).toMatchObject({ base_egp: "100.00", net_egp: "100.00", price_revision: priced });
      await captureIntakeState(reception, "u04-intake-ready", "en");
      await switchLocale(reception, "ar");
      await expect(reception.getByLabel("أؤكد أن المريض حاضر جسديًا الآن.", { exact: true })).toBeVisible();
      await captureIntakeState(reception, "u04-intake-ready", "ar");
      await switchLocale(reception, "en");
      await reception.getByLabel(presenceLabel, { exact: true }).check();
      const response = await capturePost(reception, "/api/intake/emergency", async () => {
        await reception.getByRole("button", { name: "Confirm attendance", exact: true }).click();
      });
      expect([200, 201]).toContain(response.status());
      expect(response.request().postDataJSON()).toEqual({
        patient_id: patientA.id, discount: none, expected_base_egp: "100.00", expected_net_egp: "100.00",
        expected_price_revision: priced, physical_presence_confirmed: true,
      });
      await expect(reception.getByRole("heading", { name: "Checked in and waiting. No visit is recorded yet.", exact: true })).toBeVisible();
      await expect(reception.getByRole("region", { name: "Confirmed attendance", exact: true })
        .getByRole("heading", { name: "Checked in and waiting. No visit is recorded yet.", exact: true })).toBeFocused();
      await expect(reception.getByRole("region", { name: "Checked in and waiting. No visit is recorded yet.", exact: true })).toHaveCount(0);
      const recorded = (await response.json() as Envelope<Appointment>).data;
      const detail = await detailOf(reception, recorded.id);
      expect(detail).toMatchObject({ status: "Waiting", classification: "EMERGENCY", lane: "EMERGENCY", service_type: "NEW_EXAMINATION" });
      await continueIntake(reception, "Record another attendance");
      await selectPatient(reception, patientB);
      await expect(reception.getByRole("region", { name: "Confirmed attendance", exact: true })).toHaveCount(0);
      await expect(reception.getByLabel(presenceLabel, { exact: true })).not.toBeChecked();
      await expect(reception.getByRole("button", { name: "Confirm attendance", exact: true })).toBeDisabled();
    }

    console.log("US4_PHASE prebooked-checkin");
    let checkedInId = "";
    const checkinPatient = await patient(owner, "Echo");
    {
      const booked = await apiBook(owner, checkinPatient, today);
      const queueBefore = (await request<{ queue_day_id: string | null; queue_day_revision: number }>(
        reception, "/api/queue?date=" + today + "&lane=MAIN")).data;
      await gotoIntake(reception, "Prebooked check-in");
      await selectPatient(reception, checkinPatient);
      const option = reception.locator("label", { hasText: "#" + booked.number }).getByRole("radio");
      await expect(option).toBeVisible();
      await option.check();
      await reception.getByLabel(presenceLabel, { exact: true }).check();
      const response = await capturePost(reception, "/api/appointments/" + booked.id + "/check-in", async () => {
        await reception.getByRole("button", { name: "Confirm attendance", exact: true }).click();
      });
      expect([200, 201]).toContain(response.status());
      const body = response.request().postDataJSON();
      expect(body).toMatchObject({ physical_presence_confirmed: true, expected_appointment_revision: booked.revision });
      // The guard binds the existing original queue day; a first arrival has none yet.
      expect(body.expected_queue_day_revision).toBe(
        queueBefore.queue_day_id ? queueBefore.queue_day_revision : undefined);
      await expect(reception.getByRole("heading", { name: "Checked in and waiting. No visit is recorded yet.", exact: true })).toBeVisible();
      await expect(reception.getByRole("region", { name: "Confirmed attendance", exact: true })
        .getByRole("heading", { name: "Checked in and waiting. No visit is recorded yet.", exact: true })).toBeFocused();
      await expect(reception.getByRole("region", { name: "Checked in and waiting. No visit is recorded yet.", exact: true })).toHaveCount(0);
      await switchLocale(reception, "ar");
      await expect(reception.getByRole("region", { name: "الحضور المؤكد", exact: true })
        .getByRole("heading", { name: "تم تسجيل الوصول وهو في الانتظار. لم تُسجل زيارة بعد.", exact: true })).toBeVisible();
      await expect(reception.getByRole("region", { name: "تم تسجيل الوصول وهو في الانتظار. لم تُسجل زيارة بعد.", exact: true })).toHaveCount(0);
      await switchLocale(reception, "en");
      checkedInId = booked.id;
      expect(await detailOf(reception, booked.id)).toMatchObject({ status: "Waiting", service_date: today });
      await continueIntake(reception, "Record another attendance");
    }

    console.log("US4_PHASE routine-followup-intake");
    const sourceB = await completedSource(owner, patientB);
    const completionB = sourceB.appointment.service_date;
    const routineDate = dayAfter(today, 1);
    let routineFollowupId = "";
    {
      await gotoIntake(reception, "Routine walk-in");
      await reception.getByLabel("Cairo service date", { exact: true }).fill(routineDate);
      await selectPatient(reception, patientB);
      await openSlotIn(reception);
      await chooseFollowupSource(reception, sourceB.appointment.id, routineDate);
      await expect(reception.getByText("This examination qualifies for the follow-up rate on this date.", { exact: true })).toBeVisible();
      await captureQuote(reception, reception);
      await reception.getByLabel(presenceLabel, { exact: true }).check();
      const response = await capturePost(reception, "/api/intake/routine", async () => {
        await reception.getByRole("button", { name: "Confirm booking", exact: true }).click();
      });
      expect([200, 201]).toContain(response.status());
      const body = response.request().postDataJSON();
      expect(body).toMatchObject({
        requested_service_type: "FOLLOW_UP", source_visit_id: sourceB.visitId,
        expected_base_egp: "40.00", expected_net_egp: "40.00", physical_presence_confirmed: true,
      });
      const recorded = (await response.json() as Envelope<Appointment>).data;
      const detail = await detailOf(reception, recorded.id);
      expect(detail).toMatchObject({ status: "Waiting", service_type: "FOLLOW_UP", classification: "ROUTINE", net_egp: "40.00", service_date: routineDate });
      expect(detail.followup_control?.approved_deadline).toBe(dayAfter(completionB, 7));
      expect(detail.followup_control?.current_extension).toBeNull();
      routineFollowupId = detail.id;
      await continueIntake(reception, "Book another appointment");
    }

    console.log("US4_PHASE routine-fallback-intake");
    const fallbackPatient = await patient(owner, "Foxtrot");
    const sourceF = await completedSource(owner, fallbackPatient);
    {
      const day8 = dayAfter(sourceF.appointment.service_date, 8);
      await gotoIntake(reception, "Routine walk-in");
      const dateField = reception.getByLabel("Cairo service date", { exact: true });
      await dateField.fill(day8);
      await selectPatient(reception, fallbackPatient);
      await openSlotIn(reception);
      await chooseFollowupSource(reception, sourceF.appointment.id, day8);
      await expect(reception.getByText(/does not qualify|is not available on this date/)).toBeVisible();
      await reception.getByLabel("Book a new examination instead", { exact: true }).check();
      await captureQuote(reception, reception);
      await reception.getByLabel("I confirm the new examination and the selected discount again.", { exact: true }).check();
      await reception.getByLabel(presenceLabel, { exact: true }).check();
      const response = await capturePost(reception, "/api/intake/routine", async () => {
        await reception.getByRole("button", { name: "Confirm booking", exact: true }).click();
      });
      expect([200, 201]).toContain(response.status());
      const body = response.request().postDataJSON();
      expect(body.fallback_acknowledgment).toEqual({ service_type: "NEW_EXAMINATION", discount_reaffirmed: true });
      const detail = await detailOf(reception, (await response.json() as Envelope<Appointment>).data.id);
      expect(detail).toMatchObject({ status: "Waiting", service_type: "NEW_EXAMINATION", net_egp: "100.00", service_date: day8 });
      await continueIntake(reception, "Book another appointment");
    }

    console.log("US4_PHASE urgent-intake");
    let urgentId = "";
    {
      await gotoIntake(owner, "Paid urgent");
      await selectPatient(owner, patientC);
      const urgentForm = owner.getByRole("form", { name: "Paid urgent", exact: true });
      const alert = urgentForm.getByRole("alert");
      await expect(alert).toBeVisible();
      await expect(alert).toHaveText("Paid urgent attendance can only be recorded by reception staff. Your session cannot confirm this path.");
      await expect(urgentForm.getByRole("button", { name: "Confirm attendance", exact: true })).toBeDisabled();

      await gotoIntake(reception, "Paid urgent");
      await selectPatient(reception, patientC);
      await openSlotIn(reception);
      const slots = (await request<Slots>(reception, "/api/slots?service_date=" + today)).data;
      await captureIntakeState(reception, "u04-intake", "en");
      await switchLocale(reception, "ar");
      await captureIntakeState(reception, "u04-intake", "ar");
      await switchLocale(reception, "en");
      const quoteReply = await captureQuote(reception, reception);
      expect(quoteReply.data.price_quote).toMatchObject({ classification: "URGENT", base_egp: "150.00", net_egp: "150.00", is_free: false });
      expect(quoteReply.data.urgent_base_egp).toBeUndefined();
      await reception.getByLabel(presenceLabel, { exact: true }).check();
      await expect(reception.getByRole("button", { name: "Confirm attendance", exact: true })).toBeEnabled();
      await captureIntakeState(reception, "u04-urgent-quoted", "en");
      await switchLocale(reception, "ar");
      const arabicPresence = reception.getByLabel("أؤكد أن المريض حاضر جسديًا الآن.", { exact: true });
      await expect(arabicPresence).toBeChecked();
      await expect(reception.getByRole("button", { name: "تأكيد الحضور", exact: true })).toBeEnabled();
      await captureIntakeState(reception, "u04-urgent-quoted", "ar");
      await switchLocale(reception, "en");
      await expect(reception.getByLabel(presenceLabel, { exact: true })).toBeChecked();
      const response = await capturePost(reception, "/api/intake/urgent", async () => {
        await reception.getByRole("button", { name: "Confirm attendance", exact: true }).click();
      });
      expect([200, 201]).toContain(response.status());
      expect(response.request().postDataJSON()).toMatchObject({
        patient_id: patientC.id, expected_base_egp: "150.00", expected_net_egp: "150.00",
        expected_schedule_revision: slots.schedule_revision, physical_presence_confirmed: true,
      });
      urgentId = (await response.json() as Envelope<Appointment>).data.id;
      expect(await detailOf(reception, urgentId)).toMatchObject({
        status: "Waiting", classification: "URGENT", lane: "MAIN", net_egp: "150.00", is_free: false,
      });
      await continueIntake(reception, "Record another attendance");
    }

    console.log("US4_PHASE stale-urgent-quote");
    {
      const stalePatient = await patient(owner, "India");
      await gotoIntake(reception, "Paid urgent");
      await selectPatient(reception, stalePatient);
      await openSlotIn(reception);
      const originalQuote = (await captureQuote(reception, reception)).data.price_quote;
      await reception.getByLabel(presenceLabel, { exact: true }).check();
      await setUrgent(owner, "160.00");
      const changedRevision = (await readPricing(reception)).data.price_revision;
      expect(changedRevision).toBeGreaterThan(originalQuote.price_revision);
      const response = await capturePost(reception, "/api/intake/urgent", async () => {
        await reception.getByRole("button", { name: "Confirm attendance", exact: true }).click();
      });
      expect(response.status()).toBe(409);
      expect(response.request().postDataJSON()).toMatchObject({
        patient_id: stalePatient.id, expected_price_revision: originalQuote.price_revision,
        expected_base_egp: "150.00", expected_net_egp: "150.00", physical_presence_confirmed: true,
      });
      expect(await response.json()).toMatchObject({ error: { code: "STALE_REVISION" } });
      await expect(reception.getByText("Attendance not confirmed. Refresh current facts and review before trying again.", { exact: true })).toBeVisible();
      const listed = (await request<{ items: Appointment[] }>(reception,
        "/api/appointments?patient_id=" + stalePatient.id + "&service_date=" + today + "&limit=25")).data;
      expect(listed.items).toEqual([]);
      await expect(reception.getByRole("button", { name: "Confirm attendance", exact: true })).toBeDisabled();
      await openSlotIn(reception);
      const refreshedQuote = (await captureQuote(reception, reception)).data.price_quote;
      expect(refreshedQuote).toMatchObject({ price_revision: changedRevision, base_egp: "160.00", net_egp: "160.00" });
      await expect(reception.getByLabel(presenceLabel, { exact: true })).not.toBeChecked();
      await expect(reception.getByRole("button", { name: "Confirm attendance", exact: true })).toBeDisabled();
      await reception.getByLabel(presenceLabel, { exact: true }).check();
      await expect(reception.getByRole("button", { name: "Confirm attendance", exact: true })).toBeEnabled();
      await setUrgent(owner, "150.00");
    }

    console.log("US4_PHASE urgent-replacement");
    const replacePatient = await patient(owner, "Golf");
    {
      const booked = await apiBook(owner, replacePatient, today);
      await openChange(reception, today, replacePatient, booked.number);
      const form = replacementForm(reception);
      await expect(form).toBeVisible();
      await captureReviewState(reception, "u04-change-panel", [
        ...changeWitnesses(reception, false, false),
        witness("refresh-details", reception.getByRole("button", { name: "Refresh details", exact: true })),
        witness("cancel-heading", cancelForm(reception).getByRole("heading", { name: "Cancel appointment", exact: true }), true),
        witness("move-heading", moveForm(reception).getByRole("heading", { name: "Move appointment", exact: true }), true),
        witness("replacement-heading", form.getByRole("heading", { name: "Replace with paid urgent", exact: true }), true),
      ], async () => {
        await expectConfirmedFacts(reception, booked);
        await expect(cancelForm(reception)).toBeVisible();
        await expect(moveForm(reception)).toBeVisible();
        await expect(form).toBeVisible();
      });
      await switchLocale(reception, "ar");
      await expect(reception.getByRole("heading", { name: "الاستبدال بعاجل مدفوع", exact: true })).toBeVisible();
      await captureReviewState(reception, "u04-change-panel", [
        ...changeWitnesses(reception, true, false),
        witness("refresh-details", reception.getByRole("button", { name: "تحديث التفاصيل", exact: true })),
        witness("cancel-heading", reception.getByRole("heading", { name: "إلغاء الموعد", exact: true }), true),
        witness("move-heading", reception.getByRole("heading", { name: "نقل الموعد", exact: true }), true),
        witness("replacement-heading", reception.getByRole("heading", { name: "الاستبدال بعاجل مدفوع", exact: true }), true),
      ], async () => {
        await expectConfirmedFacts(reception, booked, "ar");
        for (const heading of ["إلغاء الموعد", "نقل الموعد", "الاستبدال بعاجل مدفوع"]) {
          await expect(reception.getByRole("heading", { name: heading, exact: true })).toBeVisible();
        }
      });
      await switchLocale(reception, "en");
      const fillReplacement = async () => {
        const slots = (await request<Slots>(reception, "/api/slots?service_date=" + today)).data;
        await openSlotIn(form);
        const quote = (await captureQuote(reception, form)).data.price_quote;
        await form.getByLabel("Replacement reason", { exact: true }).fill("Synthetic U-04 replacement");
        const confirmation = form.getByLabel("Type REPLACE to confirm replacing this appointment with a paid urgent attendance.", { exact: true });
        await form.getByLabel(presenceLabel, { exact: true }).check();
        await confirmation.fill("replace");
        await expect(form.getByRole("button", { name: "Confirm urgent replacement", exact: true })).toBeDisabled();
        await confirmation.fill("REPLACE");
        return {
          expected_appointment_revision: booked.revision, reason: "Synthetic U-04 replacement",
          confirmation: "REPLACE", physical_presence_confirmed: true, discount: none,
          expected_base_egp: quote.base_egp, expected_net_egp: quote.net_egp,
          expected_price_revision: quote.price_revision, expected_schedule_revision: slots.schedule_revision,
          ...(slots.capacity_revision !== undefined ? { expected_capacity_revision: slots.capacity_revision } : {}),
        };
      };
      let staleBody = await fillReplacement();
      await expect(form.getByRole("button", { name: "Confirm urgent replacement", exact: true })).toBeEnabled();
      const replacementConfirmation = form.getByLabel("Type REPLACE to confirm replacing this appointment with a paid urgent attendance.", { exact: true });
      await captureReviewState(reception, "u04-replacement-ready", [
        witness("replacement-reason", labelled(form.getByLabel("Replacement reason", { exact: true }))),
        witness("typed-confirmation", labelled(replacementConfirmation)),
        witness("presence", labelled(form.getByLabel(presenceLabel, { exact: true }))),
        witness("confirm-replacement", form.getByRole("button", { name: "Confirm urgent replacement", exact: true })),
        witness("net-quote", form.getByText("Net service value", { exact: true }).locator(".."), true),
      ], async () => {
        await expect(replacementConfirmation).toHaveValue("REPLACE");
        await expect(form.getByLabel(presenceLabel, { exact: true })).toBeChecked();
        await expect(form.getByRole("button", { name: "Confirm urgent replacement", exact: true })).toBeEnabled();
      });
      await switchLocale(reception, "ar");
      const arabicReplacement = reception.locator("form", { has: reception.getByRole("heading", { name: "الاستبدال بعاجل مدفوع", exact: true }) });
      const arabicConfirmation = arabicReplacement.getByLabel("اكتب REPLACE لتأكيد استبدال هذا الموعد بحضور عاجل مدفوع.", { exact: true });
      await expect(arabicConfirmation).toHaveValue("REPLACE");
      await expect(arabicReplacement.getByLabel("أؤكد أن المريض حاضر جسديًا الآن.", { exact: true })).toBeChecked();
      await expect(arabicReplacement.getByRole("button", { name: "تأكيد الاستبدال العاجل", exact: true })).toBeEnabled();
      await captureReviewState(reception, "u04-replacement-ready", [
        witness("replacement-reason", labelled(arabicReplacement.getByLabel("سبب الاستبدال", { exact: true }))),
        witness("typed-confirmation", labelled(arabicConfirmation)),
        witness("presence", labelled(arabicReplacement.getByLabel("أؤكد أن المريض حاضر جسديًا الآن.", { exact: true }))),
        witness("confirm-replacement", arabicReplacement.getByRole("button", { name: "تأكيد الاستبدال العاجل", exact: true })),
        witness("net-quote", arabicReplacement.getByText("صافي قيمة الخدمة", { exact: true }).locator(".."), true),
      ], async () => {
        await expect(arabicConfirmation).toHaveValue("REPLACE");
        await expect(arabicReplacement.getByLabel("أؤكد أن المريض حاضر جسديًا الآن.", { exact: true })).toBeChecked();
        await expect(arabicReplacement.getByRole("button", { name: "تأكيد الاستبدال العاجل", exact: true })).toBeEnabled();
      });
      await switchLocale(reception, "en");
      await expect(form.getByRole("button", { name: "Confirm urgent replacement", exact: true })).toBeEnabled();
      const detailPath = origin + "/api/appointments/" + booked.id;
      let releaseDetail!: () => void;
      const detailGate = new Promise<void>(resolve => { releaseDetail = resolve; });
      await reception.route(detailPath, async route => {
        if (route.request().method() !== "GET") return route.continue();
        await detailGate;
        await route.continue();
      });
      try {
        const detailAnswered = reception.waitForResponse(reply => reply.url() === detailPath && reply.request().method() === "GET");
        const slotsRefreshed = reception.waitForResponse(reply => new URL(reply.url()).pathname === "/api/slots");
        await reception.getByRole("button", { name: "Refresh details", exact: true }).click();
        await expect(form.getByRole("button", { name: "Confirm urgent replacement", exact: true })).toBeDisabled();
        releaseDetail();
        await detailAnswered;
        await slotsRefreshed;
      } finally {
        releaseDetail();
        await reception.unroute(detailPath);
      }
      // The authoritative refresh invalidates the quote and all confirmations.
      await expect(form.getByRole("button", { name: "Confirm urgent replacement", exact: true })).toBeDisabled();
      await expect(form.getByLabel(presenceLabel, { exact: true })).not.toBeChecked();
      await expect(form.getByLabel("Type REPLACE to confirm replacing this appointment with a paid urgent attendance.", { exact: true })).toHaveValue("");
      await expect(form.getByText("Net service value", { exact: true })).toHaveCount(0);
      // The prior slot is cleared and availability must be chosen again from
      // the refreshed schedule/capacity evidence.
      await expect(form.getByRole("radio", { name: "Open day · no fixed time" })).not.toBeChecked();
      staleBody = await fillReplacement();
      await expect(form.getByRole("button", { name: "Confirm urgent replacement", exact: true })).toBeEnabled();
      await setUrgent(owner, "170.00");
      const stale = await capturePost(reception, "/api/appointments/" + booked.id + "/replace-urgent", async () => {
        await form.getByRole("button", { name: "Confirm urgent replacement", exact: true }).click();
      });
      expect(stale.status()).toBe(409);
      expect(stale.request().postDataJSON()).toEqual(staleBody);
      expect(await detailOf(reception, booked.id)).toMatchObject({ status: "Booked", revision: booked.revision });
      await expectConfirmedFacts(reception, booked);
      await expect(form).toBeVisible();
      const afterStaleReplacement = (await request<{ items: Appointment[] }>(reception,
        "/api/appointments?patient_id=" + replacePatient.id + "&service_date=" + today + "&limit=25")).data;
      expect(afterStaleReplacement.items.map(item => item.id)).toEqual([booked.id]);
      await setUrgent(owner, "150.00");
      const replacementBody = await fillReplacement();
      expect(replacementBody).toMatchObject({ expected_base_egp: "150.00", expected_net_egp: "150.00" });
      const replacementPath = "/api/appointments/" + booked.id + "/replace-urgent";
      let replacementPosts = 0;
      await reception.route(origin + replacementPath, route => {
        if (route.request().method() === "POST") replacementPosts += 1;
        return route.continue();
      });
      const response = await capturePost(reception, replacementPath, async () => {
        await form.getByRole("button", { name: "Confirm urgent replacement", exact: true }).click();
      });
      expect([200, 201]).toContain(response.status());
      const body = response.request().postDataJSON();
      expect(body).toEqual(replacementBody);
      expect(await response.request().headerValue("Idempotency-Key") === await stale.request().headerValue("Idempotency-Key")).toBe(false);
      const receipt = (await response.json() as Envelope<{ replacement_appointment_id: string; new_number: number }>).data;
      const panel = reception.getByRole("region", { name: "Change appointment", exact: true });
      const resultHeading = panel.getByRole("heading", {
        name: new RegExp(receipt.replacement_appointment_id + ".*" + receipt.new_number),
      });
      await expect(resultHeading).toBeFocused();
      await expectConfirmedFacts(reception, { ...booked, status: "Cancelled" });
      await expect(cancelForm(reception)).toHaveCount(0);
      await expect(moveForm(reception)).toHaveCount(0);
      await expect(replacementForm(reception)).toHaveCount(0);
      const original = await detailOf(reception, booked.id);
      const replacement = await detailOf(reception, receipt.replacement_appointment_id);
      expect(original).toMatchObject({ status: "Cancelled", revision: booked.revision + 1,
        service_date: booked.service_date, number: booked.number });
      expect(replacement).toMatchObject({ status: "Waiting", classification: "URGENT", net_egp: "150.00",
        patient_id: replacePatient.id, service_date: today, number: receipt.new_number });
      const cancelledRow = reception.getByRole("listitem")
        .filter({ hasText: replacePatient.id })
        .filter({ has: reception.getByText("Number " + booked.number + " · Cancelled", { exact: true }) });
      await expect(cancelledRow).toBeVisible();
      await expect(reception.locator(`button[data-change-appointment-id="${booked.id}"]`)).toHaveCount(0);
      await panel.getByRole("button", { name: "Close changes", exact: true }).press("Enter");
      await expect(reception.getByRole("heading", { name: "Appointments", exact: true })).toBeFocused();
      await reception.reload();
      await expect(reception.getByText("Number " + booked.number + " · Cancelled", { exact: true })).toBeVisible();
      const listed = (await request<{ items: Appointment[] }>(reception,
        "/api/appointments?patient_id=" + replacePatient.id + "&service_date=" + today + "&limit=25")).data.items;
      expect(listed.map(item => item.id).sort()).toEqual([booked.id, receipt.replacement_appointment_id].sort());
      expect(listed.find(item => item.id === booked.id)?.status).toBe(original.status);
      expect(listed.find(item => item.id === replacement.id)?.status).toBe(replacement.status);
      expect(replacementPosts).toBe(1);
      await reception.unroute(origin + replacementPath);
      await openChange(reception, today, replacePatient, receipt.new_number);
      await expectConfirmedFacts(reception, replacement);
      await reception.getByRole("button", { name: "Close changes", exact: true }).click();
      await expect(reception.locator(`button[data-change-appointment-id="${replacement.id}"]`)).toBeFocused();
    }

    console.log("US4_PHASE cancel");
    const cancelPatient = await patient(owner, "Hotel");
    {
      const booked = await apiBook(owner, cancelPatient, today);
      await openChange(reception, today, cancelPatient, booked.number);
      // The live recovery lock prevents locale changes. Start this existing witness in Arabic.
      await switchLocale(reception, "ar");
      const form = reception.locator("form", { has: reception.getByRole("heading", { name: "إلغاء الموعد", exact: true }) });
      await form.getByLabel("السبب", { exact: true }).fill("Synthetic U-04 cancellation");
      const path = "/api/appointments/" + booked.id + "/cancel";
      const routePath = origin + path;
      let first: { key: string; body: string | null; marker: string } | undefined;
      let replayMatched = false;
      let forwarded = 0;
      await reception.route(routePath, async route => {
        const original = route.request();
        if (original.method() !== "POST") return route.continue();
        const response = await route.fetch();
        forwarded += 1;
        const key = await original.headerValue("Idempotency-Key");
        const marker = await original.headerValue("X-CarePulse-Expected-Session");
        if (response.status() !== 200 || !key || !marker) return route.fulfill({ response });
        if (!first) {
          first = { key, body: original.postData(), marker };
          await route.abort();
        } else {
          replayMatched = first.key === key && first.body === original.postData() && first.marker === marker;
          await route.fulfill({ response });
        }
      });
      try {
        const cancelButton = form.getByRole("button", { name: "تأكيد الإلغاء", exact: true });
        await cancelButton.focus();
        await expect(cancelButton).toBeFocused();
        await cancelButton.press("Enter");
        const reconcile = form.getByRole("button", { name: "مطابقة التغيير", exact: true });
        await expect(reconcile).toBeVisible();
        expect(forwarded).toBe(1);
        expect(!!first).toBe(true);
        await expect(form.getByLabel("السبب", { exact: true })).toBeDisabled();
        await expect(reception.getByRole("button", { name: "تأكيد النقل", exact: true })).toBeDisabled();
        await expect(reception.getByRole("button", { name: "حجز جديد", exact: true })).toBeDisabled();
        const unknownNotice = reception.getByText("نتيجة التغيير غير معروفة. طابِق الطلب نفسه قبل إجراء تغيير آخر.", { exact: true });
        await expect(unknownNotice).toBeFocused();
        await reception.keyboard.press("Tab");
        await expect(reconcile).toBeFocused();
        await captureReviewState(reception, "u04-change-unknown", [
          witness("unknown-notice", unknownNotice),
          witness("disabled-cancel-reason", labelled(form.getByLabel("السبب", { exact: true }))),
          witness("disabled-cancel", form.getByRole("button", { name: "تأكيد الإلغاء", exact: true })),
          witness("reconcile", reconcile),
          ...changeWitnesses(reception, true, true).map(item => ({ ...item, context: true })),
        ], async () => {
          await expect(unknownNotice).toBeVisible();
          await expect(reconcile).toBeFocused();
          await expect(form.getByLabel("السبب", { exact: true })).toBeDisabled();
          await expect(form.getByRole("button", { name: "تأكيد الإلغاء", exact: true })).toBeDisabled();
          await expect(reception.getByRole("button", { name: "حجز جديد", exact: true })).toBeDisabled();
        });
        expect(await detailOf(reception, booked.id)).toMatchObject({ status: "Cancelled", revision: booked.revision + 1 });
        const detailRoute = origin + "/api/appointments/" + booked.id;
        await reception.route(detailRoute, route => route.abort());
        try {
          await Promise.all([
            reception.waitForEvent("requestfailed", request => request.url() === detailRoute && request.method() === "GET"),
            reconcile.click(),
          ]);
          await expect(reconcile).toBeEnabled();
          await expect(reception.getByRole("button", { name: "حجز جديد", exact: true })).toBeDisabled();
          expect(forwarded).toBe(1);
        } finally {
          await reception.unroute(detailRoute);
        }
        await reconcile.focus();
        await expect(reconcile).toBeFocused();
        const response = await capturePost(reception, path, () => reconcile.press("Enter"));
        expect(response.status()).toBe(200);
        expect(response.request().postDataJSON()).toEqual({
          reason: "Synthetic U-04 cancellation", expected_appointment_revision: booked.revision,
        });
        expect(replayMatched).toBe(true);
        expect(forwarded).toBe(2);
        await expect(reception.getByRole("heading", { name: "تم إلغاء الموعد. لم يُنشأ بديل.", exact: true })).toBeFocused();
        const cancelled = await detailOf(reception, booked.id);
        expect(cancelled).toMatchObject({ status: "Cancelled", revision: booked.revision + 1, service_date: booked.service_date, number: booked.number });
        await expectConfirmedFacts(reception, cancelled, "ar");
        await expect(reception.getByRole("button", { name: "حجز جديد", exact: true })).toBeEnabled();
      } finally {
        await reception.unroute(routePath);
      }
      await switchLocale(reception, "en");
      const cancelledOpener = reception.getByRole("button", {
        name: "Change appointment for " + cancelPatient.name_parts.join(" ") + ", number " + booked.number, exact: true,
      });
      const settledCalendar = reception.getByRole("region", { name: "Daily appointments", exact: true })
        .filter({ has: reception.getByRole("status").filter({ hasText: /^Appointments on this page: [1-9][0-9]*$/ }) })
        .filter({ has: reception.getByRole("listitem")
          .filter({ has: reception.getByRole("link", { name: "Open patient record for " + cancelPatient.name_parts.join(" ") + ", record " + cancelPatient.id, exact: true }) })
          .filter({ has: reception.getByText("Number " + booked.number + " · Cancelled", { exact: true }) }) })
        .filter({ hasNot: cancelledOpener });
      await expect(settledCalendar.getByLabel("Cairo service date", { exact: true })).toHaveValue(today);
      await reception.getByRole("button", { name: "Close changes", exact: true }).press("Enter");
      await expect(reception.getByRole("heading", { name: "Change appointment", exact: true })).toHaveCount(0);
      await expect(reception.getByRole("heading", { name: "Appointments", exact: true })).toBeFocused();
    }

    console.log("US4_PHASE cross-day-reschedule");
    {
      const waiting = await detailOf(reception, checkedInId);
      await openChange(reception, today, checkinPatient, waiting.number);
      const opener = reception.getByRole("button", {
        name: "Change appointment for " + checkinPatient.name_parts.join(" ") + ", number " + waiting.number, exact: true,
      });
      await reception.getByRole("button", { name: "Close changes", exact: true }).press("Enter");
      await expect(reception.getByRole("heading", { name: "Change appointment", exact: true })).toHaveCount(0);
      await expect(opener).toBeFocused();
      await opener.press("Enter");
      const form = moveForm(reception);
      await expect(form.getByText("A waiting routine appointment cannot be moved on the same day from here. Choose another Cairo date.", { exact: true })).toBeVisible();
      await expect(form.getByRole("button", { name: "Confirm move", exact: true })).toBeDisabled();
      const tomorrow = dayAfter(today, 1);
      const tomorrowBefore = (await request<{ items: Appointment[] }>(reception,
        "/api/appointments?service_date=" + tomorrow + "&limit=25")).data;
      const originalQueue = (await request<{ queue_day_id: string; queue_day_revision: number; service_date: string; lane: string }>(reception,
        "/api/queue?date=" + today + "&lane=MAIN&limit=1")).data;
      expect(originalQueue).toMatchObject({ service_date: today, lane: "MAIN" });
      expect(originalQueue.queue_day_id).toBeTruthy();
      expect(originalQueue.queue_day_revision).toBeGreaterThan(0);
      await form.getByLabel("New Cairo service date", { exact: true }).fill(tomorrow);
      await openSlotIn(form);
      await form.getByLabel("Reason", { exact: true }).fill("Synthetic U-04 move");
      const confirmMove = form.getByRole("button", { name: "Confirm move", exact: true });
      await expect(confirmMove).toBeEnabled();
      await form.getByLabel("Reason", { exact: true }).focus();
      await reception.keyboard.press("Tab");
      await expect(confirmMove).toBeFocused();
      const response = await capturePost(reception, "/api/appointments/" + waiting.id + "/reschedule", async () => {
        await reception.keyboard.press("Enter");
      });
      expect(response.status()).toBe(200);
      const body = response.request().postDataJSON();
      expect(body.service_date).toBe(tomorrow);
      expect(body.expected_queue_day_revision).toBe(originalQueue.queue_day_revision);
      expect(body).not.toHaveProperty("extension_event_id");
      expect(body).not.toHaveProperty("expected_claim_revision");
      const moved = await detailOf(reception, waiting.id);
      expect(moved).toMatchObject({ status: "Booked", service_date: tomorrow });
      expect(moved.id).toBe(waiting.id);
      // The cross-day move allocates the next number from tomorrow's day counter.
      const expectedNumber = tomorrowBefore.items.reduce((max, item) => Math.max(max, item.number), 0) + 1;
      expect(moved.number).toBe(expectedNumber);
      const confirmed = reception.getByRole("heading", { name: /Appointment moved to/ });
      const attendance = reception.getByText("The patient must check in again on the new service date.", { exact: true });
      await expect(confirmed).toBeFocused();
      // The confirmation refreshes the calendar above this panel asynchronously.
      // Require successful listing status and old-row absence in the same locator.
      const oldRow = reception.getByRole("listitem")
        .filter({ has: reception.getByRole("link", { name: "Open patient record for " + checkinPatient.name_parts.join(" ") + ", record " + checkinPatient.id, exact: true }) })
        .filter({ has: reception.locator("strong").filter({ hasText: new RegExp("^Number " + waiting.number + " · ") }) });
      const settledCalendar = reception.getByRole("region", { name: "Daily appointments", exact: true })
        .filter({ has: reception.getByRole("status").filter({ hasText: /^(?:Appointments on this page: [1-9][0-9]*|No appointments match this date and filters\.)$/ }) })
        .filter({ hasNot: oldRow });
      await expect(settledCalendar.getByLabel("Cairo service date", { exact: true })).toHaveValue(today);
      await captureReviewState(reception, "u04-cross-day-confirmed", [
        ...changeWitnesses(reception, false, true),
        witness("confirmation", confirmed),
        witness("fresh-attendance", attendance),
        witness("close-change", reception.getByRole("button", { name: "Close changes", exact: true }), true),
      ], async () => {
        await expectConfirmedFacts(reception, moved);
        await expect(confirmed).toContainText("Status: Booked. Number: " + moved.number + ".");
        await expect(attendance).toBeVisible();
      });
      await switchLocale(reception, "ar");
      const arabicConfirmed = reception.getByRole("heading", { name: /تم نقل الموعد إلى/ });
      await captureReviewState(reception, "u04-cross-day-confirmed", [
        ...changeWitnesses(reception, true, true),
        witness("confirmation", arabicConfirmed),
        witness("fresh-attendance", reception.getByText("يجب تسجيل وصول المريض مرة أخرى في تاريخ الخدمة الجديد.", { exact: true })),
        witness("close-change", reception.getByRole("button", { name: "إغلاق التغييرات", exact: true }), true),
      ], async () => {
        await expectConfirmedFacts(reception, moved, "ar");
        await expect(arabicConfirmed).toContainText("الحالة: محجوز.");
        await expect(reception.getByText("يجب تسجيل وصول المريض مرة أخرى في تاريخ الخدمة الجديد.", { exact: true })).toBeVisible();
      });
      await switchLocale(reception, "en");
      await expect(settledCalendar.getByLabel("Cairo service date", { exact: true })).toHaveValue(today);
      await reception.getByRole("button", { name: "Close changes", exact: true }).press("Enter");
      await expect(reception.getByRole("heading", { name: "Change appointment", exact: true })).toHaveCount(0);
      await expect(reception.getByRole("heading", { name: "Appointments", exact: true })).toBeFocused();
      const queueToday = (await request<Queue>(reception,
        "/api/queue?date=" + today + "&lane=MAIN")).data;
      expect(queueToday.entries.map(entry => entry.appointment_id)).not.toContain(waiting.id);
      const listed = (await request<{ items: Appointment[] }>(reception,
        "/api/appointments?patient_id=" + checkinPatient.id + "&service_date=" + tomorrow + "&limit=25")).data;
      expect(listed.items.map(item => item.id)).toContain(waiting.id);
    }

    console.log("US4_PHASE urgent-same-day-move");
    {
      const urgent = await detailOf(reception, urgentId);
      const priceRevision = (await readPricing(reception)).data.price_revision;
      await openChange(reception, today, patientC, urgent.number);
      const form = moveForm(reception);
      await openSlotIn(form);
      await form.getByLabel("Reason", { exact: true }).fill("Synthetic U-04 urgent move");
      await expect(form.getByRole("button", { name: "Confirm move", exact: true })).toBeDisabled();
      await form.getByLabel("I confirm the patient is physically present now for this move.", { exact: true }).check();
      const response = await capturePost(reception, "/api/appointments/" + urgent.id + "/reschedule", async () => {
        await form.getByRole("button", { name: "Confirm move", exact: true }).click();
      });
      expect(response.status()).toBe(200);
      expect(response.request().postDataJSON()).toMatchObject({
        service_date: today, physical_presence_confirmed: true, expected_price_revision: priceRevision,
      });
      const movedUrgent = await detailOf(reception, urgent.id);
      expect(movedUrgent).toMatchObject({
        status: "Waiting", classification: "URGENT", net_egp: "150.00", service_date: today,
      });
      expect(movedUrgent.number).toBe(urgent.number);
      await expect(reception.getByRole("heading", { name: /Appointment moved to/ })).toBeFocused();
      await expectConfirmedFacts(reception, movedUrgent);
      await expect(reception.getByText("The patient must check in again on the new service date.", { exact: true })).toHaveCount(0);
    }

    console.log("US4_PHASE followup-reschedule");
    {
      const sourceD = await completedSource(owner, patientD);
      const completionD = sourceD.appointment.service_date;
      const bookedF = await followupBook(owner, sourceD.appointment.id, dayAfter(completionD, 1));
      // The Receptionist did not create this booking; a clean-session witness follows the extension.
      const freshControl = (await detailOf(reception, bookedF.id)).followup_control;
      expect(freshControl?.approved_deadline).toBe(dayAfter(completionD, 7));
      expect(freshControl?.current_extension).toBeNull();
      const approved = freshControl!.approved_deadline!;
      await openChange(reception, bookedF.service_date, patientD, bookedF.number);
      const form = moveForm(reception);
      const dateControl = form.getByLabel("New Cairo service date", { exact: true });
      const detailPath = origin + "/api/appointments/" + bookedF.id;
      const heldDetails: Array<() => void> = [];
      await reception.route(detailPath, async route => {
        if (route.request().method() !== "GET") return route.continue();
        await new Promise<void>(resolve => heldDetails.push(resolve));
        await route.continue().catch(() => undefined);
      });
      try {
        // Drive explicit valid dates: native month-segment ArrowUp can land on
        // an incomplete date (e.g. Dec 30 -> Jan 30 -> Feb 30), which the form
        // correctly ignores, so no superseding detail read would be issued.
        await dateControl.focus();
        await dateControl.fill(dayAfter(bookedF.service_date, 1));
        await expect.poll(() => heldDetails.length).toBe(1);
        const supersededFailed = reception.waitForEvent("requestfailed", request => request.url() === detailPath);
        await dateControl.fill(dayAfter(bookedF.service_date, 2));
        await expect.poll(() => heldDetails.length).toBe(2);
        await expect(dateControl).toHaveValue(dayAfter(bookedF.service_date, 2));
        await expect(dateControl).toBeFocused();
        await expect(form.getByRole("button", { name: "Confirm move", exact: true })).toBeDisabled();
        await expect(cancelForm(reception).getByRole("button", { name: "Confirm cancellation", exact: true })).toBeDisabled();
        await supersededFailed;
        // Release the newer response first: the superseded one must not win.
        const newestAnswered = reception.waitForResponse(reply => reply.url() === detailPath && reply.request().method() === "GET");
        heldDetails[1]!();
        await newestAnswered;
        await expect(reception.getByText("Loading appointment details…", { exact: true })).toHaveCount(0);
        heldDetails[0]!();
        await expect(dateControl).toBeFocused();
      } finally {
        heldDetails.forEach(release => release());
        await reception.unroute(detailPath);
      }
      // A real, unextended claim cannot move beyond its frozen deadline, but can still be cancelled.
      await dateControl.fill(dayAfter(approved, 2));
      await expect(dateControl).toBeFocused();
      await expect(dateControl).toHaveValue(dayAfter(approved, 2));
      await openSlotIn(form);
      await form.getByLabel("Reason", { exact: true }).fill("Synthetic U-04 outside deadline");
      await expect(form.getByText("Current follow-up evidence is unavailable. Refresh the details before moving this appointment.", { exact: true })).toBeVisible();
      await expect(form.getByRole("button", { name: "Confirm move", exact: true })).toBeDisabled();
      await cancelForm(reception).getByLabel("Reason", { exact: true }).fill("Synthetic U-04 cancellation eligibility");
      await expect(cancelForm(reception).getByRole("button", { name: "Confirm cancellation", exact: true })).toBeEnabled();
      await form.getByLabel("New Cairo service date", { exact: true }).fill(approved);
      await expect(form.getByText(/Frozen follow-up deadline:/)).toBeVisible();
      const withinSlots = (await request<Slots>(reception, "/api/slots?service_date=" + approved)).data;
      await openSlotIn(form);
      await form.getByLabel("Reason", { exact: true }).fill("Synthetic U-04 follow-up move");
      let response = await capturePost(reception, "/api/appointments/" + bookedF.id + "/reschedule", async () => {
        await form.getByRole("button", { name: "Confirm move", exact: true }).click();
      });
      expect(response.status()).toBe(200);
      let body = response.request().postDataJSON();
      expect(body).toEqual({
        service_date: approved, reason: "Synthetic U-04 follow-up move",
        expected_appointment_revision: bookedF.revision, expected_schedule_revision: withinSlots.schedule_revision,
        ...(withinSlots.capacity_revision !== undefined ? { expected_capacity_revision: withinSlots.capacity_revision } : {}),
        expected_claim_revision: freshControl!.claim_revision,
        expected_source_decision_revision: freshControl!.source_decision_revision,
        expected_visit_revision: freshControl!.visit_revision,
        expected_followup_revision: freshControl!.followup_revision,
        expected_authorization_revision: freshControl!.authorization_revision,
      });
      const confirmedWithinDeadline = await detailOf(reception, bookedF.id);
      expect(confirmedWithinDeadline).toMatchObject({ status: "Booked", service_date: approved });
      await expect(reception.getByRole("heading", { name: /Appointment moved to/ })).toBeFocused();
      await expectConfirmedFacts(reception, confirmedWithinDeadline);

      const extendedDeadline = dayAfter(approved, 3);
      const current = await detailOf(owner, bookedF.id);
      const control = current.followup_control!;
      const extension = await request<{ event_id: string; extended_deadline: string }>(owner,
        "/api/visits/" + sourceD.visitId + "/extend-followup", "POST", {
          appointment_id: bookedF.id, extended_deadline: extendedDeadline, reason: "Synthetic U-04 extension",
          expected_source_decision_revision: control.source_decision_revision,
          expected_visit_revision: control.visit_revision, expected_followup_revision: control.followup_revision,
          expected_claim_revision: control.claim_revision,
          expected_authorization_revision: control.authorization_revision,
          expected_appointment_revision: current.revision,
        }, 201);
      const moved = await detailOf(reception, bookedF.id);
      await openChange(reception, approved, patientD, moved.number);
      const extendedForm = moveForm(reception);
      const extendedTo = dayAfter(approved, 2);
      await extendedForm.getByLabel("New Cairo service date", { exact: true }).fill(extendedTo);
      await expect(extendedForm.getByText(/Current extension until:/)).toBeVisible();
      const extendedSlots = (await request<Slots>(reception, "/api/slots?service_date=" + extendedTo)).data;
      await openSlotIn(extendedForm);
      await extendedForm.getByLabel("Reason", { exact: true }).fill("Synthetic U-04 extended move");
      await expect(extendedForm.getByRole("button", { name: "Confirm move", exact: true })).toBeEnabled();
      await captureReviewState(reception, "u04-followup-move-ready", moveWitnesses(extendedForm, false, "ready"), async () => {
        await expect(extendedForm.getByText(/Frozen follow-up deadline:/)).toBeVisible();
        await expect(extendedForm.getByLabel("New Cairo service date", { exact: true })).toHaveValue(extendedTo);
        await expect(extendedForm.getByLabel("Reason", { exact: true })).toHaveValue("Synthetic U-04 extended move");
        await expect(extendedForm.getByRole("radio", { name: "Open day · no fixed time" })).toBeChecked();
        await expect(extendedForm.getByRole("button", { name: "Confirm move", exact: true })).toBeEnabled();
      });
      await switchLocale(reception, "ar");
      const arabicMove = reception.locator("form", { has: reception.getByRole("heading", { name: "نقل الموعد", exact: true }) });
      await expect(arabicMove.getByText(/الموعد النهائي المجمد للمتابعة:/)).toBeVisible();
      await expect(arabicMove.getByLabel("تاريخ القاهرة الجديد", { exact: true })).toHaveValue(extendedTo);
      await expect(arabicMove.getByLabel("السبب", { exact: true })).toHaveValue("Synthetic U-04 extended move");
      await expect(arabicMove.getByRole("button", { name: "تأكيد النقل", exact: true })).toBeEnabled();
      await captureReviewState(reception, "u04-followup-move-ready", moveWitnesses(arabicMove, true, "ready"), async () => {
        await expect(arabicMove.getByText(/الموعد النهائي المجمد للمتابعة:/)).toBeVisible();
        await expect(arabicMove.getByLabel("تاريخ القاهرة الجديد", { exact: true })).toHaveValue(extendedTo);
        await expect(arabicMove.getByLabel("السبب", { exact: true })).toHaveValue("Synthetic U-04 extended move");
        await expect(arabicMove.getByRole("radio", { name: "يوم مفتوح · دون وقت محدد" })).toBeChecked();
        await expect(arabicMove.getByRole("button", { name: "تأكيد النقل", exact: true })).toBeEnabled();
      });
      await switchLocale(reception, "en");
      await expect(extendedForm.getByRole("button", { name: "Confirm move", exact: true })).toBeEnabled();
      const staleControl = moved.followup_control!;
      const staleMoveBody = {
        service_date: extendedTo, reason: "Synthetic U-04 extended move",
        expected_appointment_revision: moved.revision, expected_schedule_revision: extendedSlots.schedule_revision,
        ...(extendedSlots.capacity_revision !== undefined ? { expected_capacity_revision: extendedSlots.capacity_revision } : {}),
        expected_claim_revision: staleControl.claim_revision,
        expected_source_decision_revision: staleControl.source_decision_revision,
        expected_visit_revision: staleControl.visit_revision,
        expected_followup_revision: staleControl.followup_revision,
        expected_authorization_revision: staleControl.authorization_revision,
        extension_event_id: extension.data.event_id,
      };
      const updatedExtension = await request<{ event_id: string; extended_deadline: string }>(owner,
        "/api/visits/" + sourceD.visitId + "/extend-followup", "POST", {
          appointment_id: bookedF.id, extended_deadline: dayAfter(extendedDeadline, 1), reason: "Synthetic U-04 updated extension",
          expected_source_decision_revision: staleControl.source_decision_revision,
          expected_visit_revision: staleControl.visit_revision, expected_followup_revision: staleControl.followup_revision,
          expected_claim_revision: staleControl.claim_revision,
          expected_authorization_revision: staleControl.authorization_revision,
          expected_appointment_revision: moved.revision,
        }, 201);
      const beforeRejectedMove = await detailOf(reception, bookedF.id);
      expect(beforeRejectedMove.followup_control!.authorization_revision).toBeGreaterThan(staleControl.authorization_revision);
      console.log("US4_PHASE fresh-followup-session");
      const expectedDetail = await detailOf(owner, bookedF.id);
      const expectedControl = expectedDetail.followup_control!;
      const previousActor = (await request<Session>(reception, "/api/session")).data;
      // No storage state or mutation receipt is imported into this new context.
      const freshContext = await browser.newContext({ baseURL: origin, locale: "en-US" });
      try {
        const fresh = await freshContext.newPage();
        await fresh.goto("/auth/login");
        await request(fresh, "/api/session", "GET", undefined, 401);
        await request(fresh, "/api/auth/login", "POST", { email: receptionEmail, password });
        try {
          const actor = (await request<Session>(fresh, "/api/session")).data;
          expect(actor.id === previousActor.id && actor.organization_id === session.organization_id &&
            actor.role === "RECEPTIONIST" && !actor.operational_manager && actor.revision === previousActor.revision).toBe(true);
          expect(/^[0-9a-f]{64}$/.test(actor.session_marker) && actor.session_marker !== previousActor.session_marker).toBe(true);
          const freshDetail = await detailOf(fresh, bookedF.id);
          expect(freshDetail).toEqual(beforeRejectedMove);
          expect(freshDetail).toMatchObject({ id: bookedF.id, revision: expectedDetail.revision,
            status: "Booked", service_type: "FOLLOW_UP", service_date: approved,
            followup_control: {
              approved_deadline: dayAfter(completionD, 7),
              current_extension: { event_id: updatedExtension.data.event_id, extended_deadline: dayAfter(extendedDeadline, 1) },
              claim_revision: expectedControl.claim_revision, authorization_revision: expectedControl.authorization_revision,
              source_decision_revision: expectedControl.source_decision_revision, visit_revision: expectedControl.visit_revision,
              followup_revision: expectedControl.followup_revision,
            },
          });
          expect([expectedDetail.revision, expectedControl.claim_revision, expectedControl.authorization_revision,
            expectedControl.source_decision_revision, expectedControl.visit_revision, expectedControl.followup_revision]
            .every(value => Number.isSafeInteger(value) && value >= 0)).toBe(true);
        } finally {
          await request(fresh, "/api/auth/logout", "POST");
          await request(fresh, "/api/session", "GET", undefined, 401);
        }
      } finally {
        await freshContext.close();
      }
      console.log("US4_FRESH_FOLLOWUP_SESSION_PASS");
      const rejected = await capturePost(reception, "/api/appointments/" + bookedF.id + "/reschedule", async () => {
        await extendedForm.getByRole("button", { name: "Confirm move", exact: true }).click();
      });
      expect(rejected.status()).toBe(409);
      expect(rejected.request().postDataJSON()).toEqual(staleMoveBody);
      expect(await rejected.json()).toMatchObject({ error: { code: "STALE_REVISION" } });
      await expect(reception.getByText("Change not confirmed. Refresh the details and reconfirm the intended change.", { exact: true })).toBeVisible();
      expect(await detailOf(reception, bookedF.id)).toEqual(beforeRejectedMove);
      await expect(extendedForm.getByRole("button", { name: "Confirm move", exact: true })).toBeDisabled();
      await expect(extendedForm.getByLabel("Reason", { exact: true })).toHaveValue("");
      await expect(extendedForm.getByRole("radio", { name: "Open day · no fixed time" })).not.toBeChecked();
      await expect(extendedForm.getByLabel("New Cairo service date", { exact: true })).toHaveValue(extendedTo);
      await captureReviewState(reception, "u04-followup-refresh", refreshWitnesses(reception, extendedForm, false), async () => {
        await expect(extendedForm.getByLabel("Reason", { exact: true })).toHaveValue("");
        await expect(extendedForm.getByRole("radio", { name: "Open day · no fixed time" })).not.toBeChecked();
        await expect(extendedForm.getByLabel("New Cairo service date", { exact: true })).toHaveValue(extendedTo);
        await expect(extendedForm.getByRole("button", { name: "Confirm move", exact: true })).toBeDisabled();
      });
      await switchLocale(reception, "ar");
      await expect(arabicMove.getByLabel("السبب", { exact: true })).toHaveValue("");
      await expect(arabicMove.getByRole("button", { name: "تأكيد النقل", exact: true })).toBeDisabled();
      await captureReviewState(reception, "u04-followup-refresh", refreshWitnesses(reception, arabicMove, true), async () => {
        await expect(arabicMove.getByLabel("السبب", { exact: true })).toHaveValue("");
        await expect(arabicMove.getByRole("radio", { name: "يوم مفتوح · دون وقت محدد" })).not.toBeChecked();
        await expect(arabicMove.getByLabel("تاريخ القاهرة الجديد", { exact: true })).toHaveValue(extendedTo);
        await expect(arabicMove.getByRole("button", { name: "تأكيد النقل", exact: true })).toBeDisabled();
      });
      await switchLocale(reception, "en");
      await openSlotIn(extendedForm);
      await extendedForm.getByLabel("Reason", { exact: true }).fill("Synthetic U-04 extended move");
      const refreshedControl = beforeRejectedMove.followup_control!;
      expect(refreshedControl.current_extension?.event_id).toBe(updatedExtension.data.event_id);
      await expect(extendedForm.getByRole("button", { name: "Confirm move", exact: true })).toBeEnabled();
      await captureReviewState(reception, "u04-followup-reconfirmed", moveWitnesses(extendedForm, false, "reconfirmed"), async () => {
        await expect(extendedForm.getByLabel("Reason", { exact: true })).toHaveValue("Synthetic U-04 extended move");
        await expect(extendedForm.getByRole("radio", { name: "Open day · no fixed time" })).toBeChecked();
        await expect(extendedForm.getByRole("button", { name: "Confirm move", exact: true })).toBeEnabled();
      });
      await switchLocale(reception, "ar");
      await expect(arabicMove.getByLabel("السبب", { exact: true })).toHaveValue("Synthetic U-04 extended move");
      await expect(arabicMove.getByRole("button", { name: "تأكيد النقل", exact: true })).toBeEnabled();
      await captureReviewState(reception, "u04-followup-reconfirmed", moveWitnesses(arabicMove, true, "reconfirmed"), async () => {
        await expect(arabicMove.getByLabel("السبب", { exact: true })).toHaveValue("Synthetic U-04 extended move");
        await expect(arabicMove.getByRole("radio", { name: "يوم مفتوح · دون وقت محدد" })).toBeChecked();
        await expect(arabicMove.getByRole("button", { name: "تأكيد النقل", exact: true })).toBeEnabled();
      });
      await switchLocale(reception, "en");
      response = await capturePost(reception, "/api/appointments/" + bookedF.id + "/reschedule", async () => {
        await extendedForm.getByRole("button", { name: "Confirm move", exact: true }).click();
      });
      expect(response.status()).toBe(200);
      expect(response.request().postDataJSON()).toEqual({
        ...staleMoveBody, expected_appointment_revision: beforeRejectedMove.revision,
        expected_claim_revision: refreshedControl.claim_revision,
        expected_source_decision_revision: refreshedControl.source_decision_revision,
        expected_visit_revision: refreshedControl.visit_revision,
        expected_followup_revision: refreshedControl.followup_revision,
        expected_authorization_revision: refreshedControl.authorization_revision,
        extension_event_id: updatedExtension.data.event_id,
      });
      expect(await response.request().headerValue("Idempotency-Key") === await rejected.request().headerValue("Idempotency-Key")).toBe(false);
      const confirmedExtension = await detailOf(reception, bookedF.id);
      expect(confirmedExtension).toMatchObject({ status: "Booked", service_date: extendedTo });
      await expect(reception.getByRole("heading", { name: /Appointment moved to/ })).toBeFocused();
      await expectConfirmedFacts(reception, confirmedExtension);
    }

    console.log("US4_PHASE waiting-followup-cancel");
    {
      const waiting = await detailOf(reception, routineFollowupId);
      expect(waiting).toMatchObject({ status: "Waiting", service_type: "FOLLOW_UP", service_date: routineDate, lane: "MAIN" });
      const control = waiting.followup_control!;
      const detailRoute = origin + "/api/appointments/" + waiting.id;
      let omittedReads = 0;
      // Compatibility-negative UI witness: remove only the additive deadline from the real synthetic GET.
      await reception.route(detailRoute, async route => {
        expect(route.request().method()).toBe("GET");
        const upstream = await route.fetch();
        expect(upstream.status()).toBe(200);
        const payload = await upstream.json() as Envelope<Appointment>;
        const { approved_deadline: omitted, ...retained } = payload.data.followup_control!;
        expect(omitted).toBe(control.approved_deadline);
        omittedReads++;
        await route.fulfill({ response: upstream, json: { ...payload, data: { ...payload.data, followup_control: retained } } });
      });
      try {
        await openChange(reception, routineDate, patientB, waiting.number);
        const form = moveForm(reception);
        await form.getByLabel("New Cairo service date", { exact: true }).fill(dayAfter(routineDate, 1));
        await openSlotIn(form);
        await form.getByLabel("Reason", { exact: true }).fill("Synthetic U-04 missing deadline");
        await expect(form.getByText("Current follow-up evidence is unavailable. Refresh the details before moving this appointment.", { exact: true })).toBeVisible();
        await expect(form.getByRole("button", { name: "Confirm move", exact: true })).toBeDisabled();
        await cancelForm(reception).getByLabel("Reason", { exact: true }).fill("Synthetic U-04 cancellation eligibility");
        await expect(cancelForm(reception).getByRole("button", { name: "Confirm cancellation", exact: true })).toBeEnabled();
        expect(omittedReads).toBeGreaterThan(0);
      } finally {
        await reception.unroute(detailRoute);
      }
      expect(await detailOf(reception, waiting.id)).toEqual(waiting);
      // Restore authoritative reads before the single real cancellation of the existing Waiting claim.
      const queuePath = "/api/queue?date=" + routineDate + "&lane=MAIN";
      const queue = (await request<Queue & { queue_day_id: string; queue_day_revision: number; service_date: string; lane: string }>(reception, queuePath)).data;
      expect(queue).toMatchObject({ service_date: routineDate, lane: "MAIN" });
      expect(queue.queue_day_id).toBeTruthy();
      expect(queue.queue_day_revision).toBeGreaterThan(0);
      expect(queue.entries.map(entry => entry.appointment_id)).toContain(waiting.id);
      await openChange(reception, routineDate, patientB, waiting.number);
      const form = cancelForm(reception);
      await form.getByLabel("Reason", { exact: true }).fill("Synthetic U-04 Waiting follow-up cancellation");
      const response = await capturePost(reception, "/api/appointments/" + waiting.id + "/cancel", () =>
        form.getByRole("button", { name: "Confirm cancellation", exact: true }).click());
      expect(response.status()).toBe(200);
      expect(response.request().postDataJSON()).toEqual({
        reason: "Synthetic U-04 Waiting follow-up cancellation", expected_appointment_revision: waiting.revision,
        expected_queue_day_revision: queue.queue_day_revision, expected_claim_revision: control.claim_revision,
        expected_source_revision: control.source_decision_revision, expected_authorization_revision: control.authorization_revision,
      });
      await expect(reception.getByRole("heading", { name: "Appointment cancelled. No replacement was created.", exact: true })).toBeVisible();
      const cancelled = await detailOf(reception, waiting.id);
      expect(cancelled).toMatchObject({ status: "Cancelled", revision: waiting.revision + 1, service_date: waiting.service_date, number: waiting.number });
      await expectConfirmedFacts(reception, cancelled);
      expect((await request<Queue>(reception, queuePath)).data.entries.map(entry => entry.appointment_id)).not.toContain(waiting.id);
    }
  } finally {
    await ownerContext.close().catch(() => undefined);
    await receptionContext.close().catch(() => undefined);
  }
});
