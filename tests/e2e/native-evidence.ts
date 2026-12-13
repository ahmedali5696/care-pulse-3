import { createHash } from "node:crypto";
import { lstatSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { expect, type Page } from "@playwright/test";

const approvedSizes = [
  { width: 1440, height: 900 }, { width: 1024, height: 768 },
  { width: 390, height: 844 }, { width: 1366, height: 768 },
  { width: 1310, height: 633 }, { width: 320, height: 844 },
];

function privateRoot() {
  const project = process.env.CP_CI_PROJECT ?? "";
  const temporary = process.env.RUNNER_TEMP;
  const config = process.env.CP_WAVE5_COMPOSE_CONFIG_PATH;
  if (process.env.CI !== "true" || !/^carepulse-ci-[0-9]+-[0-9]+$/.test(project) ||
      process.env.COMPOSE_PROJECT_NAME !== project || !temporary || !config ||
      dirname(resolve(config)) !== resolve(temporary, "foundation-ci-private")) {
    throw new Error("Native evidence requires disposable private CI storage");
  }
  const root = dirname(resolve(config));
  for (let current = root; ; current = dirname(current)) {
    if (lstatSync(current).isSymbolicLink()) throw new Error("Unsafe private evidence path");
    if (dirname(current) === current) break;
  }
  if (!/^[0-9a-f]{40}$/.test(process.env.GITHUB_SHA ?? "")) throw new Error("Missing executable provenance");
  return root;
}

async function measuredView(page: Page) {
  return page.evaluate(() => ({
    locale: document.documentElement.lang,
    direction: document.documentElement.dir,
    width: innerWidth, height: innerHeight,
    overflow: document.documentElement.scrollWidth > innerWidth + 1,
    focusVisible: !!document.activeElement && (() => {
      const bounds = document.activeElement.getBoundingClientRect();
      return bounds.width > 0 && bounds.height > 0 && bounds.bottom > 0 && bounds.top < innerHeight && bounds.right > 0 && bounds.left < innerWidth;
    })(),
    safe: !location.hash && !location.search &&
      !Array.from(document.querySelectorAll<HTMLInputElement>('input[type="password"]')).some(field => field.value),
    timedGeometry: Array.from(document.querySelectorAll("bdi"))
      .filter(node => /GMT|غرينتش/.test(node.textContent ?? ""))
      .map(node => {
        const container = node.closest('label:has(input[type="radio"]), li');
        const bounds = (container ?? node).getBoundingClientRect();
        const range = document.createRange();
        range.selectNodeContents(node);
        const fragments = Array.from(range.getClientRects());
        return {
          surface: container?.matches("label") ? "slot" : container?.matches("li") ? "calendar" : "other",
          lineCount: new Set(fragments.map(fragment => Math.round(fragment.top))).size,
          fragments: fragments.map(({ x, y, width, height }) => ({ x, y, width, height })),
          clipped: fragments.some(fragment => fragment.left < bounds.left - 1 || fragment.right > bounds.right + 1),
          offsetCount: (node.textContent?.match(/GMT|غرينتش/g) ?? []).length,
        };
      }),
  }));
}

// Private pixels and manifests are destroyed by the existing terminal cleanup.
// Hosted receipts remain sanitized; generation does not imply independent visual approval.
export async function captureNativeMatrix(page: Page, state: string) {
  if (!/^[a-z][a-z0-9-]{0,95}$/.test(state)) throw new Error("Invalid native state identity");
  const locale = await page.locator("html").getAttribute("lang");
  if (locale !== "en" && locale !== "ar") throw new Error("Invalid native locale");
  const folder = resolve(privateRoot(), "native-" + state + "-" + locale);
  mkdirSync(folder, { mode: 0o700 });
  const original = page.viewportSize();
  if (!original) throw new Error("Missing browser viewport");
  const manifest = [];
  try {
    for (const [index, viewport] of [...approvedSizes, original].entries()) {
      await page.setViewportSize(viewport);
      await page.evaluate(() => document.fonts.ready.then(() => true));
      const observed = await measuredView(page);
      expect(observed.safe).toBe(true);
      expect(observed.overflow).toBe(false);
      expect(observed.locale === locale && observed.direction === (locale === "ar" ? "rtl" : "ltr")).toBe(true);
      if (state.startsWith("r18-")) {
        for (const surface of ["slot", "calendar"]) {
          const intervals = observed.timedGeometry.filter(entry => entry.surface === surface);
          const repeated = intervals.filter(entry => entry.offsetCount === 2 && entry.lineCount > 0);
          console.log("R18_GEOMETRY view=" + index + " surface=" + surface + " intervals=" + intervals.length + " repeated=" + repeated.length);
          expect(repeated.length > 0, "Settled " + surface + " interval geometry").toBe(true);
        }
        expect(observed.timedGeometry.some(entry => entry.clipped)).toBe(false);
      }
      const filename = index + ".png";
      const path = resolve(folder, filename);
      await page.screenshot({ path, animations: "disabled" });
      const png = readFileSync(path);
      expect(png.subarray(0, 8).equals(Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]))).toBe(true);
      expect(png.readUInt32BE(16) === viewport.width && png.readUInt32BE(20) === viewport.height).toBe(true);
      manifest.push({ filename, sha256: createHash("sha256").update(png).digest("hex"), ...observed });
    }
    const path = resolve(folder, "manifest.json");
    writeFileSync(path, JSON.stringify({ sha: process.env.GITHUB_SHA, run: process.env.GITHUB_RUN_ID,
      attempt: process.env.GITHUB_RUN_ATTEMPT, state, capture: "ci-viewport", manifest }), { flag: "wx", mode: 0o600 });
    const verified = JSON.parse(readFileSync(path, "utf8")) as { manifest: { filename: string; sha256: string }[] };
    expect(verified.manifest.length).toBe(7);
    expect(verified.manifest.every(entry => createHash("sha256").update(readFileSync(resolve(folder, entry.filename))).digest("hex") === entry.sha256)).toBe(true);
    console.log("NATIVE_MATRIX_VALIDATED " + state + " " + locale + " captures=7");
  } finally {
    await page.setViewportSize(original);
  }
}
