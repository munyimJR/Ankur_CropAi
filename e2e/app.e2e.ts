import { expect, test } from "@playwright/test";
import { breakForecast, mockForecast, signInAsDemoFarmer } from "./helpers";

const calm = { heavyRain: "low", heat: "low", fungal: "low", dry: "low" } as const;

test.describe("landing and language", () => {
  test("shows the landing page and switches to Bangla and back", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByRole("button", { name: "Try as demo farmer" })).toBeVisible();

    await page.getByRole("button", { name: "বাংলা" }).first().click();
    await expect(page.getByRole("button", { name: "ডেমো কৃষক হিসেবে দেখুন" })).toBeVisible();

    await page.getByRole("button", { name: "English" }).first().click();
    await expect(page.getByRole("button", { name: "Try as demo farmer" })).toBeVisible();
  });

  test("the server reports that the demo farmer is offered", async ({ request }) => {
    const options = await request.get("/api/v1/auth/options");
    expect(await options.json()).toEqual({ demoLogin: true });
  });
});

test.describe("demo farmer", () => {
  test("one click signs in with fictional fields, and leaving removes the account", async ({ page }) => {
    await mockForecast(page, { risks: calm });
    await signInAsDemoFarmer(page);
    await expect(page.getByRole("note").filter({ hasText: "demo account" })).toContainText("made up");

    // The account is real: the API accepts its token and says it is a demo account.
    const token = (await page.evaluate(() => localStorage.getItem("ankur_auth_token"))) ?? "";
    expect(token).not.toBe("");
    const me = await page.request.get("/api/v1/auth/me", { headers: { Authorization: `Bearer ${token}` } });
    expect(me.ok()).toBe(true);
    expect((await me.json()).isDemo).toBe(true);

    await page.getByRole("button", { name: "Leave demo" }).click();
    await expect(page.getByRole("note").filter({ hasText: "demo account" })).toHaveCount(0);

    // The account is gone, so its token no longer works.
    const after = await page.request.get("/api/v1/auth/me", { headers: { Authorization: `Bearer ${token}` } });
    expect(after.ok()).toBe(false);
  });
});

test.describe("weather alerts", () => {
  test("a heavy-rain forecast produces a warning that quotes the forecast", async ({ page }) => {
    await mockForecast(page, { peakRainMm: 140, risks: { ...calm, heavyRain: "high" } });
    await signInAsDemoFarmer(page);
    await page.goto("/app/alerts");

    const alert = page.getByRole("article").filter({ hasText: "Heavy rain expected" }).first();
    await expect(alert).toBeVisible();
    await expect(alert).toContainText("about 140 mm forecast");
    await expect(alert).toContainText("Warning");
    await expect(alert).toContainText("LIVE FORECAST");

    await alert.getByRole("button", { name: "Mark read" }).click();
    await expect(alert.getByRole("button", { name: "Mark unread" })).toBeVisible();
  });

  test("calm weather says there is nothing to flag", async ({ page }) => {
    await mockForecast(page, { risks: calm });
    await signInAsDemoFarmer(page);
    await page.goto("/app/alerts");
    await expect(page.getByRole("heading", { name: "Nothing to flag right now" })).toBeVisible();
    await expect(page.getByRole("article")).toHaveCount(0);
  });

  test("when the forecast cannot be fetched it says so and invents no alert", async ({ page }) => {
    await breakForecast(page);
    await signInAsDemoFarmer(page);
    await page.goto("/app/alerts");
    await expect(page.getByRole("heading", { name: "The live forecast can't be reached" })).toBeVisible();
    await expect(page.getByRole("article")).toHaveCount(0);
  });

  test("alerts read in Bangla with Bangla digits", async ({ page }) => {
    await mockForecast(page, { peakRainMm: 140, risks: { ...calm, heavyRain: "high" } });
    await signInAsDemoFarmer(page);
    await page.goto("/app/alerts");
    await page.getByRole("button", { name: "বাংলা" }).click();
    const alert = page.getByRole("article").first();
    await expect(alert).toContainText("ভারী বৃষ্টির আশঙ্কা");
    await expect(alert).toContainText("১৪০ মিমি");
  });
});

test.describe("advisor", () => {
  test("answers from the knowledge base with its sources, and declines off-topic questions", async ({ page }) => {
    await mockForecast(page, { risks: calm });
    await signInAsDemoFarmer(page);
    await page.goto("/app/advisor");

    const ask = async (question: string) => {
      await page.getByLabel("Your farming question").fill(question);
      const answered = page.waitForResponse((r) => r.url().includes("/advisor/") && r.request().method() === "POST");
      await page.getByRole("button", { name: "Send question" }).click();
      expect((await answered).ok()).toBe(true);
    };

    await ask("How can I save irrigation water?");
    await expect(page.getByText("Sources used").first()).toBeVisible({ timeout: 20_000 });
    await expect(page.getByText("Sources used")).toHaveCount(1);

    await ask("What is the price of Bitcoin?");
    // The reply to an off-topic question has no sources, so the count stays at one. Wait for the
    // question itself to be on screen so we know the second reply has had time to arrive.
    await expect(page.getByText("What is the price of Bitcoin?")).toBeVisible();
    await expect(page.getByLabel("Your farming question")).toHaveValue("");
    await expect(page.getByText("Sources used")).toHaveCount(1);
  });
});

test.describe("crop check", () => {
  test("a real model analyses an uploaded leaf photo", async ({ page }) => {
    await mockForecast(page, { risks: calm });
    await signInAsDemoFarmer(page);
    await page.goto("/app/check");

    await page.locator('input[type="file"]').setInputFiles("public/photos/leaf.webp");
    await page.getByRole("button", { name: "Analyze Crop" }).click();
    const result = page.locator(".result-panel");
    await expect(result).toBeVisible({ timeout: 45_000 });
    // Whatever the model concludes (a diagnosis or "no confident match"), it came from the real model.
    await expect(result).toContainText("AI MODEL");
  });
});

test.describe("sample leaves", () => {
  test("the tomato sample gives a confident, credited-photo result with a heatmap", async ({ page }) => {
    await mockForecast(page, { risks: calm });
    await signInAsDemoFarmer(page);
    await page.goto("/app/check");

    await page.getByRole("button", { name: /Tomato leaf with late blight/ }).click();
    await expect(page.getByLabel("Which crop are you checking?")).toHaveValue("tomato");
    await page.getByRole("button", { name: "Analyze Crop" }).click();
    const result = page.locator(".result-panel");
    await expect(result).toContainText("Tomato — Late blight", { timeout: 45_000 });
    await expect(result).not.toContainText("no confident match", { ignoreCase: true });

    await result.getByRole("button", { name: "Show where the model looked" }).click();
    await expect(page.getByRole("img", { name: /Where the model looked/ })).toBeVisible({ timeout: 45_000 });
  });

  test("the potato sample is flagged: it looks like a different crop, so check before trusting the name", async ({ page }) => {
    await mockForecast(page, { risks: calm });
    await signInAsDemoFarmer(page);
    await page.goto("/app/check");

    await page.getByRole("button", { name: /Potato leaf with late blight/ }).click();
    await page.getByRole("button", { name: "Analyze Crop" }).click();
    const result = page.locator(".result-panel");
    await expect(result).toContainText("looks more like a different crop", { timeout: 45_000 });
    await expect(result).toContainText("a different crop species from the selected Potato");
  });

  test("the sample list says plainly that these photos are not an accuracy test", async ({ page }) => {
    await page.goto("/app/check");
    await expect(page.getByText("They are not a test of how accurate it is.")).toBeVisible();
  });

  test("the demo farmer's potato field already shows the model's real results on two credited photos", async ({ page }) => {
    await mockForecast(page, { risks: calm });
    await signInAsDemoFarmer(page);

    const token = (await page.evaluate(() => localStorage.getItem("ankur_auth_token"))) ?? "";
    const headers = { Authorization: `Bearer ${token}` };
    const farms = await (await page.request.get("/api/v1/farms", { headers })).json();
    const potato = farms.find((f: { crop: string }) => f.crop === "potato");
    const scans = await (await page.request.get(`/api/v1/farms/${potato.id}/crop-scans`, { headers })).json();
    expect(scans).toHaveLength(2);
    expect(scans.every((s: { isDemo: boolean }) => s.isDemo === false)).toBe(true);

    // And a farmer can see them: pick the potato field, open the crop check, read "Recent checks".
    await page.getByLabel("Selected field").selectOption(potato.id);
    await page.goto("/app/check");
    const recent = page.getByRole("region", { name: /Recent checks/ });
    await expect(recent).toBeVisible();
    await expect(recent.getByRole("listitem")).toHaveCount(2);
    // Both were flagged as "looks like a different crop", so neither is listed as a diagnosis.
    await expect(recent).toContainText("No confident diagnosis");
    await expect(recent).toContainText("looked like a different crop");
    await expect(recent).not.toContainText("Tomato — Late blight");
  });
});

const INVENTED = [
  "Satellite pass added for Aman paddy (demo)",
  "Rain advisory reviewed for Munshiganj",
  "Mustard — north block registered",
];

test.describe("recent activity", () => {
  test("a guest starts with an empty feed, then sees only what they did", async ({ page }) => {
    await mockForecast(page, { risks: calm });
    await page.goto("/app");
    const feed = page.locator(".activity-panel");
    await expect(feed.getByText("Nothing yet.")).toBeVisible();
    for (const made of INVENTED) await expect(page.getByText(made)).toHaveCount(0);

    await page.goto("/app/check");
    await page.getByRole("button", { name: /Tomato leaf with late blight/ }).click();
    await page.getByRole("button", { name: "Analyze Crop" }).click();
    await expect(page.locator(".result-panel")).toContainText("Tomato — Late blight", { timeout: 45_000 });

    await page.goto("/app");
    await expect(feed.getByText("Crop check (AI model): Tomato — Late blight")).toBeVisible();
    await expect(feed.getByText("Nothing yet.")).toHaveCount(0);
  });

  test("the demo farmer's feed is the server's record: the two demo checks, worded as not a diagnosis", async ({ page }) => {
    await mockForecast(page, { risks: calm });
    await signInAsDemoFarmer(page);
    const feed = page.locator(".activity-panel");
    await expect(feed.locator(".activity-item")).toHaveCount(3);
    await expect(feed.getByText("Crop check: no confident diagnosis")).toHaveCount(2);
    for (const made of INVENTED) await expect(page.getByText(made)).toHaveCount(0);
  });

  test("a signed-in person's new action shows up, recorded by the server", async ({ page }) => {
    await mockForecast(page, { risks: calm });
    await signInAsDemoFarmer(page);

    await page.goto("/app/advisor");
    const answered = page.waitForResponse((r) => r.url().includes("/advisor/ask"));
    await page.getByLabel("Your farming question").fill("How can I save irrigation water?");
    await page.getByRole("button", { name: "Send question" }).click();
    await answered;

    await page.goto("/app");
    const first = page.locator(".activity-panel .activity-item").first();
    await expect(first).toContainText("Asked the farm advisor a question");
    // It is on the server, not just in this browser: nothing was written to this device.
    const local = await page.evaluate(() => localStorage.getItem("ankur.v1.activity"));
    expect(local).toBeNull();
  });
});

test.describe("security headers in the browser", () => {
  test("the strict content security policy produces no violations on the main screens", async ({ page }) => {
    const violations: string[] = [];
    page.on("console", (msg) => {
      if (/content security policy/i.test(msg.text())) violations.push(msg.text());
    });
    await mockForecast(page, { risks: calm });
    await signInAsDemoFarmer(page);
    for (const route of ["/app", "/app/fields", "/app/climate", "/app/alerts", "/app/advisor", "/app/check"]) {
      await page.goto(route);
      await page.waitForLoadState("networkidle");
    }
    expect(violations).toEqual([]);
  });
});
