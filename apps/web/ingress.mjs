import { createServer } from "node:http";
import { once } from "node:events";
import next from "next";
import { GET as streamEvents } from "./app/api/events/stream/route.ts";
import { nativeStreamRequest } from "./auth/sse.ts";
import {
  acquireWebAdmissionPermit,
  isCompatEnabled,
  loadCompatWebConfig,
  releaseWebAdmissionPermit,
} from "./compat/admission.ts";

const app = next({ dev: process.argv.includes("--dev") });
const handle = app.getRequestHandler();
await app.prepare();

function denyUnavailable(response) {
  if (!response.headersSent) {
    response.writeHead(503, {
      "Cache-Control": "no-store",
      "Content-Type": "application/json",
    });
  }
  response.end(JSON.stringify({ error: "Service unavailable" }));
}

async function pipeEventStream(response, body, signal) {
  const reader = body.getReader();
  // Unlike pipeTo, this observes source failure even while a native write awaits drain.
  void reader.closed.catch(() => response.destroy());
  try {
    response.flushHeaders();
    while (!signal.aborted) {
      const chunk = await reader.read();
      if (chunk.done) { response.end(); return; }
      if (signal.aborted) return;
      if (!response.write(chunk.value)) await once(response, "drain", { signal });
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

async function serveEventStream(request, response) {
  const abort = new AbortController();
  const disconnect = () => abort.abort();
  response.once("close", disconnect);
  try {
    const headers = new Headers();
    for (const name of ["cookie", "last-event-id"]) {
      const header = request.headers[name];
      if (header !== undefined) headers.set(name, Array.isArray(header) ? header.join(",") : header);
    }
    const url = new URL(request.url, "http://localhost:3000");
    const eventResponse = await streamEvents(nativeStreamRequest(url, headers, abort.signal));
    if (abort.signal.aborted) {
      await eventResponse.body?.cancel().catch(() => {});
      return;
    }
    response.writeHead(eventResponse.status, Object.fromEntries(eventResponse.headers));
    if (eventResponse.ok && eventResponse.body) {
      await pipeEventStream(response, eventResponse.body, abort.signal);
    } else {
      response.end(Buffer.from(await eventResponse.arrayBuffer()));
    }
  } catch {
    if (response.headersSent || abort.signal.aborted) response.destroy();
    else denyUnavailable(response);
  } finally {
    response.off("close", disconnect);
  }
}

createServer(async (request, response) => {
  const source = request.socket.remoteAddress;
  if (!source) {
    denyUnavailable(response);
    return;
  }

  for (const name of Object.keys(request.headers)) {
    if (
      name === "forwarded" ||
      name === "x-real-ip" ||
      name.startsWith("x-forwarded-") ||
      name === "x-carepulse-generation"
    ) {
      delete request.headers[name];
    }
  }
  // The only HTTP listener replaces any browser-provided source with the TCP peer.
  request.headers["x-carepulse-ingress-source"] = source;

  const urlPath = (request.url ?? "/").split("?")[0];
  if (urlPath === "/health/live" || urlPath === "/health/ready") {
    handle(request, response).catch(() => denyUnavailable(response));
    return;
  }

  let permit;
  if (isCompatEnabled()) {
    try {
      const compatCfg = loadCompatWebConfig();
      if (!compatCfg) {
        denyUnavailable(response);
        return;
      }
      permit = await acquireWebAdmissionPermit(compatCfg);
    } catch {
      denyUnavailable(response);
      return;
    }
  }

  let released = false;
  const finishPermit = () => {
    if (!permit || released) return;
    released = true;
    releaseWebAdmissionPermit(permit).catch(() => {});
  };
  if (permit) {
    response.once("finish", finishPermit);
    response.once("close", finishPermit);
  }

  if (request.method === "GET" && urlPath === "/api/events/stream") {
    await serveEventStream(request, response);
    return;
  }

  handle(request, response).catch(() => {
    finishPermit();
    denyUnavailable(response);
  });
}).listen(3000, "0.0.0.0");
