import type { Page } from "@playwright/test";

type Gate = { held: boolean; release: () => void };
type TestWindow = Window & { __continuityDispatchGate?: Gate };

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
