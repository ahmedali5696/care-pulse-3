import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "../../tests/e2e",
  testMatch: ["owner-invite.spec.ts", "wave5-us1.spec.ts", "wave5-us2.spec.ts", "wave5-us3.spec.ts", "wave5-us4.spec.ts", "wave5-us5.spec.ts", "wave5-us6.spec.ts"],
  fullyParallel: false,
  forbidOnly: true,
  retries: 0,
  workers: 1,
  reporter: "line",
  outputDir: "../../.playwright-results",
  use: {
    baseURL: "http://127.0.0.1:3000",
    trace: "off",
    screenshot: "off",
    video: "off",
    launchOptions: { ignoreDefaultArgs: ["--disable-back-forward-cache"] },
    ...devices["Desktop Chrome"],
  },
  projects: [{ name: "chromium", use: { browserName: "chromium" } }],
});
