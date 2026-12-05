import { z } from "zod";
import { readStored, writeStored } from "@/lib/storage";
import { getServiceMode } from "./config";
import { apiFetch, getAuthToken, newId } from "./http";
import type { ActivityItem, LocalizedText } from "./types";

/**
 * "Recent activity" shows only things that really happened.
 *
 *  - Signed in, live mode: the server keeps the person's activity (fields added, leaves checked, notes
 *    written, advisor questions asked) and this reads it back. Nothing is written on the device.
 *  - A guest, or Offline Demo mode: only what that person did on this device, kept locally.
 *
 * There are no placeholder entries. A new account sees an empty feed.
 */

const KEY = "activity";
const MAX_LOCAL = 25;
const schema = z.array(
  z.object({
    id: z.string(),
    at: z.string(),
    kind: z.enum(["farm", "scan", "note", "alert", "advisor"]),
    text: z.object({ en: z.string(), bn: z.string() }),
  }),
);

/** Older versions pre-filled the device's feed with three invented entries; never show those. */
const isLegacyPlaceholder = (item: ActivityItem) => item.id.startsWith("act_seed_");

function serverKeepsActivity(): boolean {
  return getServiceMode() === "api" && !!getAuthToken();
}

/** What this device has recorded (a guest's own actions). */
export function listLocalActivity(): ActivityItem[] {
  return readStored(KEY, schema, []).filter((item) => !isLegacyPlaceholder(item));
}

interface ServerActivity {
  id: string;
  at: string;
  kind: ActivityItem["kind"];
  text: LocalizedText;
}

/** The feed to show, newest first. Rejects when a signed-in person's feed cannot be fetched. */
export async function loadActivity(limit = 10): Promise<ActivityItem[]> {
  if (!serverKeepsActivity()) return listLocalActivity().slice(0, limit);
  const rows = await apiFetch<ServerActivity[]>(`/activity?limit=${limit}`);
  return rows.map(({ id, at, kind, text }) => ({ id, at, kind, text }));
}

/** Record something the person just did. A no-op when the server is already recording it. */
export function logActivity(kind: ActivityItem["kind"], text: LocalizedText) {
  if (serverKeepsActivity()) return;
  const items = [
    { id: newId("act"), at: new Date().toISOString(), kind, text },
    ...listLocalActivity(),
  ].slice(0, MAX_LOCAL);
  writeStored(KEY, items);
  if (typeof window !== "undefined")
    window.dispatchEvent(new Event("ankur:activity"));
}
