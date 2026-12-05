import { defineConfig } from "@playwright/test";

/**
 * Browser tests run against the real thing: the built web app served by the real API process (see
 * e2e/start-server.mjs), with a throwaway SQLite database, the real crop models and the demo-farmer
 * sign-in switched on. Only the weather forecast is mocked per test, so the alert tests do not depend
 * on today's weather.
 *
 *   npm run build && npm run e2e
 *
 * Locally this drives the Chrome you already have (no browser download). CI has no Chrome guarantee,
 * so it installs Playwright's own Chromium instead (`npx playwright install --with-deps chromium`).
 * Set E2E_BROWSER_CHANNEL=msedge to use Edge, or E2E_BROWSER_CHANNEL= (empty) for Playwright's Chromium.
 */
const port = Number(process.env.E2E_PORT ?? 8123);
const channel = process.env.E2E_BROWSER_CHANNEL ?? (process.env.CI ? "" : "chrome");

export default defineConfig({
  testDir: "./e2e",
  testMatch: "**/*.e2e.ts",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false, // one server, one database: keep the order simple and the failures readable
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    ...(channel ? { channel } : {}),
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: {
    command: "node e2e/start-server.mjs",
    url: `http://127.0.0.1:${port}/api/v1/health`,
    timeout: 120_000,
    reuseExistingServer: false,
    stdout: "pipe",
    stderr: "pipe",
    env: { E2E_PORT: String(port) },
  },
});
