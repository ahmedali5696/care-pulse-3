import { safeErrorName } from "./diagnostics.mjs";

// Lost-response fault injection for the two guarded queue commands.
// Forward the original request exactly once (no Playwright retries, no
// redirect following). Only a successful (2xx) original reply is replaced
// with a synthetic 502: that is the committed-response-loss witness. A
// non-2xx original reply passes through untouched (the application sees the
// definitive server outcome), and a failed forward aborts without a
// synthetic reply, because its effect is ambiguous. The application's
// guarded retry replays the identical command (same body and idempotency
// key) against the server's receipt store, so the durable effect happens
// once. Never unroute the active handler before fulfilling: removal
// forwards the in-flight request and the later fulfill throws.
export const FAIL_NEXT_PATHS = ["/api/queue/pause", "/api/queue/placement"];

export function isFailNextPath(pathContains) {
  return FAIL_NEXT_PATHS.includes(pathContains);
}

// origin is the page-visible origin the handler intercepts. fetchOrigin is
// the transport the driver process must use to reach the same service:
// route.fetch runs in Node, outside the browser's host-resolver mapping, so
// on this workstation it targets the mapped loopback port directly while
// preserving path, query and the original browser request semantics. The
// Host header is pinned to the original request authority because an
// overridden fetch URL would rewrite it to the transport port and fail the
// application's same-origin request-security contract.
export function createFailNextHandler({ method, origin, fetchOrigin = origin, onEvent = () => {} }) {
  const emit = event => { try { onEvent(event); } catch { /* diagnostics never mask the fault */ } };
  let armed = true;
  return async route => {
    const request = route.request();
    let requestOrigin = null;
    try { requestOrigin = new URL(request.url()).origin; } catch { requestOrigin = null; }
    // Fall through to the session allowlist route for anything not armed:
    // wrong method, foreign origin, or the already-consumed retry.
    if (!armed || request.method() !== method || requestOrigin !== origin) {
      await route.fallback();
      return;
    }
    armed = false;
    emit({ stage: "forward-begin" });
    let forwarded = false;
    try {
      const originalUrl = new URL(request.url());
      const forwardedUrl = new URL(request.url());
      forwardedUrl.port = new URL(fetchOrigin).port;
      const originalHeaders = typeof request.headers === "function" ? request.headers() : {};
      const response = await route.fetch({
        url: forwardedUrl.href,
        headers: { ...originalHeaders, host: originalUrl.host },
        maxRetries: 0,
        maxRedirects: 0,
      });
      forwarded = true;
      emit({ stage: "forwarded", status: response.status() });
      if (response.status() >= 200 && response.status() < 300) {
        await route.fulfill({ status: 502, contentType: "application/json", body: "{}" });
        emit({ stage: "replaced" });
      } else {
        await route.fulfill({ response });
        emit({ stage: "passed-through" });
      }
    } catch (error) {
      if (!forwarded) emit({ stage: "forward-failed", errorName: safeErrorName(error) });
      try {
        await route.abort("failed");
        emit({ stage: "aborted" });
      } catch (abortError) {
        emit({ stage: "abort-failed", errorName: safeErrorName(abortError) });
      }
    }
  };
}
