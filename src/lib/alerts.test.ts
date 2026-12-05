import { describe, expect, it } from "vitest";
import { alertsForFarm, isoDay, sortAlerts, whenLabel, type FarmAlert } from "./alerts";
import type { ClimateOverview, ClimateRisk, DailyWeather, Farm } from "@/services/types";

const TODAY = "2026-12-05";

const farm: Farm = {
  id: "farm_1",
  name: "Aman paddy",
  nameBn: "আমন ধান",
  crop: "rice",
  districtId: "bogura",
  lat: 24.86,
  lng: 89.36,
  areaAcres: 1.6,
  plantingDate: "2026-07-28",
  createdAt: "2026-07-20T08:00:00.000Z",
};

function day(date: string, over: Partial<DailyWeather> = {}): DailyWeather {
  return { date, condition: "sunny", maxC: 28, minC: 20, rainMm: 0, rainChance: 10, humidity: 70, ...over };
}

function climate(risks: Partial<Record<ClimateRisk["id"], ClimateRisk["level"]>>, over: Partial<ClimateOverview> = {}): ClimateOverview {
  const ids: ClimateRisk["id"][] = ["heavyRain", "heat", "fungal", "dry"];
  return {
    farmId: farm.id,
    isDemo: false,
    history: [],
    forecast: [day("2026-12-05"), day("2026-12-06"), day("2026-12-07", { rainMm: 52, rainChance: 90 }), day("2026-12-08", { maxC: 36 })],
    current: {
      tempC: 27,
      feelsLikeC: 30,
      humidity: 84,
      windKph: 9,
      rainMm24h: 0,
      condition: "cloudy",
      updatedAt: "2026-12-05T06:00:00.000Z",
      isDemo: false,
    },
    risks: ids.map((id) => ({ id, level: risks[id] ?? "low", score: 50 })),
    ...over,
  };
}

describe("alertsForFarm", () => {
  it("says nothing when every risk is low", () => {
    expect(alertsForFarm(farm, climate({}), TODAY)).toEqual([]);
  });

  it("words a heavy-rain alert from the forecast's own peak day and amount", () => {
    const [a] = alertsForFarm(farm, climate({ heavyRain: "high" }), TODAY);
    expect(a?.riskId).toBe("heavyRain");
    expect(a?.severity).toBe("warning");
    expect(a?.title.en).toBe("Heavy rain expected Monday 7 December");
    expect(a?.body.en).toContain("Aman paddy: about 52 mm forecast (90% chance)");
    expect(a?.href).toBe("/app/climate");
  });

  it("is less emphatic at moderate, and marks it a watch", () => {
    const [a] = alertsForFarm(farm, climate({ heavyRain: "moderate" }), TODAY);
    expect(a?.severity).toBe("watch");
    expect(a?.title.en).toMatch(/^Rain may be heavy/);
  });

  it("calls the peak day today or tomorrow when it is", () => {
    const rainTomorrow = climate({ heavyRain: "high" }, { forecast: [day("2026-12-05"), day("2026-12-06", { rainMm: 60 })] });
    expect(alertsForFarm(farm, rainTomorrow, TODAY)[0]?.title.en).toBe("Heavy rain expected tomorrow");
    const rainToday = climate({ heavyRain: "high" }, { forecast: [day("2026-12-05", { rainMm: 60 })] });
    expect(alertsForFarm(farm, rainToday, TODAY)[0]?.title.bn).toBe("আজ ভারী বৃষ্টির আশঙ্কা");
  });

  it("writes Bangla with the field's Bangla name and Bangla digits", () => {
    const [a] = alertsForFarm(farm, climate({ heavyRain: "high" }), TODAY);
    expect(a?.body.bn).toContain("আমন ধান: প্রায় ৫২ মিমি");
    expect(a?.body.bn).toContain("৯০%");
    expect(a?.body.bn).not.toMatch(/[0-9]/);
  });

  it("falls back to the English name when a field has no Bangla name", () => {
    const { nameBn: _unused, ...plain } = farm;
    const [a] = alertsForFarm(plain as Farm, climate({ dry: "moderate" }), TODAY);
    expect(a?.body.bn).toContain("Aman paddy:");
  });

  it("quotes the hottest forecast day for heat", () => {
    const [a] = alertsForFarm(farm, climate({ heat: "high" }), TODAY);
    expect(a?.title.en).toBe("Very hot Tuesday 8 December: up to 36°C");
    expect(a?.title.bn).toContain("৩৬°সে");
    expect(a?.id).toBe("farm_1:heat:high:2026-12-08");
  });

  it("quotes today's humidity and temperature for fungal conditions, and points to Check Crop", () => {
    const [a] = alertsForFarm(farm, climate({ fungal: "high" }), TODAY);
    expect(a?.body.en).toContain("humidity is 84% at 27°C");
    expect(a?.href).toBe("/app/check");
    expect(a?.createdAt).toBe("2026-12-05T06:00:00.000Z");
  });

  it("totals the forecast rain for a dry spell and points to the advisor", () => {
    const dry = climate({ dry: "high" }, { forecast: [day("2026-12-05", { rainMm: 0.4 }), day("2026-12-06", { rainMm: 0.6 })] });
    const [a] = alertsForFarm(farm, dry, TODAY);
    expect(a?.body.en).toContain("only 1 mm of rain is forecast over the next 2 days");
    expect(a?.href).toBe("/app/advisor");
  });

  it("makes ids that survive a refresh of the same event but change for a new one", () => {
    const first = alertsForFarm(farm, climate({ heavyRain: "high" }), TODAY)[0]?.id;
    const again = alertsForFarm(farm, climate({ heavyRain: "high" }), "2026-12-06")[0]?.id;
    expect(again).toBe(first); // same peak day, so a person who read it need not read it again
    const worse = alertsForFarm(farm, climate({ heavyRain: "moderate" }), TODAY)[0]?.id;
    expect(worse).not.toBe(first); // a different level is a different alert
  });

  it("carries the sample flag through, so sample weather is never shown as live", () => {
    expect(alertsForFarm(farm, climate({ fungal: "high" }, { isDemo: true }), TODAY)[0]?.isDemo).toBe(true);
    expect(alertsForFarm(farm, climate({ fungal: "high" }), TODAY)[0]?.isDemo).toBe(false);
  });

  it("skips rain and heat alerts when there is no forecast to quote, rather than inventing numbers", () => {
    const empty = climate({ heavyRain: "high", heat: "high" }, { forecast: [] });
    expect(alertsForFarm(farm, empty, TODAY)).toEqual([]);
  });

  it("never prints undefined or NaN in either language", () => {
    const all = alertsForFarm(farm, climate({ heavyRain: "high", heat: "moderate", fungal: "high", dry: "moderate" }), TODAY);
    expect(all).toHaveLength(4);
    for (const a of all) {
      for (const text of [a.title.en, a.title.bn, a.body.en, a.body.bn]) {
        expect(text.length).toBeGreaterThan(10);
        expect(text).not.toMatch(/undefined|NaN|null/);
      }
    }
  });
});

describe("sortAlerts", () => {
  const make = (id: string, severity: FarmAlert["severity"]): FarmAlert => ({
    id,
    riskId: "dry",
    farmId: "f",
    severity,
    title: { en: id, bn: id },
    body: { en: id, bn: id },
    createdAt: "",
    href: "/app/climate",
    isDemo: false,
  });

  it("puts warnings first and keeps the original order otherwise", () => {
    const sorted = sortAlerts([make("a", "watch"), make("b", "warning"), make("c", "watch"), make("d", "warning")]);
    expect(sorted.map((a) => a.id)).toEqual(["b", "d", "a", "c"]);
  });
});

describe("whenLabel and isoDay", () => {
  it("names today, tomorrow and later days in both languages", () => {
    expect(whenLabel("2026-12-05", TODAY, "en")).toBe("today");
    expect(whenLabel("2026-12-06", TODAY, "bn")).toBe("আগামীকাল");
    expect(whenLabel("2026-12-09", TODAY, "en")).toBe("Wednesday 9 December");
    expect(whenLabel("2026-12-09", TODAY, "bn")).toMatch(/[০-৯]/);
  });

  it("handles a day that rolls over a month end", () => {
    expect(whenLabel("2027-01-01", "2026-12-31", "en")).toBe("tomorrow");
  });

  it("does not throw on a malformed date", () => {
    expect(whenLabel("soon", TODAY, "en")).toBe("soon");
  });

  it("formats a local calendar day with zero padding", () => {
    expect(isoDay(new Date(2026, 0, 3, 23, 59))).toBe("2026-01-03");
  });
});
