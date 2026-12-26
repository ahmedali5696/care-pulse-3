// One isolated headed browser session for a native review role.
// Commands are JSON files dropped into <workDir>/cmd; results land in <workDir>/out.
import { createRequire } from "node:module";
import { existsSync, mkdirSync, readdirSync, readFileSync, unlinkSync, writeFileSync, appendFileSync } from "node:fs";
import { createHash, randomUUID } from "node:crypto";
import { collectSessionSecrets, sanitizeAriaSnapshot, sanitizeMetricsUrl, sanitizePrivacySurface } from "./lib/privacy-surface.mjs";
import { createFailNextHandler, isFailNextPath } from "./lib/fail-next.mjs";
import { diagnosticEntry, safeErrorCode, safeErrorName } from "./lib/diagnostics.mjs";

const require = createRequire(new URL("../../apps/web/package.json", import.meta.url));
const { chromium } = require("@playwright/test");

const [role, marker, workDir] = process.argv.slice(2);
if (!/^(OWNER|RECEPTIONIST)$/.test(role ?? "") || !marker || !workDir) {
  throw new Error("usage: node session.mjs <OWNER|RECEPTIONIST> <marker> <workDir>");
}
// Both role credentials arrive by environment only (never argv, command JSON
// or logs) so either role's material is refused before a reply serializes
// into staging. Missing own or peer material fails closed at startup.
const sessionSecrets = collectSessionSecrets(process.env, marker);
const cmdDir = workDir + "/cmd";
const outDir = workDir + "/out";
mkdirSync(cmdDir, { recursive: true });
mkdirSync(outDir, { recursive: true });
writeFileSync(workDir + "/state.json", JSON.stringify({ pid: process.pid, marker, role, ready: false }));

const origin = "http://127.0.0.1:3000";
const mailOrigin = "http://127.0.0.1:8025";
const transport = "http://127.0.0.1:13000";
const eventsFile = workDir + "/events.jsonl";
const log = line => appendFileSync(eventsFile, JSON.stringify({ at: new Date().toISOString(), ...line }) + "\n");
const redact = value => {
  let text = String(value);
  const values = sessionSecrets.credentials.flatMap(({ email, password }) => [password, email]);
  for (const secret of [...values, marker]) {
    if (secret) text = text.split(secret).join("[redacted]");
  }
  return text;
};
// Privacy-safe exit diagnostics: lifecycle stages, status codes and error
// names only; never bodies, headers, URLs beyond the armed pattern, or
// credentials. Written synchronously so a dying driver still leaves evidence.
const diagnosticsFile = workDir + "/exit-diagnostics.jsonl";
const diagnose = entry => {
  try {
    const clean = diagnosticEntry(entry, { at: new Date().toISOString(), role, pid: process.pid });
    appendFileSync(diagnosticsFile, JSON.stringify(clean) + "\n");
  } catch { /* diagnostics must never mask the fault */ }
};
const fatalDiagnose = (event, error) => {
  diagnose({ event, errorName: safeErrorName(error), errorCode: safeErrorCode(error) });
  process.exit(1);
};
process.on("unhandledRejection", error => fatalDiagnose("unhandled-rejection", error));
process.on("uncaughtException", error => fatalDiagnose("uncaught-exception", error));

const browser = await chromium.launch({
  headless: false,
  args: [
    `--native-review-session=${marker}`,
    "--window-size=1280,800",
    "--host-resolver-rules=MAP 127.0.0.1:3000 127.0.0.1:13000",
  ],
  ...(existsSync(chromium.executablePath()) ? {} : { channel: "chrome" }),
});
const context = await browser.newContext({ locale: "en-US", serviceWorkers: "block", viewport: null });
await context.route("**/*", route =>
  [origin, mailOrigin].includes(new URL(route.request().url()).origin) ? route.continue() : route.abort());
const page = await context.newPage();
browser.on("disconnected", () => diagnose({ event: "browser-disconnected" }));
context.on("close", () => diagnose({ event: "context-close" }));
page.on("crash", () => diagnose({ event: "page-crash" }));
page.on("close", () => diagnose({ event: "page-close" }));
const consoleErrors = [];
page.on("console", message => { if (message.type() === "error") consoleErrors.push(message.text()); });
page.on("pageerror", error => consoleErrors.push(String(error)));
const networkLog = [];
const logNetwork = (entry) => { if (entry.url.includes("/api/")) networkLog.push(entry); };
page.on("request", request => logNetwork({ event: "request", method: request.method(), url: request.url() }));
page.on("response", response => logNetwork({ event: "response", status: response.status(), url: response.url() }));
page.on("requestfailed", request => logNetwork({ event: "failed", url: request.url(), error: request.failure()?.errorText }));
await page.goto(origin + "/auth/login");
await (await context.newPage()).goto(mailOrigin);
await page.bringToFront();
writeFileSync(workDir + "/state.json", JSON.stringify({ pid: process.pid, marker, role, ready: true }));

const metricsExpression = () => ({
  url: location.href, // sanitized before serialization below
  title: document.title,
  lang: document.documentElement.lang,
  dir: document.documentElement.dir,
  devicePixelRatio: window.devicePixelRatio,
  zoomPercent: Math.round(window.devicePixelRatio * 100),
  innerWidth: window.innerWidth,
  innerHeight: window.innerHeight,
  scrollWidth: document.documentElement.scrollWidth,
  clientWidth: document.documentElement.clientWidth,
  horizontalOverflow: document.documentElement.scrollWidth > document.documentElement.clientWidth,
});

async function sessionInfo() {
  return page.evaluate(async () => {
    const response = await fetch("/api/session", { cache: "no-store" });
    if (!response.ok) return { status: response.status };
    const body = await response.json();
    return {
      status: response.status,
      role: body.data?.role,
      operational_manager: body.data?.operational_manager,
      organization_id: body.data?.organization_id,
    };
  });
}

async function protectedFetch(command) {
  return page.evaluate(async ({ path, method, body }) => {
    const session = await fetch("/api/session", { cache: "no-store" });
    if (!session.ok) return { status: session.status, json: null };
    const marker = (await session.json()).data?.session_marker;
    const headers = { "X-Requested-With": "XMLHttpRequest", "X-CarePulse-Expected-Session": marker };
    if (method !== "GET") headers["Idempotency-Key"] = crypto.randomUUID();
    if (body) headers["Content-Type"] = "application/json";
    const response = await fetch(path, {
      method, credentials: "same-origin", cache: "no-store", headers,
      ...(body ? { body: JSON.stringify(body) } : {}),
    });
    return { status: response.status, json: await response.json().catch(() => null) };
  }, { path: command.path, method: command.method, body: command.body ?? null });
}

function allowedApi(method, path) {
  if (method === "GET") {
    return /^\/api\/(session|queue|settings\/admission|settings\/schedule|settings\/pricing|slots|appointments|visits|patients)(\/|\?|$)/.test(path);
  }
  if (method === "PATCH") return path === "/api/settings/admission" || path === "/api/queue/capacity";
  if (method === "POST") {
    return path === "/api/appointments" || path === "/api/patients" || path === "/api/queue/pause" || path === "/api/queue/admission-confirmations" || /^\/api\/appointments\/[0-9a-f-]{36}\/check-in$/.test(path) || /^\/api\/queue\/admission-confirmations\/[0-9a-f-]{36}\/revoke$/.test(path);
  }
  return false;
}

let failNextState = { stage: "not-armed", forwardedStatus: null, replaced: false };

for (;;) {
  const files = readdirSync(cmdDir).filter(file => file.endsWith(".json")).sort();
  if (!files.length) { await new Promise(resolve => setTimeout(resolve, 250)); continue; }
  const file = files[0];
  let command;
  try {
    command = JSON.parse(readFileSync(cmdDir + "/" + file, "utf8").replace(/^\uFEFF/, ""));
  } catch (error) {
    writeFileSync(outDir + "/" + file, JSON.stringify({ ok: false, error: "bad command file" }));
    unlinkSync(cmdDir + "/" + file);
    continue;
  }
  let result;
  try {
    switch (command.cmd) {
      case "goto":
        await page.goto(origin + command.path, { waitUntil: "load" });
        result = { url: page.url() };
        break;
      case "setLocale":
        await context.addCookies([{ name: "NEXT_LOCALE", value: command.locale, url: origin }]);
        result = { locale: command.locale };
        break;
      case "setViewport":
        await page.setViewportSize({ width: command.width, height: command.height });
        result = { width: command.width, height: command.height };
        break;
      case "waitFor":
        await page.locator(command.selector).first().waitFor({ state: "visible", timeout: command.timeout ?? 60000 });
        result = { selector: command.selector };
        break;
      case "waitText":
        await page.getByText(command.text, { exact: command.exact !== false }).first()
          .waitFor({ state: "visible", timeout: command.timeout ?? 20000 });
        result = { text: command.text };
        break;
      case "click":
        await page.locator(command.selector).first().click();
        result = { selector: command.selector };
        break;
      case "clickText": {
        const wanted = [command.en, command.ar].filter(Boolean);
        const candidates = page.locator("button, a, [role=button], [role=link]");
        const total = await candidates.count();
        let clicked = false;
        for (let index = 0; index < total && !clicked; index++) {
          const element = candidates.nth(index);
          if (!(await element.isVisible())) continue;
          const text = (await element.innerText()).trim();
          if (wanted.includes(text)) { await element.click(); clicked = true; result = { text }; }
        }
        if (!clicked) throw new Error("no visible control with requested text");
        break;
      }
      case "fill":
        await page.locator(command.selector).first().fill(command.value);
        result = { selector: command.selector, length: String(command.value).length };
        break;
      case "press":
        await page.keyboard.press(command.key);
        result = { key: command.key };
        break;
      case "bringToFront":
        await page.bringToFront();
        result = { front: true };
        break;
      case "focus":
        await page.locator(command.selector).first().focus();
        result = { selector: command.selector };
        break;
      case "focusInfo":
        result = await page.evaluate(() => {
          const element = document.activeElement;
          if (!element) return { tag: null };
          const text = value => (value ?? "").replace(/\s+/g, " ").trim().slice(0, 240);
          const domPath = node => {
            const parts = [];
            for (let current = node; current && current.nodeType === 1 && current !== document.documentElement; current = current.parentElement) {
              const index = current.parentElement ? Array.prototype.indexOf.call(current.parentElement.children, current) + 1 : 1;
              parts.unshift(current.tagName.toLowerCase() + ":nth-child(" + index + ")");
            }
            return parts.join(">").slice(0, 400);
          };
          return {
            tag: element.tagName, id: element.id || null, role: element.getAttribute("role"),
            domPath: domPath(element),
            ariaLabel: element.getAttribute("aria-label"), type: element.getAttribute("type") || null,
            value: "value" in element ? text(element.value) : null, text: text(element.textContent),
            headingLevel: element.getAttribute("aria-level") ||
              (element.tagName === "H1" ? "1" : element.tagName === "H2" ? "2" : element.tagName === "H3" ? "3" : null),
            label: element.labels?.[0]?.textContent?.trim() || null,
          };
        });
        break;
      case "speechWitness": {
        // Structural witness only: presence booleans for the expected cues
        // plus focus identity. Live-region text is read in memory and never
        // serialized, so patient/credential text cannot enter evidence.
        const cues = Array.isArray(command.cues) ? command.cues.filter(cue => typeof cue === "string").slice(0, 8) : [];
        result = await page.evaluate(async cuesToFind => {
          const domPath = node => {
            const parts = [];
            for (let current = node; current && current.nodeType === 1 && current !== document.documentElement; current = current.parentElement) {
              const index = current.parentElement ? Array.prototype.indexOf.call(current.parentElement.children, current) + 1 : 1;
              parts.unshift(current.tagName.toLowerCase() + ":nth-child(" + index + ")");
            }
            return parts.join(">").slice(0, 400);
          };
          const readStatuses = () =>
            [...document.querySelectorAll('[role="status"],[role="alert"]')]
              .map(element => (element.innerText ?? "").trim())
              .filter(Boolean);
          const cuesRendered = statuses => cuesToFind.every(cue => statuses.some(text => text.includes(cue)));
          // Announcement rendering is asynchronous; poll briefly so the
          // witness is synchronized with the outcome it accompanies.
          let statuses = readStatuses();
          const deadline = Date.now() + 3000;
          while (!cuesRendered(statuses) && Date.now() < deadline) {
            await new Promise(resolve => setTimeout(resolve, 200));
            statuses = readStatuses();
          }
          const active = document.activeElement;
          const alertCount = [...document.querySelectorAll('[role="alert"]')]
            .map(element => (element.innerText ?? "").trim())
            .filter(Boolean).length;
          return {
            path: location.pathname,
            lang: document.documentElement.lang,
            dir: document.documentElement.dir,
            statusCount: statuses.length,
            alertCount,
            cuePresent: cuesToFind.map(cue => statuses.some(text => text.includes(cue))),
            focusTag: active?.tagName ?? null,
            focusRole: active?.getAttribute?.("role") ?? null,
            focusDomPath: active ? domPath(active) : null,
          };
        }, cues);
        break;
      }
      case "text":
        result = { text: (await page.locator(command.selector).first().innerText()).trim() };
        break;
      case "elements": {
        const locator = page.locator(command.selector);
        const total = await locator.count();
        const items = [];
        for (let index = 0; index < total; index++) {
          const element = locator.nth(index);
          const meta = await element.evaluate(node => {
            const domPath = current => {
              const parts = [];
              for (let cursor = current; cursor && cursor.nodeType === 1 && cursor !== document.documentElement; cursor = cursor.parentElement) {
                const position = cursor.parentElement ? Array.prototype.indexOf.call(cursor.parentElement.children, cursor) + 1 : 1;
                parts.unshift(cursor.tagName.toLowerCase() + ":nth-child(" + position + ")");
              }
              return parts.join(">").slice(0, 400);
            };
            return { tag: node.tagName, id: node.id || null, domPath: domPath(node) };
          }).catch(() => ({ tag: null, id: null, domPath: null }));
          items.push({
            tag: meta.tag, id: meta.id, domPath: meta.domPath,
            text: (await element.innerText().catch(() => "")).replace(/\s+/g, " ").trim().slice(0, 200),
            disabled: await element.isDisabled().catch(() => null),
            ariaLabel: await element.getAttribute("aria-label"),
            visible: await element.isVisible().catch(() => false),
          });
        }
        result = { items };
        break;
      }
      case "count":
        result = { count: await page.locator(command.selector).count() };
        break;
      case "metrics": {
        const metrics = await page.evaluate(metricsExpression);
        result = { ...metrics, url: sanitizeMetricsUrl(metrics.url) };
        break;
      }
      case "aria": {
        // Withhold a leaking snapshot here: the reply is archived in staging
        // before PowerShell could reject it.
        const snapshot = await page.locator("body").ariaSnapshot();
        result = sanitizeAriaSnapshot(snapshot, sessionSecrets);
        break;
      }
      case "shot":
        await page.screenshot({ path: command.path });
        result = { path: command.path };
        break;
      case "sessionInfo":
        result = await sessionInfo();
        break;
      case "sessionIdentity": {
        const identity = await page.evaluate(async () => {
          const response = await fetch("/api/session", { cache: "no-store" });
          if (!response.ok) return { status: response.status };
          const body = await response.json();
          const data = body.data ?? {};
          return {
            status: response.status, staffId: data.id, organizationId: data.organization_id,
            role: data.role, operationalManager: data.operational_manager, marker: data.session_marker,
          };
        });
        let markerFingerprint = null;
        if (typeof identity.marker === "string") {
          markerFingerprint = createHash("sha256").update("carepulse:nrr:" + identity.marker).digest("hex");
        }
        delete identity.marker;
        result = { ...identity, markerFingerprint };
        break;
      }
      case "privacySurface": {
        // Classify in memory and serialize only flags: the reply is archived
        // in private staging before PowerShell decides, so a refused proof
        // link or visible credential must never be written there.
        const raw = await page.evaluate(() => {
          const present = selector => [...document.querySelectorAll(selector)].some(element => element.value);
          return {
            url: location.href, path: location.pathname,
            text: (document.body?.innerText ?? "").slice(0, 200000),
            passwordPresent: present("input[type=password]"),
            emailPresent: present("input[type=email]"),
          };
        });
        result = sanitizePrivacySurface(raw, sessionSecrets);
        break;
      }
      case "failNext": {
        if (!isFailNextPath(command.pathContains) || command.method !== "POST") {
          throw new Error("failNext path or method not allowed");
        }
        const pattern = "**" + command.pathContains;
        failNextState = { stage: "armed", forwardedStatus: null, replaced: false };
        const handler = createFailNextHandler({
          method: command.method, origin, fetchOrigin: transport,
          onEvent: event => {
            failNextState = {
              stage: event.stage,
              forwardedStatus: event.stage === "forwarded" ? event.status : failNextState.forwardedStatus,
              replaced: event.stage === "replaced" ? true : failNextState.replaced,
            };
            log({ event: "failNext", ...event }); diagnose({ event: "failNext", ...event });
          },
        });
        await page.route(pattern, handler);
        diagnose({ event: "failNext", stage: "armed", method: command.method });
        result = { armed: pattern, method: command.method };
        break;
      }
      case "failNextState":
        result = { ...failNextState };
        break;
      case "login": {
        if (!process.env.CP_NR_EMAIL || !process.env.CP_NR_PASSWORD) throw new Error("credential environment missing");
        await page.goto(origin + "/auth/login", { waitUntil: "load" });
        await page.locator('input[type="email"]').first().fill(process.env.CP_NR_EMAIL);
        await page.locator('input[type="password"]').first().fill(process.env.CP_NR_PASSWORD);
        await page.locator('button[type="submit"]').first().click();
        try {
          await page.waitForURL(url => !url.pathname.startsWith("/auth/login"), { timeout: 25000 });
        } catch (error) {
          // No screenshot here: a failed login may still show typed credential material.
          const bodyText = (await page.locator("body").innerText().catch(() => "")).replace(/\s+/g, " ").slice(0, 600);
          throw new Error(redact(error?.message ?? error) + " | page: " + redact(bodyText));
        }
        result = await sessionInfo();
        break;
      }
      case "api":
        if (!allowedApi(command.method ?? "GET", command.path)) throw new Error("api path not allowed");
        result = await protectedFetch({ path: command.path, method: command.method ?? "GET", body: command.body });
        break;
      case "consoleErrors":
        result = { errors: [...consoleErrors] };
        break;
      case "networkLog":
        result = { entries: [...networkLog] };
        break;
      case "consoleClear":
        consoleErrors.length = 0;
        result = { cleared: true };
        break;
      case "close":
        writeFileSync(outDir + "/" + file, JSON.stringify({ ok: true, result: { closed: true } }));
        unlinkSync(cmdDir + "/" + file);
        await browser.close();
        process.exit(0);
        break;
      default:
        throw new Error("unknown command " + command.cmd);
    }
    writeFileSync(outDir + "/" + file, JSON.stringify({ ok: true, result: result ?? {} }, null, 2));
    log({ event: "command", cmd: command.cmd, ok: true });
  } catch (error) {
    const message = redact(error?.message ?? error);
    writeFileSync(outDir + "/" + file, JSON.stringify({ ok: false, error: message }, null, 2));
    log({ event: "command", cmd: command.cmd, ok: false, error: message });
  }
  unlinkSync(cmdDir + "/" + file);
}
