import { expect, test, type Locator, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import path from "node:path";
import { signInAsDemoFarmer } from "./helpers";

/**
 * Regenerates the README screenshots in docs/img from the real running app: the built web app, the
 * real API, the real crop models and the demo farmer. Weather and satellite data are the live Open-Meteo
 * and Sentinel-2 responses of the day, so the server needs internet. Nothing is mocked and nothing is
 * drawn by hand, so a screenshot cannot show a feature the app does not have.
 *
 *   npm run build && npm run screenshots
 *
 * Not part of `npm run e2e` (the file name ends in .shots.ts, which the test config does not match).
 */
const OUT = path.resolve("docs/img");
mkdirSync(OUT, { recursive: true });

const DESKTOP = { width: 1280, height: 860 };

async function settle(page: Page) {
  await page.waitForLoadState("networkidle");
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(700); // let entrance animations finish
}

/** Grows the window to the page's full height, so the sidebar (which is as tall as the window) fills it. */
async function fitToPage(page: Page) {
  for (let pass = 0; pass < 2; pass++) {
    const height = await page.evaluate(() => document.documentElement.scrollHeight);
    await page.setViewportSize({ width: DESKTOP.width, height: Math.max(DESKTOP.height, height) });
    await page.waitForTimeout(300);
  }
}

async function shoot(target: Page | Locator, name: string, options: { fit?: boolean } = {}) {
  const file = path.join(OUT, `${name}.jpg`);
  if ("goto" in target) {
    await settle(target);
    if (options.fit) await fitToPage(target);
    await target.evaluate(() => window.scrollTo(0, 0));
  }
  await target.screenshot({ path: file, type: "jpeg", quality: 86, animations: "disabled" });
}

async function analyse(page: Page, sample: RegExp) {
  await page.goto("/app/check");
  await page.getByRole("button", { name: sample }).click();
  await page.getByRole("button", { name: "Analyze Crop" }).click();
  const result = page.locator(".result-panel");
  await expect(result).toBeVisible({ timeout: 45_000 });
  await expect(result).toContainText("AI MODEL");
  return result;
}

test.describe("desktop screenshots", () => {
  test.use({ viewport: DESKTOP });

  test("landing page", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("button", { name: "Try as demo farmer" })).toBeVisible();
    await shoot(page, "landing");
  });

  test("dashboard of the demo farmer, with live weather and the real activity feed", async ({ page }) => {
    await signInAsDemoFarmer(page);
    await expect(page.getByText(/OPEN-METEO/i).first()).toBeVisible({ timeout: 30_000 });
    await expect(page.locator(".activity-panel .activity-item").first()).toBeVisible();
    await shoot(page, "dashboard", { fit: true });
  });

  test("dashboard in Bangla", async ({ page }) => {
    await signInAsDemoFarmer(page);
    await page.getByRole("button", { name: "বাংলা" }).click();
    await expect(page.getByText("ওপেন-মেটিও").first()).toBeVisible({ timeout: 30_000 });
    await expect(page.locator(".activity-panel .activity-item").first()).toBeVisible();
    await shoot(page, "dashboard-bangla", { fit: true });
  });

  test("crop check: sample leaves and the potato field's recent checks", async ({ page }) => {
    await signInAsDemoFarmer(page);
    await page.getByLabel("Selected field").selectOption({ index: 1 }); // the potato field
    await page.goto("/app/check");
    await expect(page.getByRole("region", { name: /Recent checks/ })).toBeVisible();
    await page.getByLabel("Which crop are you checking?").selectOption("potato");
    await shoot(page, "crop-check", { fit: true });
  });

  test("three behaviours of the real model: confident, no confident match, wrong-crop flag", async ({ page }) => {
    await signInAsDemoFarmer(page);

    let result = await analyse(page, /Tomato leaf with late blight/);
    await expect(result).toContainText("Tomato — Late blight");
    await result.getByRole("button", { name: "Show where the model looked" }).click();
    await expect(page.getByRole("img", { name: /Where the model looked/ })).toBeVisible({ timeout: 45_000 });
    await settle(page);
    await shoot(result, "result-confident");

    result = await analyse(page, /maize/i);
    await settle(page);
    await shoot(result, "result-no-match");

    result = await analyse(page, /Potato leaf with late blight/);
    await expect(result).toContainText("looks more like a different crop");
    await settle(page);
    await shoot(result, "result-flagged");
  });

  test("satellite vegetation (real Sentinel-2)", async ({ page }) => {
    test.setTimeout(240_000);
    await signInAsDemoFarmer(page);
    await page.goto("/app/fields");
    const card = page.locator(".sat-card").first();
    await expect(card).toContainText("REAL IMAGERY", { timeout: 180_000 });
    await card.scrollIntoViewIfNeeded();
    await shoot(card, "satellite");
  });

  test("weather alerts from the live forecast", async ({ page }) => {
    await signInAsDemoFarmer(page);
    await page.goto("/app/alerts");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForLoadState("networkidle");
    await shoot(page, "alerts");
  });

  test("advisor answer with its sources, and the voice controls", async ({ page }) => {
    await signInAsDemoFarmer(page);
    await page.goto("/app/advisor");
    await page.getByLabel("Your farming question").fill("How can I save irrigation water?");
    const answered = page.waitForResponse((r) => r.url().includes("/advisor/ask"));
    await page.getByRole("button", { name: "Send question" }).click();
    await answered;
    await expect(page.getByText("Sources used").first()).toBeVisible({ timeout: 20_000 });
    await shoot(page, "advisor", { fit: true });
  });
});

test.describe("phone screenshot", () => {
  test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });

  test("crop check on a phone", async ({ page }) => {
    await signInAsDemoFarmer(page);
    await analyse(page, /Tomato leaf with late blight/);
    await page.locator(".result-panel").evaluate((el) => el.scrollIntoView());
    await settle(page);
    await page.screenshot({ path: path.join(OUT, "mobile.jpg"), type: "jpeg", quality: 86, animations: "disabled" });
  });
});
