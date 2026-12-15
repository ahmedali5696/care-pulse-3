import { createHash } from "node:crypto";
import { lstatSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, resolve } from "node:path";
import { expect, type Locator, type Page } from "@playwright/test";

const approvedSizes = [
  { width: 1440, height: 900 }, { width: 1024, height: 768 },
  { width: 390, height: 844 }, { width: 1366, height: 768 },
  { width: 1310, height: 633 }, { width: 320, height: 844 },
];

export type ReviewWitness = { name: string; locator: Locator; context?: boolean };
type ReviewAnchor = { witnesses: ReviewWitness[]; verify: () => Promise<void> };
type Bounds = { x: number; y: number; width: number; height: number };
type DecodedImage = { width: number; height: number; data: Buffer };

// Reuse the PNG decoder shipped by the pinned Playwright installation, without a new dependency.
function decodeCapture(png: Buffer): DecodedImage {
  const fromWeb = createRequire(resolve(__dirname, "../../apps/web/package.json"));
  const fromTest = createRequire(fromWeb.resolve("@playwright/test"));
  const fromPlaywright = createRequire(fromTest.resolve("playwright"));
  const { PNG } = fromPlaywright("playwright-core/lib/utilsBundle") as {
    PNG: { sync: { read: (buffer: Buffer) => { width: number; height: number; data: Buffer } } };
  };
  return PNG.sync.read(png);
}

export function captureHasVisibleInk(image: DecodedImage, bounds: Bounds): boolean {
  const left = Math.max(0, Math.ceil(bounds.x)), top = Math.max(0, Math.ceil(bounds.y));
  const right = Math.min(image.width, Math.floor(bounds.x + bounds.width));
  const bottom = Math.min(image.height, Math.floor(bounds.y + bounds.height));
  if (right <= left || bottom <= top) return false;
  // Ignore the surrounding control border; require contrast across the interior.
  if (right - left < 7 || bottom - top < 7) return false;
  const first = ((top + 2) * image.width + left + 2) * 4;
  let contrasting = 0, similar = 0;
  for (let y = top + 2; y < bottom - 2; y++) {
    for (let x = left + 2; x < right - 2; x++) {
      const pixel = (y * image.width + x) * 4;
      if (Math.abs(image.data[pixel] - image.data[first]) >= 24 ||
          Math.abs(image.data[pixel + 1] - image.data[first + 1]) >= 24 ||
          Math.abs(image.data[pixel + 2] - image.data[first + 2]) >= 24) {
        contrasting++;
      } else similar++;
      if (contrasting >= 8 && similar >= 8) return true;
    }
  }
  return false;
}

export function unionBounds(rects: Bounds[]): Bounds {
  const x = Math.min(...rects.map(rect => rect.x)), y = Math.min(...rects.map(rect => rect.y));
  return { x, y, width: Math.max(...rects.map(rect => rect.x + rect.width)) - x,
    height: Math.max(...rects.map(rect => rect.y + rect.height)) - y };
}

export function containsBounds(outer: Bounds, inner: Bounds) {
  return inner.width > 0 && inner.height > 0 && inner.x >= outer.x - 0.75 &&
    inner.y >= outer.y - 0.75 && inner.x + inner.width <= outer.x + outer.width + 0.75 &&
    inner.y + inner.height <= outer.y + outer.height + 0.75;
}

async function witnessBounds(witness: ReviewWitness) {
  const result = await witness.locator.boundingBox();
  if (!result || result.width <= 0 || result.height <= 0) throw new Error("Missing review witness: " + witness.name);
  return result;
}

async function measureWitness(witness: ReviewWitness) {
  await expect(witness.locator, witness.name).toBeInViewport({ ratio: 1 });
  const result = await witness.locator.evaluate(element => {
    const bounds = (rect: DOMRect) => ({ x: rect.x, y: rect.y, width: rect.width, height: rect.height });
    const viewport = { left: 0, top: 0, right: innerWidth, bottom: innerHeight };
    const inside = (rect: DOMRect, clip: { left: number; top: number; right: number; bottom: number }) =>
      rect.width > 0 && rect.height > 0 && rect.left >= clip.left - 0.75 && rect.top >= clip.top - 0.75 &&
      rect.right <= clip.right + 0.75 && rect.bottom <= clip.bottom + 0.75;
    const visible = (target: Element, rect: DOMRect, border = false) => {
      if (!inside(rect, viewport)) return false;
      for (let ancestor: Element | null = target; ancestor; ancestor = ancestor.parentElement) {
        const style = getComputedStyle(ancestor);
        if (style.visibility !== "visible" || Number(style.opacity) === 0 || style.clipPath !== "none") return false;
        const box = ancestor.getBoundingClientRect();
        const left = box.left + ancestor.clientLeft, top = box.top + ancestor.clientTop;
        if (!(border && ancestor === target) && ancestor !== document.documentElement && ancestor !== document.body &&
            !inside(rect, {
              left: style.overflowX === "visible" ? -Infinity : left,
              right: style.overflowX === "visible" ? Infinity : left + ancestor.clientWidth,
              top: style.overflowY === "visible" ? -Infinity : top,
              bottom: style.overflowY === "visible" ? Infinity : top + ancestor.clientHeight,
            })) return false;
      }
      // Sample each rendered fragment, not just the center of the surrounding panel.
      return [0.15, 0.5, 0.85].every(fraction => {
        const hit = document.elementFromPoint(rect.left + rect.width * fraction, rect.top + rect.height / 2);
        return hit !== null && (target === hit || target.contains(hit));
      });
    };
    const rect = element.getBoundingClientRect();
    const fragments: DOMRect[] = [];
    // An inline label can wrap at 320px; its bounding box includes empty gaps.
    const elementRects = Array.from(element.getClientRects()).filter(part => part.width > 0 && part.height > 0);
    let safe = elementRects.length > 0 && elementRects.every(part => visible(element, part, true));
    const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      if (!node.textContent?.trim() || !node.parentElement) continue;
      const range = document.createRange();
      range.selectNodeContents(node);
      for (const fragment of range.getClientRects()) {
        if (fragment.width === 0 || fragment.height === 0) continue;
        fragments.push(fragment);
        safe &&= visible(node.parentElement, fragment);
      }
    }
    const controls = Array.from(element.querySelectorAll("input,select,textarea,button"));
    if (element.matches("input,select,textarea,button")) controls.push(element);
    const valueRects: DOMRect[] = [];
    for (const control of controls) {
      const controlRect = control.getBoundingClientRect();
      safe &&= visible(control, controlRect, true);
      if (control instanceof HTMLInputElement && control.value && !["checkbox", "radio"].includes(control.type)) {
        valueRects.push(controlRect);
      }
    }
    return { safe, bounds: bounds(rect), fragments: fragments.map(bounds), valueRects: valueRects.map(bounds) };
  });
  expect(result.safe, "Clipped or occluded review witness: " + witness.name).toBe(true);
  const viewport = witness.locator.page().viewportSize()!;
  expect(containsBounds({ x: 0, y: 0, ...viewport }, result.bounds), "Outside viewport: " + witness.name).toBe(true);
  return result;
}

async function alignReviewAnchor(page: Page, review: ReviewAnchor) {
  const required = review.witnesses.filter(witness => !witness.context);
  if (required.length < 2 || new Set(review.witnesses.map(witness => witness.name)).size !== review.witnesses.length ||
      review.witnesses.some(witness => !/^[a-z][a-z0-9-]*$/.test(witness.name))) {
    throw new Error("U-04 requires distinct operational witnesses");
  }
  await review.verify();
  const viewport = page.viewportSize()!;
  const selected = [...required];
  let rects = await Promise.all(required.map(witnessBounds));
  const fits = (rect: Bounds) => rect.width <= viewport.width && rect.height <= viewport.height - 12;
  expect(fits(unionBounds(rects)), "Required review content exceeds one viewport").toBe(true);
  for (const witness of review.witnesses.filter(witness => witness.context)) {
    const rect = await witnessBounds(witness);
    if (fits(unionBounds([...rects, rect]))) {
      selected.push(witness);
      rects = [...rects, rect];
    }
  }
  const union = unionBounds(rects);
  await page.evaluate(({ y, height }) => window.scrollBy({ top: y + height / 2 - innerHeight / 2, behavior: "instant" }), union);
  await page.evaluate(() => new Promise<void>(done => requestAnimationFrame(() => requestAnimationFrame(() => done()))));
  await review.verify();
  const measurements = await Promise.all(selected.map(measureWitness));
  return { selected, measurements };
}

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
export async function captureNativeMatrix(page: Page, state: string, review?: ReviewAnchor) {
  if (!/^[a-z][a-z0-9-]{0,95}$/.test(state)) throw new Error("Invalid native state identity");
  if (state.startsWith("u04-") && !review) throw new Error("U-04 requires a visible state witness");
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
      const witnesses = review ? await alignReviewAnchor(page, review) : null;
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
      const screenshot = await page.screenshot({ ...(review ? {} : { path }), animations: "disabled" });
      const png = review ? screenshot : readFileSync(path);
      expect(png.subarray(0, 8).equals(Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]))).toBe(true);
      expect(png.readUInt32BE(16) === viewport.width && png.readUInt32BE(20) === viewport.height).toBe(true);
      if (review && witnesses) {
        await review.verify();
        const after = await Promise.all(witnesses.selected.map(measureWitness));
        expect(after, "Review content shifted during screenshot").toEqual(witnesses.measurements);
        const image = decodeCapture(png);
        for (const [i, measurement] of after.entries()) {
          const name = witnesses.selected[i].name;
          const regions = [...(measurement.fragments.length ? [unionBounds(measurement.fragments)] : []),
            ...measurement.fragments.filter(fragment => fragment.width >= 32 && fragment.height >= 12), ...measurement.valueRects];
          expect(regions.length > 0, "No rendered text or value for " + name).toBe(true);
          for (const region of regions) {
            expect(captureHasVisibleInk(image, region), "Native screenshot lacks visible content: " + name).toBe(true);
          }
        }
        const omitted = review.witnesses.filter(witness => !witnesses.selected.includes(witness)).map(witness => witness.name);
        console.log("U04_VISIBLE state=" + state + " locale=" + locale + " view=" + index +
          " visible=" + witnesses.selected.map(witness => witness.name).join(",") + " not-in-frame=" + (omitted.join(",") || "none"));
      }
      if (review) writeFileSync(path, png, { flag: "wx", mode: 0o600 });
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
