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
type CaptureStage = "state-identity" | "locale" | "storage" | "original-viewport" |
  "resize" | "fonts" | "witness-config" | "verify-before" | "witness-lookup" |
  "required-fit" | "scroll" | "settle" | "verify-aligned" | "viewport" |
  "content-measure" | "content-viewport" | "content-style" | "ancestor-clip" |
  "occlusion" | "content-empty" | "bounds" | "measured-view" | "safety" |
  "overflow" | "locale-direction" | "screenshot" | "png-signature" |
  "png-dimensions" | "verify-after" | "geometry-stability" | "decode" |
  "ink-regions" | "ink" | "write-png" | "manifest-write" | "manifest-read" |
  "manifest-count" | "manifest-hash" | "restore";
type CheckCapture = <T>(stage: CaptureStage, action: () => T | Promise<T>, witness?: string) => Promise<T>;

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
  // A glyph edge can make the first pixel an unrepresentative antialiased color.
  // Use the most frequent interior RGB color without lowering either contrast requirement.
  const colors = new Map<number, number>();
  let reference = 0, highestCount = 0;
  for (let y = top + 2; y < bottom - 2; y++) {
    for (let x = left + 2; x < right - 2; x++) {
      const pixel = (y * image.width + x) * 4;
      const color = (image.data[pixel] << 16) | (image.data[pixel + 1] << 8) | image.data[pixel + 2];
      const count = (colors.get(color) ?? 0) + 1;
      colors.set(color, count);
      if (count > highestCount) { reference = color; highestCount = count; }
    }
  }
  let contrasting = 0, similar = 0;
  for (const [color, count] of colors) {
    if (Math.abs((color >>> 16) - (reference >>> 16)) >= 24 ||
        Math.abs(((color >>> 8) & 255) - ((reference >>> 8) & 255)) >= 24 ||
        Math.abs((color & 255) - (reference & 255)) >= 24) {
      contrasting += count;
    } else similar += count;
    if (contrasting >= 8 && similar >= 8) return true;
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

async function measureWitness(witness: ReviewWitness, check: CheckCapture) {
  await check("viewport", () => expect(witness.locator, witness.name).toBeInViewport({ ratio: 1 }), witness.name);
  const result = await check("content-measure", () => witness.locator.evaluate(element => {
    const bounds = (rect: DOMRect) => ({ x: rect.x, y: rect.y, width: rect.width, height: rect.height });
    const viewport = { left: 0, top: 0, right: innerWidth, bottom: innerHeight };
    const inside = (rect: DOMRect, clip: { left: number; top: number; right: number; bottom: number }) =>
      rect.width > 0 && rect.height > 0 && rect.left >= clip.left - 0.75 && rect.top >= clip.top - 0.75 &&
      rect.right <= clip.right + 0.75 && rect.bottom <= clip.bottom + 0.75;
    let failure: "content-viewport" | "content-style" | "ancestor-clip" | "occlusion" | "content-empty" | null = null;
    const reject = (cause: NonNullable<typeof failure>) => {
      failure ??= cause;
      return false;
    };
    const visible = (target: Element, rect: DOMRect, border = false) => {
      if (!inside(rect, viewport)) return reject("content-viewport");
      for (let ancestor: Element | null = target; ancestor; ancestor = ancestor.parentElement) {
        const style = getComputedStyle(ancestor);
        if (style.visibility !== "visible" || Number(style.opacity) === 0 || style.clipPath !== "none") return reject("content-style");
        const box = ancestor.getBoundingClientRect();
        const left = box.left + ancestor.clientLeft, top = box.top + ancestor.clientTop;
        if (!(border && ancestor === target) && ancestor !== document.documentElement && ancestor !== document.body &&
            !inside(rect, {
              left: style.overflowX === "visible" ? -Infinity : left,
              right: style.overflowX === "visible" ? Infinity : left + ancestor.clientWidth,
              top: style.overflowY === "visible" ? -Infinity : top,
              bottom: style.overflowY === "visible" ? Infinity : top + ancestor.clientHeight,
            })) return reject("ancestor-clip");
      }
      // Sample each rendered fragment, not just the center of the surrounding panel.
      return [0.15, 0.5, 0.85].every(fraction => {
        const hit = document.elementFromPoint(rect.left + rect.width * fraction, rect.top + rect.height / 2);
        return (hit !== null && (target === hit || target.contains(hit))) || reject("occlusion");
      });
    };
    const rect = element.getBoundingClientRect();
    const fragments: DOMRect[] = [];
    // An inline label can wrap at 320px; its bounding box includes empty gaps.
    const elementRects = Array.from(element.getClientRects()).filter(part => part.width > 0 && part.height > 0);
    let safe = (elementRects.length > 0 || reject("content-empty")) && elementRects.every(part => visible(element, part, true));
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
    return { safe, bounds: bounds(rect), fragments: fragments.map(bounds), valueRects: valueRects.map(bounds), failure };
  }), witness.name);
  const { failure, ...measurement } = result;
  await check(failure ?? "content-measure", () => {
    expect(measurement.safe, "Clipped or occluded review witness: " + witness.name).toBe(true);
  }, witness.name);
  await check("bounds", () => {
    const viewport = witness.locator.page().viewportSize()!;
    expect(containsBounds({ x: 0, y: 0, ...viewport }, measurement.bounds), "Outside viewport: " + witness.name).toBe(true);
  }, witness.name);
  return measurement;
}

async function alignReviewAnchor(page: Page, review: ReviewAnchor, check: CheckCapture) {
  const required = review.witnesses.filter(witness => !witness.context);
  await check("witness-config", () => {
    if (required.length < 2 || new Set(review.witnesses.map(witness => witness.name)).size !== review.witnesses.length ||
        review.witnesses.some(witness => !/^[a-z][a-z0-9-]*$/.test(witness.name))) {
      throw new Error("U-04 requires distinct operational witnesses");
    }
  });
  await check("verify-before", () => review.verify());
  const viewport = page.viewportSize()!;
  const selected = [...required];
  let rects = await Promise.all(required.map(witness => check("witness-lookup", () => witnessBounds(witness), witness.name)));
  const fits = (rect: Bounds) => rect.width <= viewport.width && rect.height <= viewport.height - 12;
  await check("required-fit", () => expect(fits(unionBounds(rects)), "Required review content exceeds one viewport").toBe(true));
  for (const witness of review.witnesses.filter(witness => witness.context)) {
    const rect = await check("witness-lookup", () => witnessBounds(witness), witness.name);
    if (fits(unionBounds([...rects, rect]))) {
      selected.push(witness);
      rects = [...rects, rect];
    }
  }
  const union = unionBounds(rects);
  await check("scroll", () => page.evaluate(({ y, height }) => window.scrollBy({ top: y + height / 2 - innerHeight / 2, behavior: "instant" }), union));
  await check("settle", () => page.evaluate(() => new Promise<void>(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))));
  await check("verify-aligned", () => review.verify());
  const measurements = await Promise.all(selected.map(witness => measureWitness(witness, check)));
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
  const failures = new Map<unknown, { view: number | "none"; stage: CaptureStage; witness: string }>();
  let locale: "en" | "ar" | "none" = "none";
  // Context belongs to the rejected operation, not the last concurrently started witness.
  const forView = (view: number | "none"): CheckCapture => async (stage, action, witness = "none") => {
    try {
      return await action();
    } catch (error) {
      if (!failures.has(error)) failures.set(error, { view, stage, witness });
      throw error;
    }
  };
  const setup = forView("none");
  try {
    await setup("state-identity", () => {
      if (!/^[a-z][a-z0-9-]{0,95}$/.test(state)) throw new Error("Invalid native state identity");
      if (state.startsWith("u04-") && !review) throw new Error("U-04 requires a visible state witness");
    });
    locale = await setup("locale", async () => {
      const lang = await page.locator("html").getAttribute("lang");
      if (lang !== "en" && lang !== "ar") throw new Error("Invalid native locale");
      return lang;
    });
    const folder = await setup("storage", () => {
      const directory = resolve(privateRoot(), "native-" + state + "-" + locale);
      mkdirSync(directory, { mode: 0o700 });
      return directory;
    });
    const original = await setup("original-viewport", () => {
      const viewport = page.viewportSize();
      if (!viewport) throw new Error("Missing browser viewport");
      return viewport;
    });
    const manifest: (Awaited<ReturnType<typeof measuredView>> & { filename: string; sha256: string })[] = [];
    try {
      for (const [index, viewport] of [...approvedSizes, original].entries()) {
        const check = forView(index);
        await check("resize", () => page.setViewportSize(viewport));
        await check("fonts", () => page.evaluate(() => document.fonts.ready.then(() => true)));
        const witnesses = review ? await alignReviewAnchor(page, review, check) : null;
        const observed = await check("measured-view", () => measuredView(page));
        await check("safety", () => expect(observed.safe).toBe(true));
        await check("overflow", () => expect(observed.overflow).toBe(false));
        await check("locale-direction", () => expect(observed.locale === locale && observed.direction === (locale === "ar" ? "rtl" : "ltr")).toBe(true));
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
        const png = await check("screenshot", async () => {
          const screenshot = await page.screenshot({ ...(review ? {} : { path }), animations: "disabled" });
          return review ? screenshot : readFileSync(path);
        });
        await check("png-signature", () => expect(png.subarray(0, 8).equals(Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]))).toBe(true));
        await check("png-dimensions", () => expect(png.readUInt32BE(16) === viewport.width && png.readUInt32BE(20) === viewport.height).toBe(true));
        if (review && witnesses) {
          await check("verify-after", () => review.verify());
          const after = await Promise.all(witnesses.selected.map(witness => measureWitness(witness, check)));
          await check("geometry-stability", () => expect(after, "Review content shifted during screenshot").toEqual(witnesses.measurements));
          const image = await check("decode", () => decodeCapture(png));
          for (const [i, measurement] of after.entries()) {
            const name = witnesses.selected[i].name;
            const regions = [...(measurement.fragments.length ? [unionBounds(measurement.fragments)] : []),
              ...measurement.fragments.filter(fragment => fragment.width >= 32 && fragment.height >= 12), ...measurement.valueRects];
            await check("ink-regions", () => expect(regions.length > 0, "No rendered text or value for " + name).toBe(true), name);
            for (const region of regions) {
              await check("ink", () => expect(captureHasVisibleInk(image, region), "Native screenshot lacks visible content: " + name).toBe(true), name);
            }
          }
          const omitted = review.witnesses.filter(witness => !witnesses.selected.includes(witness)).map(witness => witness.name);
          console.log("U04_VISIBLE state=" + state + " locale=" + locale + " view=" + index +
            " visible=" + witnesses.selected.map(witness => witness.name).join(",") + " not-in-frame=" + (omitted.join(",") || "none"));
        }
        if (review) await check("write-png", () => writeFileSync(path, png, { flag: "wx", mode: 0o600 }));
        manifest.push({ filename, sha256: createHash("sha256").update(png).digest("hex"), ...observed });
      }
      const path = resolve(folder, "manifest.json");
      await setup("manifest-write", () => writeFileSync(path, JSON.stringify({ sha: process.env.GITHUB_SHA, run: process.env.GITHUB_RUN_ID,
        attempt: process.env.GITHUB_RUN_ATTEMPT, state, capture: "ci-viewport", manifest }), { flag: "wx", mode: 0o600 }));
      const verified = await setup("manifest-read", () => JSON.parse(readFileSync(path, "utf8")) as { manifest: { filename: string; sha256: string }[] });
      await setup("manifest-count", () => expect(verified.manifest.length).toBe(7));
      await setup("manifest-hash", () => expect(verified.manifest.every(entry => createHash("sha256").update(readFileSync(resolve(folder, entry.filename))).digest("hex") === entry.sha256)).toBe(true));
      console.log("NATIVE_MATRIX_VALIDATED " + state + " " + locale + " captures=7");
    } finally {
      await setup("restore", () => page.setViewportSize(original));
    }
  } catch (error) {
    const failure = failures.get(error);
    if (failure && process.env.CP_FOUNDATION_MODE === "browser-diagnostic" &&
        process.env.CP_BROWSER_DIAGNOSTIC === "wave5-us4" &&
        /^u04-(?:intake-ready|intake|urgent-quoted|change-panel|replacement-ready|change-unknown|cross-day-confirmed|followup-move-ready|followup-refresh|followup-reconfirmed)$/.test(state)) {
      console.log("U04_CAPTURE_FAILURE state=" + state + " locale=" + locale + " view=" + failure.view +
        " stage=" + failure.stage + " witness=" + failure.witness);
    }
    throw error;
  }
}
