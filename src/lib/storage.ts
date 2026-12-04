import type { z } from "zod";

/**
 * Safe localStorage helpers. Every read is validated with a zod schema so corrupted or
 * outdated values fall back to defaults instead of crashing the app.
 */
const PREFIX = "ankur.v1.";
/** Keys written by earlier versions (the project was first called AgriPilot). */
const LEGACY_PREFIX = "agripilot.v1.";

let migrated = false;

function hasStorage(): boolean {
  try {
    return typeof window !== "undefined" && !!window.localStorage;
  } catch {
    return false;
  }
}

/** One-time move of legacy keys to the current prefix, so nobody loses their saved fields. */
export function migrateLegacyStorage(): void {
  if (migrated || !hasStorage()) return;
  migrated = true;
  try {
    const keys = Object.keys(window.localStorage);
    for (const key of keys) {
      if (!key.startsWith(LEGACY_PREFIX)) continue;
      const next = PREFIX + key.slice(LEGACY_PREFIX.length);
      if (window.localStorage.getItem(next) == null) {
        const value = window.localStorage.getItem(key);
        if (value != null) window.localStorage.setItem(next, value);
      }
      window.localStorage.removeItem(key);
    }
  } catch {
    /* storage unavailable or full: the app simply starts fresh */
  }
}

/** Test hook: allow the migration to run again against a fresh fake storage. */
export function resetMigrationForTests(): void {
  migrated = false;
}

export function readStored<T>(
  key: string,
  schema: z.ZodType<T>,
  fallback: T,
): T {
  if (!hasStorage()) return fallback;
  migrateLegacyStorage();
  try {
    const raw = window.localStorage.getItem(PREFIX + key);
    if (raw == null) return fallback;
    const parsed = schema.safeParse(JSON.parse(raw));
    return parsed.success ? parsed.data : fallback;
  } catch {
    return fallback;
  }
}

export function writeStored<T>(key: string, value: T): boolean {
  if (!hasStorage()) return false;
  migrateLegacyStorage();
  try {
    window.localStorage.setItem(PREFIX + key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}

export function removeStored(key: string) {
  if (!hasStorage()) return;
  try {
    window.localStorage.removeItem(PREFIX + key);
  } catch {
    /* ignore */
  }
}

export function clearAllStored() {
  if (!hasStorage()) return;
  try {
    Object.keys(window.localStorage)
      .filter((k) => k.startsWith(PREFIX))
      .forEach((k) => window.localStorage.removeItem(k));
  } catch {
    /* ignore */
  }
}
