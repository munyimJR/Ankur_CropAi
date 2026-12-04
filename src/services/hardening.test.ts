import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { z } from "zod";

// Skip the artificial progress delays so the fallback path runs instantly in tests.
vi.mock("@/lib/seeded", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/seeded")>();
  return { ...actual, wait: () => Promise.resolve() };
});

import { readStored, resetMigrationForTests } from "@/lib/storage";
import { describeError } from "@/lib/errors";
import * as config from "./config";
import { getServiceMode, setServiceMode } from "./config";
import {
  apiFetch,
  clearAuthToken,
  extractDetail,
  getAuthToken,
  ServiceError,
  setAuthToken,
} from "./http";
import { getConnection, setConnection } from "./status";
import {
  analyzeCropImage,
  fetchCropCoverage,
  resetCoverageCacheForTests,
} from "./analysis.service";
import { getObservations, isServerField } from "./vegetation.service";
import type { Farm } from "./types";

const memory = new Map<string, string>();
const fetchMock = vi.fn();

function json(body: unknown, status = 200) {
  return Promise.resolve(
    new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    }),
  );
}

beforeEach(() => {
  memory.clear();
  fetchMock.mockReset();
  setConnection("unknown");
  resetMigrationForTests();
  resetCoverageCacheForTests();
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

const guestFarm: Farm = {
  id: "farm_local_abc",
  name: "My plot",
  crop: "rice",
  districtId: "bogura",
  lat: 24.85,
  lng: 89.37,
  areaAcres: 1,
  plantingDate: "2026-07-01",
  createdAt: "2026-07-01T00:00:00.000Z",
};
const sampleFarm: Farm = { ...guestFarm, id: "farm_sample_bogura", sample: true };

describe("legacy storage migration", () => {
  it("moves agripilot.v1.* keys to ankur.v1.* and removes the old ones", () => {
    // A real Storage lists its keys via Object.keys; emulate that for this fake.
    const keys = ["agripilot.v1.lang", "agripilot.v1.fields"];
    memory.set("agripilot.v1.lang", JSON.stringify("bn"));
    memory.set("agripilot.v1.fields", JSON.stringify([]));
    vi.stubGlobal("window", {
      localStorage: Object.assign(Object.create(null), {
        getItem: (k: string) => memory.get(k) ?? null,
        setItem: (k: string, v: string) => void memory.set(k, v),
        removeItem: (k: string) => void memory.delete(k),
        ...Object.fromEntries(keys.map((k) => [k, memory.get(k)])),
      }),
      dispatchEvent: () => true,
    });
    expect(readStored("lang", z.enum(["en", "bn"]), "en")).toBe("bn");
    expect(memory.has("ankur.v1.lang")).toBe(true);
    expect(memory.has("agripilot.v1.lang")).toBe(false);
  });
});

describe("service mode and token storage", () => {
  it("reads the service mode on every call instead of freezing it at import", () => {
    expect("SERVICE_MODE" in config).toBe(false);
    expect(getServiceMode()).toBe("api");
    setServiceMode("demo");
    expect(getServiceMode()).toBe("demo");
    setServiceMode("api");
    expect(getServiceMode()).toBe("api");
  });

  it("uses the Ankur token key but still honours a legacy token", () => {
    memory.set("agripilot_auth_token", "legacy-token");
    expect(getAuthToken()).toBe("legacy-token");
    setAuthToken("new-token");
    expect(memory.get("ankur_auth_token")).toBe("new-token");
    expect(memory.has("agripilot_auth_token")).toBe(false);
    clearAuthToken();
    expect(getAuthToken()).toBeNull();
  });
});

describe("apiFetch error handling", () => {
  it("extracts readable details from FastAPI error bodies", () => {
    expect(extractDetail({ detail: "Incorrect email or password" })).toBe(
      "Incorrect email or password",
    );
    expect(
      extractDetail({ detail: [{ msg: "Value error, Password must be at least 8 characters long" }] }),
    ).toBe("Password must be at least 8 characters long");
    expect(extractDetail(null)).toBeUndefined();
    expect(extractDetail({ detail: 5 })).toBeUndefined();
  });

  it.each([
    [401, "unauthorized"],
    [403, "forbidden"],
    [404, "not_found"],
    [409, "conflict"],
    [413, "invalid_input"],
    [422, "invalid_input"],
    [429, "rate_limited"],
    [503, "unavailable"],
    [500, "server"],
  ])("maps HTTP %i to %s", async (status, code) => {
    fetchMock.mockReturnValueOnce(json({ detail: "nope" }, status));
    await expect(apiFetch("/x")).rejects.toMatchObject({ code, message: "nope" });
  });

  it("tracks connection state from real requests", async () => {
    fetchMock.mockReturnValueOnce(json({ ok: true }));
    await apiFetch("/ok");
    expect(getConnection()).toBe("online");

    fetchMock.mockRejectedValueOnce(new TypeError("fetch failed"));
    await expect(apiFetch("/down")).rejects.toMatchObject({ code: "network" });
    expect(getConnection()).toBe("offline");

    // A refusal (4xx) still proves the server is reachable.
    fetchMock.mockReturnValueOnce(json({ detail: "bad" }, 422));
    await expect(apiFetch("/bad")).rejects.toBeInstanceOf(ServiceError);
    expect(getConnection()).toBe("online");

    // A gateway failure means the backend is not really there.
    fetchMock.mockReturnValueOnce(json({ detail: "x" }, 503));
    await expect(apiFetch("/gw")).rejects.toMatchObject({ code: "unavailable" });
    expect(getConnection()).toBe("offline");
  });

  it("only drops the stored token on 401 when one was actually sent", async () => {
    fetchMock.mockReturnValueOnce(json({ detail: "Incorrect email or password" }, 401));
    await expect(apiFetch("/auth/login")).rejects.toMatchObject({ code: "unauthorized" });

    setAuthToken("abc");
    fetchMock.mockReturnValueOnce(json({ detail: "expired" }, 401));
    await expect(apiFetch("/auth/me")).rejects.toMatchObject({ code: "unauthorized" });
    expect(getAuthToken()).toBeNull();
  });

  it("sends the bearer token and handles 204 responses", async () => {
    setAuthToken("tok");
    fetchMock.mockReturnValueOnce(Promise.resolve(new Response(null, { status: 204 })));
    await expect(apiFetch("/auth/me", { method: "DELETE" })).resolves.toBeUndefined();
    const init = fetchMock.mock.calls[0]![1] as RequestInit;
    expect((init.headers as Headers).get("Authorization")).toBe("Bearer tok");
  });
});

describe("describeError", () => {
  it("gives context-aware, bilingual messages", () => {
    const bad = new ServiceError("unauthorized", "Incorrect email or password");
    expect(describeError(bad, "login").en).toMatch(/incorrect email or password/i);
    expect(describeError(bad, "general").en).toMatch(/session has ended/i);
    expect(describeError(new ServiceError("conflict")).en).toMatch(/already registered/i);
    expect(describeError(new ServiceError("rate_limited")).bn).toBeTruthy();
    expect(describeError(new ServiceError("network")).en).toMatch(/can't reach/i);
    expect(
      describeError(new ServiceError("invalid_input", "Password must be at least 8 characters long")).en,
    ).toBe("Password must be at least 8 characters long");
    expect(describeError(new Error("boom")).en).toMatch(/something went wrong/i);
  });
});

describe("field history", () => {
  it("calls the real observations endpoint (no doubled /v1) for a signed-in user's field", async () => {
    setAuthToken("tok");
    expect(isServerField(guestFarm)).toBe(true);
    fetchMock.mockReturnValueOnce(json([]));
    await getObservations(guestFarm);
    const url = String(fetchMock.mock.calls[0]![0]);
    expect(url).toBe("/api/v1/farms/farm_local_abc/observations");
    expect(url).not.toContain("/v1/v1");
  });

  it("reads sample-field history from the API even for guests", async () => {
    fetchMock.mockReturnValueOnce(json([{ id: "obs_sample_1" }]));
    const rows = await getObservations(sampleFarm);
    expect(String(fetchMock.mock.calls[0]![0])).toContain("/farms/farm_sample_bogura/observations");
    expect(rows).toEqual([{ id: "obs_sample_1" }]);
  });

  it("does not call the API for a guest's browser-only field", async () => {
    expect(isServerField(guestFarm)).toBe(false);
    const rows = await getObservations(guestFarm);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(rows.length).toBeGreaterThan(0);
  });

  it("falls back to generated history when the server is unreachable", async () => {
    fetchMock.mockRejectedValueOnce(new TypeError("fetch failed"));
    const rows = await getObservations(sampleFarm);
    expect(rows.some((r) => r.kind === "satellite")).toBe(true);
  });
});

describe("crop analysis honesty", () => {
  const photo = () => new File(["image bytes"], "leaf.webp", { type: "image/webp" });

  it("returns the real server result untouched", async () => {
    const real = { id: "scan_1", isDemo: false, condition: { name: { en: "Leaf blast", bn: "ব্লাস্ট" } } };
    fetchMock.mockReturnValueOnce(json(real));
    const res = await analyzeCropImage({ image: photo(), crop: "rice" });
    expect(res).toMatchObject({ id: "scan_1", isDemo: false });
    expect(res.isFallback).toBeUndefined();
    expect(String(fetchMock.mock.calls[0]![0])).toBe("/api/v1/crop-scans");
  });

  it("flags a browser-generated sample as a fallback when the server is unreachable", async () => {
    fetchMock.mockRejectedValueOnce(new TypeError("fetch failed"));
    const res = await analyzeCropImage({ image: photo(), crop: "rice" });
    expect(res.isDemo).toBe(true);
    expect(res.isFallback).toBe(true);
    expect(res.model.mode).toBe("demo");
  });

  it("does NOT invent a result when the server refuses the request", async () => {
    fetchMock.mockReturnValueOnce(json({ detail: "Too many scan requests." }, 429));
    await expect(analyzeCropImage({ image: photo(), crop: "rice" })).rejects.toMatchObject({
      code: "rate_limited",
    });
    fetchMock.mockReturnValueOnce(json({ detail: "Corrupted image" }, 400));
    await expect(analyzeCropImage({ image: photo(), crop: "rice" })).rejects.toMatchObject({
      code: "invalid_input",
    });
  });

  it("marks plain demo-mode results as demo but not as a fallback", async () => {
    setServiceMode("demo");
    const res = await analyzeCropImage({ image: photo(), crop: "potato" });
    expect(res.isDemo).toBe(true);
    expect(res.isFallback).toBe(false);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("caches crop coverage but retries after a failure", async () => {
    fetchMock.mockRejectedValueOnce(new TypeError("fetch failed"));
    await expect(fetchCropCoverage()).rejects.toBeInstanceOf(ServiceError);
    fetchMock.mockReturnValueOnce(json([{ crop: "rice", supported: true, classes: [] }]));
    expect(await fetchCropCoverage()).toHaveLength(1);
    await fetchCropCoverage();
    expect(fetchMock).toHaveBeenCalledTimes(2); // second success came from the cache
  });
});

describe("published credentials stay out of the app", () => {
  it("has no hard-coded admin credentials in frontend source", () => {
    const root = join(__dirname, "..");
    const offenders: string[] = [];
    const walk = (dir: string) => {
      for (const name of readdirSync(dir)) {
        const full = join(dir, name);
        if (statSync(full).isDirectory()) walk(full);
        else if (/\.(tsx?|css)$/.test(name) && !/\.test\./.test(name)) {
          const text = readFileSync(full, "utf8");
          if (/admin123456|polash\s*\/\s*2002|["']2002["']/.test(text)) offenders.push(full);
        }
      }
    };
    walk(root);
    expect(offenders).toEqual([]);
  });
});
