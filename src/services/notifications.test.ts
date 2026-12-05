import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ClimateOverview, Farm } from "./types";

vi.mock("./climate.service", () => ({ getClimate: vi.fn() }));

import { getClimate } from "./climate.service";
import {
  MAX_ALERT_FIELDS,
  clearForecastCache,
  loadAlerts,
  markAllRead,
  markRead,
  markUnread,
  readSnapshot,
  resetReadStateForTests,
  subscribeRead,
} from "./notifications.service";

const mocked = vi.mocked(getClimate);
const memory = new Map<string, string>();

function farmNamed(id: string, lat = 24.86): Farm {
  return {
    id,
    name: `Field ${id}`,
    crop: "rice",
    districtId: "bogura",
    lat,
    lng: 89.36,
    areaAcres: 1,
    plantingDate: "2026-07-28",
    createdAt: "2026-07-20T08:00:00.000Z",
  };
}

function overview(over: Partial<ClimateOverview> = {}): ClimateOverview {
  return {
    farmId: "x",
    isDemo: false,
    forecast: [{ date: "2026-12-05", condition: "storm", maxC: 28, minC: 20, rainMm: 60, rainChance: 90, humidity: 88 }],
    history: [],
    current: { tempC: 27, feelsLikeC: 30, humidity: 60, windKph: 9, rainMm24h: 0, condition: "rain", updatedAt: "2026-12-05T06:00:00.000Z", isDemo: false },
    risks: [
      { id: "heavyRain", level: "high", score: 90 },
      { id: "heat", level: "low", score: 10 },
      { id: "fungal", level: "low", score: 10 },
      { id: "dry", level: "low", score: 10 },
    ],
    ...over,
  };
}

const NOW = new Date(2026, 11, 5, 9, 30);

beforeEach(() => {
  memory.clear();
  vi.stubGlobal("window", {
    localStorage: {
      getItem: (k: string) => memory.get(k) ?? null,
      setItem: (k: string, v: string) => memory.set(k, v),
      removeItem: (k: string) => memory.delete(k),
    },
  });
  mocked.mockReset();
  clearForecastCache();
  resetReadStateForTests();
});

describe("loadAlerts", () => {
  it("makes live alerts from live forecasts", async () => {
    mocked.mockResolvedValue(overview());
    const r = await loadAlerts([farmNamed("a")], NOW);
    expect(r.source).toBe("live");
    expect(r.alerts).toHaveLength(1);
    expect(r.alerts[0]?.isDemo).toBe(false);
    expect(r.fieldsChecked).toBe(1);
    expect(r.fieldsUnavailable).toBe(0);
  });

  it("makes no alert from the stand-in weather the climate service falls back to when the server is down", async () => {
    mocked.mockResolvedValue(overview({ isDemo: true }));
    const r = await loadAlerts([farmNamed("a")], NOW);
    expect(r.alerts).toEqual([]);
    expect(r.fieldsUnavailable).toBe(1);
  });

  it("labels alerts as sample weather in Demo mode", async () => {
    memory.set("ankur_service_mode", "demo");
    mocked.mockResolvedValue(overview({ isDemo: true }));
    const r = await loadAlerts([farmNamed("a")], NOW);
    expect(r.source).toBe("sample");
    expect(r.alerts[0]?.isDemo).toBe(true);
    expect(r.fieldsUnavailable).toBe(0);
  });

  it("counts a field whose forecast fails as unavailable and still alerts for the others", async () => {
    mocked.mockImplementation(async (farm) => {
      if (farm.id === "bad") throw new Error("offline");
      return overview();
    });
    const r = await loadAlerts([farmNamed("bad"), farmNamed("ok", 24.9)], NOW);
    expect(r.alerts).toHaveLength(1);
    expect(r.fieldsUnavailable).toBe(1);
    expect(r.fieldsChecked).toBe(2);
  });

  it("asks for each field's forecast once within the cache window, and again after a failure", async () => {
    mocked.mockResolvedValue(overview());
    await loadAlerts([farmNamed("a")], NOW);
    await loadAlerts([farmNamed("a")], NOW);
    expect(mocked).toHaveBeenCalledTimes(1);

    clearForecastCache();
    mocked.mockReset();
    mocked.mockRejectedValueOnce(new Error("offline")).mockResolvedValue(overview());
    expect((await loadAlerts([farmNamed("a")], NOW)).fieldsUnavailable).toBe(1);
    expect((await loadAlerts([farmNamed("a")], NOW)).fieldsUnavailable).toBe(0);
    expect(mocked).toHaveBeenCalledTimes(2);
  });

  it("does not cache the generated stand-in, so the next look retries the live forecast", async () => {
    mocked.mockResolvedValueOnce(overview({ isDemo: true })).mockResolvedValue(overview());
    await loadAlerts([farmNamed("a")], NOW);
    await new Promise((resolve) => setTimeout(resolve, 0)); // let the cache clean-up run
    const second = await loadAlerts([farmNamed("a")], NOW);
    expect(second.alerts).toHaveLength(1);
    expect(mocked).toHaveBeenCalledTimes(2);
  });

  it("looks at no more than the first few fields", async () => {
    mocked.mockResolvedValue(overview());
    const many = Array.from({ length: MAX_ALERT_FIELDS + 4 }, (_, i) => farmNamed(`f${i}`, 24 + i / 10));
    const r = await loadAlerts(many, NOW);
    expect(r.fieldsChecked).toBe(MAX_ALERT_FIELDS);
    expect(mocked).toHaveBeenCalledTimes(MAX_ALERT_FIELDS);
  });
});

describe("read state", () => {
  it("remembers what was read, keeps one stable snapshot between changes, and tells subscribers", () => {
    const heard = vi.fn();
    const stop = subscribeRead(heard);
    const before = readSnapshot();
    expect(readSnapshot()).toBe(before);

    markRead("a");
    expect(readSnapshot()).toEqual(["a"]);
    expect(readSnapshot()).not.toBe(before);
    expect(heard).toHaveBeenCalledTimes(1);

    markRead("a"); // no change, no noise
    expect(heard).toHaveBeenCalledTimes(1);

    markAllRead(["a", "b", "c"]);
    expect(readSnapshot()).toEqual(["a", "b", "c"]);

    markUnread("b");
    expect(readSnapshot()).toEqual(["a", "c"]);
    stop();
    markRead("z");
    expect(heard).toHaveBeenCalledTimes(3);
  });

  it("survives a reload and ignores corrupted storage", () => {
    markRead("kept");
    resetReadStateForTests();
    expect(readSnapshot()).toEqual(["kept"]);

    memory.set("ankur.v1.notifications.read", "{broken");
    resetReadStateForTests();
    expect(readSnapshot()).toEqual([]);
  });

  it("does not grow without bound", () => {
    markAllRead(Array.from({ length: 300 }, (_, i) => `id${i}`));
    expect(readSnapshot().length).toBe(200);
    expect(readSnapshot().at(-1)).toBe("id299");
  });
});
