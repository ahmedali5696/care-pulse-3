import { createRequire } from "node:module";
import { existsSync } from "node:fs";
import assert from "node:assert/strict";

const require = createRequire(new URL("../../apps/web/package.json", import.meta.url));
assert.equal(process.platform, "win32");
const { chromium } = require("@playwright/test");
const origin = "http://127.0.0.1:3000";
const mailOrigin = "http://127.0.0.1:8025";
const browser = await chromium.launch({
  headless: false,
  args: ["--host-resolver-rules=MAP 127.0.0.1:3000 127.0.0.1:13000"],
  ...(existsSync(chromium.executablePath()) ? {} : { channel: "chrome" }),
});
try {
  const context = await browser.newContext({ locale: "en-US", serviceWorkers: "block" });
  await context.route("**/*", route => [origin, mailOrigin].includes(new URL(route.request().url()).origin)
    ? route.continue() : route.abort());
  await (await context.newPage()).goto(origin + "/auth/login");
  await (await context.newPage()).goto(mailOrigin);
  console.log("Synthetic browser ready. Close the browser to end this session.");
  await new Promise(resolve => browser.once("disconnected", resolve));
} finally {
  await browser.close();
}
