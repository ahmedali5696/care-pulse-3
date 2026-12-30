import { appendFileSync } from "node:fs";
import type { Page } from "@playwright/test";

type Gate = { held: boolean; release: () => void };
type TestWindow = Window & { __continuityDispatchGate?: Gate };

// An observation of the browser's event, never a synthetic PageTransitionEvent.
export async function persistedHistoryReturn(page: Page) {
  await page.evaluate(() => {
    const host = window as Window & { __nativePersistedReturn?: boolean };
    host.__nativePersistedReturn = false;
    addEventListener("pageshow", event => { host.__nativePersistedReturn = event.persisted; }, { once: true });
  });
  await page.goto("/");
  await page.goBack();
  await page.waitForLoadState("load").catch(() => {});
  let persisted;
  try {
    persisted = await page.evaluate(() =>
      (window as Window & { __nativePersistedReturn?: boolean }).__nativePersistedReturn === true);
  } catch {
    await page.waitForLoadState("load").catch(() => {});
    persisted = await page.evaluate(() =>
      (window as Window & { __nativePersistedReturn?: boolean }).__nativePersistedReturn === true).catch(() => false);
  }
  const lines = [persisted ? "BFCACHE_NATIVE_RESTORED" : "BFCACHE_NATIVE_NOT_RESTORED_UNVERIFIED"];
  if (!persisted) {
    const reasons = await page.evaluate(() => {
      type Navigation = PerformanceNavigationTiming & { notRestoredReasons?: { reasons?: { reason?: string }[] } | null };
      const navigation = performance.getEntriesByType("navigation")[0] as Navigation | undefined;
      return (navigation?.notRestoredReasons?.reasons ?? []).slice(0, 32)
        .map(entry => typeof entry.reason === "string" && /^[a-z][a-z-]{0,79}$/.test(entry.reason) ? entry.reason : "redacted");
    });
    if (reasons.length) for (const reason of reasons) lines.push("BFCACHE_NATIVE_REASON " + reason);
    else lines.push("BFCACHE_NATIVE_REASON unavailable");
  }
  for (const line of lines) console.log(line);
  // The line reporter only dumps captured stdout on failure, so on success
  // the outcome would never reach the published log. When the controller
  // provides an outcome file (browser-diagnostic runs only), append the
  // same sanitized lines there for allowlisted publication.
  const outcomeFile = process.env.CP_BFCACHE_OUTCOME_FILE;
  if (outcomeFile) {
    try { appendFileSync(outcomeFile, lines.join("\n") + "\n"); } catch { /* observability only */ }
  }
  return persisted;
}

// Pause immediately before native fetch so the real browser uses the cookie present
// at dispatch, while the production command keeps its original expectation.
export async function holdMutationDispatch(page: Page, pathname: string) {
  await page.evaluate(path => {
    const host = window as TestWindow;
    if (host.__continuityDispatchGate) throw new Error("Dispatch gate already installed");
    const nativeFetch = window.fetch;
    const { promise, resolve } = Promise.withResolvers<void>();
    const gate: Gate = { held: false, release: () => {
      window.fetch = nativeFetch;
      delete host.__continuityDispatchGate;
      resolve();
    } };
    host.__continuityDispatchGate = gate;
    window.fetch = async (input, init) => {
      const url = new URL(input instanceof Request ? input.url : String(input), location.origin);
      if (url.pathname === path && init?.method === "POST" && !gate.held) {
        gate.held = true;
        window.fetch = nativeFetch;
        await promise;
      }
      return nativeFetch.call(window, input, init);
    };
  }, pathname);
  return {
    wait: () => page.waitForFunction(() => (window as TestWindow).__continuityDispatchGate?.held === true),
    release: () => page.evaluate(() => (window as TestWindow).__continuityDispatchGate?.release()),
  };
}
