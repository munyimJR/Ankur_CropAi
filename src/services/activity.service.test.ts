import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("./http", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./http")>()),
  apiFetch: vi.fn(),
}));

import { apiFetch } from "./http";
import { listLocalActivity, loadActivity, logActivity } from "./activity.service";

const fetchMock = vi.mocked(apiFetch);
const memory = new Map<string, string>();
const STORAGE_KEY = "ankur.v1.activity"; // lib/storage.ts prefixes every key
const text = (en: string) => ({ en, bn: en });

function signIn() {
  memory.set("ankur_auth_token", "token");
}

beforeEach(() => {
  memory.clear();
  fetchMock.mockReset();
  vi.stubGlobal("window", {
    localStorage: {
      getItem: (k: string) => memory.get(k) ?? null,
      setItem: (k: string, v: string) => memory.set(k, v),
      removeItem: (k: string) => memory.delete(k),
    },
    dispatchEvent: () => true,
  });
  vi.stubGlobal("Event", class {});
});

describe("a guest's feed (this device only)", () => {
  it("starts empty: there are no placeholder entries", async () => {
    expect(listLocalActivity()).toEqual([]);
    expect(await loadActivity()).toEqual([]);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("holds exactly what the guest did, newest first", async () => {
    logActivity("farm", text("Added field A"));
    logActivity("scan", text("Crop check (demo): X"));
    const feed = await loadActivity();
    expect(feed.map((i) => i.text.en)).toEqual(["Crop check (demo): X", "Added field A"]);
    expect(feed.every((i) => !Number.isNaN(Date.parse(i.at)))).toBe(true);
  });

  it("drops the invented entries that older versions saved on the device", () => {
    memory.set(
      STORAGE_KEY,
      JSON.stringify([
        { id: "act_seed_1", at: "2026-12-01T00:00:00.000Z", kind: "note", text: text("Satellite pass added for Aman paddy (demo)") },
        { id: "act_real", at: "2026-12-02T00:00:00.000Z", kind: "farm", text: text("Added field B") },
      ]),
    );
    expect(listLocalActivity().map((i) => i.id)).toEqual(["act_real"]);
  });

  it("keeps at most 25 entries", () => {
    for (let i = 0; i < 30; i++) logActivity("note", text(`n${i}`));
    expect(listLocalActivity()).toHaveLength(25);
    expect(listLocalActivity()[0]?.text.en).toBe("n29");
  });
});

describe("a signed-in person's feed (the server's record)", () => {
  it("is read from the server and writes nothing on the device", async () => {
    signIn();
    fetchMock.mockResolvedValue([
      { id: "act_1", at: "2026-12-05T06:00:00+00:00", kind: "scan", text: text("Crop check: no confident diagnosis"), farmId: "farm_1" },
    ]);
    logActivity("farm", text("Added field C")); // the server records this itself
    expect(memory.has(STORAGE_KEY)).toBe(false);

    const feed = await loadActivity(5);
    expect(fetchMock).toHaveBeenCalledWith("/activity?limit=5");
    expect(feed).toEqual([
      { id: "act_1", at: "2026-12-05T06:00:00+00:00", kind: "scan", text: text("Crop check: no confident diagnosis") },
    ]);
  });

  it("never falls back to invented or device-only entries when the server cannot be reached", async () => {
    signIn();
    logActivity("farm", text("ignored"));
    fetchMock.mockRejectedValue(new Error("unreachable"));
    await expect(loadActivity()).rejects.toThrow("unreachable");
  });

  it("uses the device's own record in Offline Demo mode, even when a token is left over", async () => {
    signIn();
    memory.set("ankur_service_mode", "demo");
    logActivity("scan", text("Crop check (demo): Y"));
    expect((await loadActivity()).map((i) => i.text.en)).toEqual(["Crop check (demo): Y"]);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
