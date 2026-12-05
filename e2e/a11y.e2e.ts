import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { mockForecast, signInAsDemoFarmer } from "./helpers";

/**
 * Automated accessibility checks (axe-core, WCAG 2.0 and 2.1 level A and AA rules) on the main screens.
 * Automated checks find roughly a third of real accessibility problems (missing names, low contrast,
 * bad structure). They do not replace testing with a screen reader or keyboard, which has not been done.
 */
const WCAG = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];

async function expectNoViolations(page: Page, label: string) {
  const { violations } = await new AxeBuilder({ page }).withTags(WCAG).analyze();
  const summary = violations.map((v) => ({
    rule: v.id,
    impact: v.impact,
    help: v.help,
    nodes: v.nodes.slice(0, 4).map((n) => `${n.target.join(" ")} :: ${(n.failureSummary ?? "").split("\n").slice(0, 3).join(" | ")}`),
  }));
  expect(summary, `accessibility violations on ${label}`).toEqual([]);
}

const risky = { heavyRain: "high", heat: "moderate", fungal: "moderate", dry: "low" } as const;

test.describe("accessibility (axe, WCAG A and AA)", () => {
  test("landing page, English and Bangla", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("button", { name: "Try as demo farmer" }).waitFor();
    await expectNoViolations(page, "landing (English)");
    await page.getByRole("button", { name: "বাংলা" }).first().click();
    await page.getByRole("button", { name: "ডেমো কৃষক হিসেবে দেখুন" }).waitFor();
    await expectNoViolations(page, "landing (Bangla)");
  });

  test("signed-in screens", async ({ page }) => {
    // My Fields asks the real Sentinel-2 service, which can take 30 s or more on a slow connection.
    test.setTimeout(150_000);
    await mockForecast(page, { peakRainMm: 140, risks: risky });
    await signInAsDemoFarmer(page);

    for (const [route, ready, label] of [
      ["/app", page.getByRole("note").filter({ hasText: "demo account" }), "dashboard"],
      ["/app/fields", page.getByRole("heading", { level: 1 }), "my fields"],
      ["/app/check", page.getByRole("button", { name: "Analyze Crop" }), "check crop"],
      ["/app/climate", page.getByRole("heading", { level: 1 }), "climate"],
      ["/app/alerts", page.getByRole("article").first(), "alerts"],
      ["/app/advisor", page.getByLabel("Your farming question"), "advisor"],
    ] as const) {
      await page.goto(route);
      await ready.waitFor();
      await page.waitForLoadState("networkidle");
      await expectNoViolations(page, label);
    }
  });

  test("the crop check with a result and the field's recent checks", async ({ page }) => {
    await mockForecast(page, { risks: risky });
    await signInAsDemoFarmer(page);
    await page.getByLabel("Selected field").selectOption({ index: 1 }); // the potato field, with two saved checks
    await page.goto("/app/check");
    await page.getByRole("region", { name: /Recent checks/ }).waitFor();
    await expectNoViolations(page, "crop check with recent checks");

    await page.getByRole("button", { name: /Tomato leaf with late blight/ }).click();
    await page.getByRole("button", { name: "Analyze Crop" }).click();
    await page.locator(".result-panel").getByText("Tomato — Late blight").waitFor({ timeout: 45_000 });
    await expectNoViolations(page, "crop check result");
  });

  test("signed-in screens in Bangla", async ({ page }) => {
    await mockForecast(page, { peakRainMm: 140, risks: risky });
    await signInAsDemoFarmer(page);
    await page.goto("/app/alerts");
    await page.getByRole("button", { name: "বাংলা" }).click();
    await page.getByRole("article").first().waitFor();
    await expectNoViolations(page, "alerts (Bangla)");
    await page.goto("/app/advisor");
    await page.getByLabel("আপনার কৃষি প্রশ্ন").waitFor();
    await expectNoViolations(page, "advisor (Bangla)");
  });
});
