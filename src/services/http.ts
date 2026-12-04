import { API_BASE_URL } from "./config";
import { readStored } from "@/lib/storage";
import { setConnection } from "./status";
import { z } from "zod";

export type ServiceErrorCode =
  | "network"
  | "timeout"
  | "unavailable"
  | "invalid_input"
  | "server"
  | "not_found"
  | "unauthorized"
  | "forbidden"
  | "conflict"
  | "rate_limited";

/** Codes that mean "the server could not be reached", as opposed to "the server said no". */
export const UNREACHABLE_CODES: readonly ServiceErrorCode[] = [
  "network",
  "timeout",
  "unavailable",
];

export class ServiceError extends Error {
  code: ServiceErrorCode;
  constructor(code: ServiceErrorCode, message?: string) {
    super(message ?? code);
    this.name = "ServiceError";
    this.code = code;
  }
  get unreachable(): boolean {
    return UNREACHABLE_CODES.includes(this.code);
  }
}

const TOKEN_KEY = "ankur_auth_token";
const LEGACY_TOKEN_KEY = "agripilot_auth_token";

export function getAuthToken(): string | null {
  if (typeof window === "undefined" || !window.localStorage) return null;
  return (
    window.localStorage.getItem(TOKEN_KEY) ??
    window.localStorage.getItem(LEGACY_TOKEN_KEY)
  );
}

export function setAuthToken(token: string) {
  if (typeof window !== "undefined" && window.localStorage) {
    window.localStorage.setItem(TOKEN_KEY, token);
    window.localStorage.removeItem?.(LEGACY_TOKEN_KEY);
  }
}

export function clearAuthToken() {
  if (typeof window !== "undefined" && window.localStorage) {
    window.localStorage.removeItem(TOKEN_KEY);
    window.localStorage.removeItem(LEGACY_TOKEN_KEY);
  }
}

/** Pull a readable message out of a FastAPI error body ({detail: string | [{msg, loc}]}). */
export function extractDetail(body: unknown): string | undefined {
  if (!body || typeof body !== "object") return undefined;
  const detail = (body as { detail?: unknown }).detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as { msg?: unknown };
    if (typeof first?.msg === "string")
      return first.msg.replace(/^Value error,\s*/i, "");
  }
  return undefined;
}

function codeForStatus(status: number): ServiceErrorCode {
  if (status === 401) return "unauthorized";
  if (status === 403) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
  if (status === 429) return "rate_limited";
  if (status === 400 || status === 413 || status === 415 || status === 422)
    return "invalid_input";
  if (status === 502 || status === 503 || status === 504) return "unavailable";
  return "server";
}

/** Typed fetch wrapper for the FastAPI backend. */
export async function apiFetch<T>(
  path: string,
  init: RequestInit = {},
  timeoutMs = 30000,
): Promise<T> {
  const token = getAuthToken();
  const headers = new Headers(init.headers || {});

  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  const cleanBase = API_BASE_URL.replace(/\/$/, "");
  const cleanPath = path.startsWith("/") ? path : `/${path}`;
  const fullUrl = `${cleanBase}${cleanPath}`;

  try {
    const res = await fetch(fullUrl, {
      ...init,
      headers,
      signal: controller.signal,
    });
    // Any HTTP answer means the server is reachable, except gateway-level failures.
    setConnection(
      res.status === 502 || res.status === 503 || res.status === 504
        ? "offline"
        : "online",
    );

    if (!res.ok) {
      const body = await res.json().catch(() => null);
      const detail = extractDetail(body);
      if (res.status === 401 && token) clearAuthToken();
      throw new ServiceError(
        codeForStatus(res.status),
        detail ?? `HTTP ${res.status}`,
      );
    }
    if (res.status === 204) return undefined as T;
    return (await res.json()) as T;
  } catch (err) {
    if (err instanceof ServiceError) throw err;
    setConnection("offline");
    if (err instanceof DOMException && err.name === "AbortError")
      throw new ServiceError("timeout", "Network request timed out");
    throw new ServiceError("network", "Failed to reach backend API");
  } finally {
    clearTimeout(timer);
  }
}

/** Demo-only switch (Settings → "Simulate connection problems") to preview error states. */
export function maybeSimulateFailure() {
  const simulate = readStored(
    "profile",
    z.object({ simulateErrors: z.boolean() }).passthrough(),
    {
      simulateErrors: false,
    },
  ).simulateErrors;
  if (simulate)
    throw new ServiceError(
      "network",
      "Simulated connection problem (demo setting)",
    );
}

export function newId(prefix: string) {
  const rnd =
    typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID().slice(0, 8)
      : Math.random().toString(36).slice(2, 10);
  return `${prefix}_${Date.now().toString(36)}${rnd}`;
}
