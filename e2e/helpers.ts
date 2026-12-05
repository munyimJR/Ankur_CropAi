import type { Page, Route } from "@playwright/test";

/** "YYYY-MM-DD" on this machine's calendar, the same way the app reads "today". */
export function isoDay(offsetDays = 0): string {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

type RiskLevel = "low" | "moderate" | "high";

interface WeatherScenario {
  /** Rain on the third forecast day, in mm. */
  peakRainMm?: number;
  risks: { heavyRain: RiskLevel; heat: RiskLevel; fungal: RiskLevel; dry: RiskLevel };
}

const SCORE: Record<RiskLevel, number> = { low: 10, moderate: 50, high: 85 };

function forecastBody(farmId: string, scenario: WeatherScenario) {
  const forecast = Array.from({ length: 7 }, (_, i) => ({
    date: isoDay(i),
    condition: i === 2 && (scenario.peakRainMm ?? 0) > 30 ? "storm" : "sunny",
    maxC: 31,
    minC: 24,
    rainMm: i === 2 ? (scenario.peakRainMm ?? 0) : 0,
    rainChance: i === 2 && (scenario.peakRainMm ?? 0) > 0 ? 90 : 10,
    humidity: 70,
  }));
  return {
    farmId,
    isDemo: false,
    sourceAttribution: "Open-Meteo Weather API (CC-BY 4.0)",
    current: {
      tempC: 29,
      feelsLikeC: 32,
      humidity: 70,
      windKph: 9,
      rainMm24h: 0,
      condition: "sunny",
      updatedAt: new Date().toISOString(),
      isDemo: false,
    },
    forecast,
    history: Array.from({ length: 30 }, (_, i) => ({
      date: isoDay(i - 30),
      condition: "sunny",
      maxC: 31,
      minC: 24,
      rainMm: 0,
      rainChance: 10,
      humidity: 70,
    })),
    risks: (Object.keys(scenario.risks) as (keyof WeatherScenario["risks"])[]).map((id) => ({
      id,
      level: scenario.risks[id],
      score: SCORE[scenario.risks[id]],
    })),
  };
}

/**
 * Answers every field's weather request with a fixed forecast, so alert tests do not depend on
 * today's real weather. (The real Open-Meteo call is covered by the backend tests.)
 */
export async function mockForecast(page: Page, scenario: WeatherScenario) {
  await page.route("**/api/v1/farms/*/weather*", (route: Route) => {
    const id = decodeURIComponent(new URL(route.request().url()).pathname.split("/").at(-2) ?? "");
    return route.fulfill({ json: forecastBody(id, scenario) });
  });
}

/** Makes every weather request fail, as when Open-Meteo or the network is down. */
export async function breakForecast(page: Page) {
  await page.route("**/api/v1/farms/*/weather*", (route: Route) =>
    route.fulfill({ status: 503, json: { detail: "Weather service unavailable" } }),
  );
}

/** Signs in with the one-click demo farmer from the landing page. */
export async function signInAsDemoFarmer(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Try as demo farmer" }).click();
  await page.waitForURL("**/app");
  await page.getByRole("note").filter({ hasText: "demo account" }).waitFor();
}
