import { defineConfig } from "@playwright/test";
import base from "./playwright.config";

/**
 * Regenerates the README screenshots (docs/img) from the real app. Same server as the browser tests,
 * but it runs only e2e/*.shots.ts, once, and nothing is mocked: weather and satellite are the live
 * services, so the machine needs internet.
 *
 *   npm run build && npm run screenshots
 */
export default defineConfig(base, {
  testMatch: "**/*.shots.ts",
  timeout: 180_000,
  retries: 0,
  reporter: "list",
  use: { screenshot: "off", trace: "off" },
});
