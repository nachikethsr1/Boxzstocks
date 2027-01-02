/**
 * V1.9 Historical-Data Validation API client (/api/v19/*).
 *
 * Honesty rules enforced by the UI built on this client:
 * - Every result is SYNTHETIC VALIDATION (adversarial fixtures on temp
 *   stores). Nothing here is real-market performance, and the UI must
 *   keep that label attached to every number it shows.
 * - Scenario evidence carries exact expected-vs-actual numbers; failed
 *   scenarios are displayed as failed, never hidden.
 * Fetchers return null on failure -> honest loading/empty/error states.
 */

export type AnyObj = Record<string, any>;

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T | null> {
  try {
    const res = await fetch(path, { cache: "no-cache", ...init });
    if (!res.ok) return null;
    const data = (await res.json()) as T & { error?: string };
    if (data && typeof data === "object" && "error" in data && data.error) return null;
    return data;
  } catch {
    return null;
  }
}

function postJson<T>(path: string, body: AnyObj): Promise<T | null> {
  return fetchJson<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export const fetchV19Overview = () => fetchJson<AnyObj>("/api/v19/overview");
export const fetchV19Latest = () => fetchJson<AnyObj>("/api/v19/validation/latest");
export const postV19Run = () => postJson<AnyObj>("/api/v19/validation/run", {});

export function fmtVal(v: unknown): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "number") {
    if (!Number.isFinite(v)) return String(v);
    if (Math.abs(v) >= 10000 || (v !== 0 && Math.abs(v) < 0.0001)) return v.toExponential(3);
    return String(Math.round(v * 10000) / 10000);
  }
  if (typeof v === "boolean") return v ? "true" : "false";
  return String(v);
}
