import type { ServiceMode } from "./types";

/**
 * Service configuration.
 * By default services point to /api/v1 (the FastAPI backend, proxied by Vite in development
 * and by the host's rewrite rules in production). Users can also switch to Demo Mode in
 * Settings to preview offline/sample states.
 */
export const API_BASE_URL: string =
  (import.meta.env["VITE_API_URL"] as string | undefined) ||
  (import.meta.env["VITE_BACKEND_URL"] as string | undefined) ||
  (import.meta.env["VITE_AGRIPILOT_API_URL"] as string | undefined) ||
  "/api/v1";

const MODE_KEY = "ankur_service_mode";
const LEGACY_MODE_KEY = "agripilot_service_mode";

/** Read on every call (never frozen at import), so the Settings toggle takes effect at once. */
export function getServiceMode(): ServiceMode {
  if (typeof window === "undefined" || !window.localStorage) return "api";
  const stored =
    window.localStorage.getItem(MODE_KEY) ??
    window.localStorage.getItem(LEGACY_MODE_KEY);
  return stored === "demo" ? "demo" : "api";
}

export function setServiceMode(mode: ServiceMode) {
  if (typeof window !== "undefined" && window.localStorage) {
    window.localStorage.setItem(MODE_KEY, mode);
    window.localStorage.removeItem?.(LEGACY_MODE_KEY);
  }
}

export const UPLOAD_LIMITS = {
  maxBytes: 8 * 1024 * 1024,
  acceptedTypes: ["image/jpeg", "image/png", "image/webp"] as const,
};
