import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";

vi.mock("@/lib/seeded", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/seeded")>();
  return { ...actual, wait: () => Promise.resolve() };
});

import { cropSquare, heatRgba, hotShare, peakRegion, REGION_LABEL } from "@/lib/heatmap";
import { barHeight, clearShare, COVER_LABEL, ndviColor, shortDate } from "@/lib/ndvi";
import { setServiceMode } from "./config";
import { setConnection } from "./status";
import { explainCropImage } from "./analysis.service";
import { getSatelliteVegetation } from "./vegetation.service";
import { askAdvisor, getAdvisorStatus } from "./advisor.service";
import type { Farm } from "./types";

const memory = new Map<string, string>();
const fetchMock = vi.fn();
const json = (body: unknown, status = 200) =>
  Promise.resolve(
    new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }),
  );

beforeEach(() => {
  memory.clear();
  fetchMock.mockReset();
  setConnection("unknown");
  vi.stubGlobal("window", {
    localStorage: {
      getItem: (k: string) => memory.get(k) ?? null,
      setItem: (k: string, v: string) => void memory.set(k, v),
      removeItem: (k: string) => void memory.delete(k),
    },
    dispatchEvent: () => true,
  });
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

const farm: Farm = {
  id: "farm_abc",
  name: "Rahim's private plot",
  crop: "rice",
  districtId: "bogura",
  lat: 24.8512,
  lng: 89.3711,
  areaAcres: 1,
  plantingDate: "2026-10-01",
  createdAt: "2026-10-01T00:00:00.000Z",
};

describe("heatmap geometry", () => {
  it("crops the centred square the model saw", () => {
    expect(cropSquare(400, 200, 0.875)).toEqual({ sx: 112.5, sy: 12.5, side: 175 });
    expect(cropSquare(200, 400, 1)).toEqual({ sx: 0, sy: 100, side: 200 });
    expect(cropSquare(300, 300, 5).side).toBe(300); // fractions are clamped
    expect(cropSquare(300, 300, 0).side).toBeGreaterThan(0);
  });

  it("names the region holding the strongest cell", () => {
    const grid = Array.from({ length: 8 }, () => Array(8).fill(0));
    grid[0]![0] = 1;
    expect(peakRegion(grid)).toEqual({ row: 0, col: 0, region: "top-left" });
    grid[0]![0] = 0;
    grid[7]![7] = 0.9;
    expect(peakRegion(grid)?.region).toBe("bottom-right");
    grid[7]![7] = 0;
    grid[4]![3] = 0.8;
    expect(peakRegion(grid)?.region).toBe("center");
    grid[4]![3] = 0;
    expect(peakRegion(grid)).toBeNull(); // an all-zero map has no peak
    expect(Object.keys(REGION_LABEL)).toHaveLength(9);
  });

  it("measures how much of the view carried the evidence", () => {
    expect(hotShare([[1, 0], [0, 0]])).toBe(0.25);
    expect(hotShare([[0.6, 0.6], [0.6, 0.6]])).toBe(1);
    expect(hotShare([])).toBe(0);
  });

  it("keeps quiet areas transparent and strong areas opaque", () => {
    expect(heatRgba(0)[3]).toBe(0);
    expect(heatRgba(1)[3]).toBeGreaterThan(190);
    expect(heatRgba(0.5)[3]).toBeGreaterThan(heatRgba(0.2)[3]);
    expect(heatRgba(2)).toEqual(heatRgba(1));
    expect(heatRgba(-1)).toEqual(heatRgba(0));
  });
});

describe("NDVI display", () => {
  it("colours greener ground darker and masked cells distinctly", () => {
    const stops = [0.05, 0.15, 0.25, 0.4, 0.5, 0.7, 0.9].map((v) => ndviColor(v));
    expect(new Set(stops).size).toBe(7);
    expect(ndviColor(null)).toBe(ndviColor(undefined));
    expect(ndviColor(null)).toBe(ndviColor(Number.NaN));
    expect(stops).not.toContain(ndviColor(null));
  });

  it("summarises grids and bars", () => {
    expect(clearShare([[0.4, null], [0.5, null]])).toBe(0.5);
    expect(clearShare([])).toBe(0);
    expect(barHeight(0.4)).toBeCloseTo(0.5);
    expect(barHeight(2)).toBe(1);
    expect(barHeight(-1)).toBeGreaterThan(0);
    expect(Object.keys(COVER_LABEL)).toEqual(["dense", "moderate", "sparse", "bare"]);
    expect(shortDate("2026-11-29", "en")).toMatch(/29/);
  });
});

describe("satellite vegetation service", () => {
  it("asks for the field's own coordinates so browser-only fields resolve", async () => {
    fetchMock.mockReturnValueOnce(json({ status: "ok", snapshots: [] }));
    await getSatelliteVegetation(farm);
    expect(String(fetchMock.mock.calls[0]![0])).toBe(
      "/api/v1/farms/farm_abc/vegetation?lat=24.8512&lng=89.3711",
    );
  });

  it("refuses in Demo mode instead of inventing imagery", async () => {
    setServiceMode("demo");
    await expect(getSatelliteVegetation(farm)).rejects.toMatchObject({ code: "unavailable" });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("surfaces provider outages as unreachable so the UI can say so", async () => {
    fetchMock.mockReturnValueOnce(json({ detail: "The satellite data service could not be reached." }, 503));
    await expect(getSatelliteVegetation(farm)).rejects.toMatchObject({ code: "unavailable", unreachable: true });
  });
});

describe("explain (where the model looked)", () => {
  const photo = () => new File(["image bytes"], "leaf.webp", { type: "image/webp" });

  it("posts the photo and crop to the explain endpoint", async () => {
    fetchMock.mockReturnValueOnce(json({ gridSize: 8, grid: [], diffuse: true }));
    await explainCropImage({ image: photo(), crop: "rice" });
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(String(url)).toBe("/api/v1/crop-scans/explain");
    const body = (init as RequestInit).body as FormData;
    expect(body.get("crop")).toBe("rice");
    expect(body.get("image")).toBeInstanceOf(File);
  });

  it("rejects bad files before any upload and refuses in Demo mode", async () => {
    await expect(
      explainCropImage({ image: new File([], "e.png", { type: "image/png" }), crop: "rice" }),
    ).rejects.toMatchObject({ code: "invalid_input" });
    setServiceMode("demo");
    await expect(explainCropImage({ image: photo(), crop: "rice" })).rejects.toMatchObject({ code: "unavailable" });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("passes server refusals through (e.g. a crop with no model)", async () => {
    fetchMock.mockReturnValueOnce(json({ detail: "No AI model for this crop yet" }, 422));
    await expect(explainCropImage({ image: photo(), crop: "wheat" })).rejects.toMatchObject({
      code: "invalid_input",
      message: "No AI model for this crop yet",
    });
  });
});

describe("advisor client", () => {
  const reply = {
    id: "adv_1", topic: "water_awd", title: "Save water", body: "b", bullets: [], caution: "c",
    followUps: [], kind: "general", mode: "ai", matched: true, sourceCitations: ["Ankur knowledge base: x"],
  };

  it("reads whether the server's advisor is AI-assisted, and stays quiet when it cannot", async () => {
    fetchMock.mockReturnValueOnce(json({ aiEnabled: true, mode: "ai", knowledgeEntries: 10, reviewed: false, note: "" }));
    expect((await getAdvisorStatus())?.aiEnabled).toBe(true);
    expect(String(fetchMock.mock.calls[0]![0])).toBe("/api/v1/advisor/status");

    fetchMock.mockRejectedValueOnce(new TypeError("fetch failed"));
    expect(await getAdvisorStatus()).toBeNull();

    setServiceMode("demo");
    expect(await getAdvisorStatus()).toBeNull();
  });

  it("sends only the crop and its age, never the field's name or location", async () => {
    fetchMock.mockReturnValueOnce(json(reply));
    await askAdvisor("How do I save water?", { farm, lang: "en" });
    const body = JSON.parse(String((fetchMock.mock.calls[0]![1] as RequestInit).body));
    expect(body.crop).toBe("rice");
    expect(typeof body.daysAfterPlanting).toBe("number");
    const text = JSON.stringify(body);
    expect(text).not.toContain("Rahim");
    expect(text).not.toContain("24.85");
    expect(text).not.toContain("farm_abc");
  });

  it("returns the server reply untouched, including mode and sources", async () => {
    fetchMock.mockReturnValueOnce(json(reply));
    const res = await askAdvisor("water", { farm, lang: "en" });
    expect(res.mode).toBe("ai");
    expect(res.sourceCitations).toEqual(["Ankur knowledge base: x"]);
  });

  it("falls back to the local library, flagged as local, when the server is unreachable", async () => {
    fetchMock.mockRejectedValueOnce(new TypeError("fetch failed"));
    const res = await askAdvisor("How do I save water?", { farm, lang: "en" });
    expect(res.mode).toBe("local");
  });

  it("lets the local library try when the server has no topic for the question", async () => {
    fetchMock.mockReturnValueOnce(json({ ...reply, matched: false, mode: "kb", topic: "unmatched" }));
    const res = await askAdvisor("soil test", { farm, lang: "en" });
    expect(res.mode).toBe("local");
  });
});
