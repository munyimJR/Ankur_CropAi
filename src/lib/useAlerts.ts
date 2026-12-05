import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import {
  MAX_ALERT_FIELDS,
  loadAlerts,
  readSnapshot,
  subscribeRead,
  type AlertsResult,
} from "@/services/notifications.service";
import type { FarmAlert } from "./alerts";
import type { Farm } from "@/services/types";

export type ShownAlert = FarmAlert & { read: boolean };

const REFRESH_MS = 15 * 60 * 1000;

/**
 * The alerts for a person's fields. The forecast is looked at once per field and shared (see
 * notifications.service), so the bell badge in the header and the Alerts page do not double the calls.
 */
export function useAlerts(farms: Farm[]) {
  const key = farms
    .slice(0, MAX_ALERT_FIELDS)
    .map((f) => `${f.id}:${f.lat}:${f.lng}`)
    .join("|");
  const [result, setResult] = useState<AlertsResult | null>(null);
  const [settledKey, setSettledKey] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const read = useSyncExternalStore(subscribeRead, readSnapshot, readSnapshot);

  useEffect(() => {
    const id = setInterval(() => setTick((n) => n + 1), REFRESH_MS);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    if (!key) {
      setResult(null);
      setSettledKey(key);
      return;
    }
    let cancelled = false;
    loadAlerts(farms)
      .then((r) => {
        if (!cancelled) setResult(r);
      })
      .catch(() => {
        if (!cancelled) setResult(null);
      })
      .finally(() => {
        if (!cancelled) setSettledKey(key);
      });
    return () => {
      cancelled = true;
    };
    // `farms` is deliberately not a dependency: `key` already captures everything that matters,
    // and the list's identity changes on every reload.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, tick]);

  const alerts: ShownAlert[] = useMemo(() => {
    const readIds = new Set(read);
    return (result?.alerts ?? []).map((a) => ({ ...a, read: readIds.has(a.id) }));
  }, [result, read]);

  return {
    alerts,
    result,
    loading: settledKey !== key,
    unreadCount: alerts.filter((a) => !a.read).length,
  };
}
