import { z } from "zod";
import { alertsForFarm, isoDay, sortAlerts, type FarmAlert } from "@/lib/alerts";
import { readStored, writeStored } from "@/lib/storage";
import { getClimate } from "./climate.service";
import { getServiceMode } from "./config";
import type { ClimateOverview, Farm } from "./types";

/**
 * Alerts are computed on the device from each field's forecast (the same weather the Climate page
 * shows), not stored anywhere. Only which alerts you have read is remembered, per device.
 */

const READ_KEY = "notifications.read";
const MAX_READ_IDS = 200;
/** A guest or small farmer has a handful of fields; this keeps the forecast calls bounded. */
export const MAX_ALERT_FIELDS = 6;
const CACHE_MS = 15 * 60 * 1000;

export interface AlertsResult {
  alerts: FarmAlert[];
  checkedAt: string;
  /** "live" for real forecasts, "sample" for Demo mode's generated weather. */
  source: "live" | "sample";
  fieldsChecked: number;
  /** Fields whose live forecast could not be reached. No alert is invented for them. */
  fieldsUnavailable: number;
}

// ---- Forecast cache (shared by the bell badge and the Alerts page) ---------------------------

const cache = new Map<string, { at: number; promise: Promise<ClimateOverview> }>();

function climateFor(farm: Farm, now: number): Promise<ClimateOverview> {
  const key = `${getServiceMode()}|${farm.id}|${farm.lat.toFixed(3)},${farm.lng.toFixed(3)}`;
  const hit = cache.get(key);
  if (hit && now - hit.at < CACHE_MS) return hit.promise;
  const promise = getClimate(farm);
  cache.set(key, { at: now, promise });
  // Never keep a failure, or the generated stand-in the climate service returns when the server
  // cannot be reached: the next look should try the live forecast again.
  promise
    .then((climate) => {
      if (getServiceMode() === "api" && climate.isDemo) cache.delete(key);
    })
    .catch(() => cache.delete(key));
  return promise;
}

export function clearForecastCache(): void {
  cache.clear();
}

export async function loadAlerts(farms: Farm[], now: Date = new Date()): Promise<AlertsResult> {
  const mode = getServiceMode();
  const today = isoDay(now);
  const subset = farms.slice(0, MAX_ALERT_FIELDS);
  const looked = await Promise.all(
    subset.map(async (farm) => {
      try {
        return { farm, climate: await climateFor(farm, now.getTime()) };
      } catch {
        return { farm, climate: null };
      }
    }),
  );

  const alerts: FarmAlert[] = [];
  let unavailable = 0;
  for (const { farm, climate } of looked) {
    // In live mode the climate service quietly falls back to generated weather when the server
    // cannot be reached. An alert made from that would pass fiction off as a forecast.
    if (!climate || (mode === "api" && climate.isDemo)) {
      unavailable += 1;
      continue;
    }
    alerts.push(...alertsForFarm(farm, climate, today));
  }
  return {
    alerts: sortAlerts(alerts),
    checkedAt: now.toISOString(),
    source: mode === "api" ? "live" : "sample",
    fieldsChecked: subset.length,
    fieldsUnavailable: unavailable,
  };
}

// ---- Which alerts have been read (a tiny external store, so every screen agrees) -------------

const listeners = new Set<() => void>();
let snapshot: readonly string[] | null = null;

export function readSnapshot(): readonly string[] {
  snapshot ??= readStored(READ_KEY, z.array(z.string()), []);
  return snapshot;
}

export function subscribeRead(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function save(ids: readonly string[]) {
  snapshot = ids.slice(-MAX_READ_IDS);
  writeStored(READ_KEY, snapshot);
  listeners.forEach((listener) => listener());
}

export function markRead(id: string) {
  const ids = readSnapshot();
  if (!ids.includes(id)) save([...ids, id]);
}

export function markUnread(id: string) {
  const ids = readSnapshot();
  if (ids.includes(id)) save(ids.filter((x) => x !== id));
}

export function markAllRead(ids: readonly string[]) {
  const current = readSnapshot();
  const missing = ids.filter((id) => !current.includes(id));
  if (missing.length) save([...current, ...missing]);
}

/** Test hook: forget the in-memory copy so the next read goes back to storage. */
export function resetReadStateForTests() {
  snapshot = null;
  listeners.clear();
}
