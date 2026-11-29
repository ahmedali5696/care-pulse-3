// Disposable Stack transport witness; never loaded in ordinary Web.
import http from "node:http";
import { syncBuiltinESMExports } from "node:module";
import { existsSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { setTimeout as delay } from "node:timers/promises";

const root = "/tmp/b23-sse-control";
const createServer = http.createServer;
http.createServer = function (options, listener) {
  return typeof options === "function"
    ? createServer.call(this, { highWaterMark: 128 }, options)
    : createServer.call(this, { ...options, highWaterMark: 128 }, listener);
};
syncBuiltinESMExports();

const marker = (token, kind, fields) => {
  const target = `${root}/${token}.${kind}`;
  const temporary = `${target}.pending`;
  writeFileSync(temporary, JSON.stringify({ at: Date.now(), ...fields }), { flag: "wx", mode: 0o666 });
  renameSync(temporary, target);
};
const released = (token) => existsSync(`${root}/${token}.release`);
const originalWrite = http.ServerResponse.prototype.write;
const frames = new WeakMap();
http.ServerResponse.prototype.write = function (chunk, ...args) {
  const token = this.req?.headers["x-carepulse-b23-witness"];
  if (typeof token !== "string" || !/^[0-9a-f]{32}$/.test(token)
      || !String(this.getHeader("content-type")).startsWith("text/event-stream")
      || Buffer.from(chunk).subarray(0, 3).toString() !== "id:") {
    return originalWrite.call(this, chunk, ...args);
  }
  const count = (frames.get(this) ?? 0) + 1;
  frames.set(this, count);
  if (count !== 2) return originalWrite.call(this, chunk, ...args);
  const socket = this.socket;
  socket.cork();
  const accepted = originalWrite.call(this, chunk, ...args);
  marker(token, "blocked", { accepted, pending: this.writableLength, corked: socket.writableCorked });
  const interval = setInterval(() => {
    if (released(token)) {
      clearInterval(interval);
      socket.uncork();
    }
  }, 10);
  this.once("close", () => {
    clearInterval(interval);
    marker(token, "closed", { destroyed: this.destroyed, released: released(token), frames: frames.get(this) });
  });
  return accepted;
};

const originalFetch = globalThis.fetch;
let heldToken;
globalThis.fetch = async function (target, options) {
  const url = new URL(target instanceof Request ? target.url : target);
  const headers = new Headers(options?.headers ?? (target instanceof Request ? target.headers : undefined));
  const signal = options?.signal ?? (target instanceof Request ? target.signal : undefined);
  if (signal && url.pathname === "/v1/events/stream"
      && existsSync(`${root}/outage.json`)) {
    const control = JSON.parse(readFileSync(`${root}/outage.json`, "utf8"));
    if (headers.get("x-carepulse-staff-id") === control.staff) {
      marker(control.token, "outage", {});
      try {
        await delay(60_000, undefined, { signal });
        throw new Error("Test outage exceeded cancellation bound");
      } finally {
        marker(control.token, "cancelled", { aborted: signal.aborted });
      }
    }
  }
  if (signal && url.pathname === "/v1/events/stream" && url.searchParams.get("limit") === "1"
      && existsSync(`${root}/pre-emission.json`)) {
    const control = JSON.parse(readFileSync(`${root}/pre-emission.json`, "utf8"));
    if (heldToken !== control.token && headers.get("x-carepulse-staff-id") === control.staff) {
      heldToken = control.token;
      marker(control.token, "held", {});
      while (!released(control.token)) await delay(10, undefined, { signal });
    }
  }
  return originalFetch(target, options);
};
