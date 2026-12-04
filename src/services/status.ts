import { useSyncExternalStore } from "react";

/**
 * Whether the Ankur API is reachable, as observed by real requests. The UI shows this so
 * that sample data shown because the server is down is never mistaken for live data.
 */
export type ConnectionState = "unknown" | "online" | "offline";

let state: ConnectionState = "unknown";
const listeners = new Set<() => void>();

export function getConnection(): ConnectionState {
  return state;
}

export function setConnection(next: ConnectionState): void {
  if (next === state) return;
  state = next;
  listeners.forEach((l) => l());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useConnection(): ConnectionState {
  return useSyncExternalStore(subscribe, getConnection, getConnection);
}
