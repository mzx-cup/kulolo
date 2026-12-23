import { defineConfig } from "@playwright/test";

/** Minimal browser E2E for the current Vue console.
 *
 * Runs against the production bundle in ../web via Vite preview, with every
 * /api request fulfilled by in-process mocks. No phone, adb, updater or real
 * run history is touched. Edge is used because it is already present on the
 * Windows dev/CI machines; set PW_CHANNEL to another installed Playwright
 * channel when needed. */
export default defineConfig({
  testDir: "./e2e",
  testMatch: /.*\.spec\.ts/,
  fullyParallel: false,
  workers: 1,
  timeout: 30_000,
  expect: { timeout: 8_000 },
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:4179",
    channel: process.env.PW_CHANNEL || "msedge",
    headless: true,
    viewport: { width: 1280, height: 800 },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: {
    command: "node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port 4179 --strictPort",
    url: "http://127.0.0.1:4179",
    reuseExistingServer: false,
    timeout: 30_000,
  },
});
