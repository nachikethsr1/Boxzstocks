/**
 * V1.8 Historical Data Infrastructure API client (/api/v18/*).
 *
 * Honesty rules enforced by the UI built on this client:
 * - Dataset A is RESEARCH ONLY (zero records) and is labelled as such.
 * - Dataset B is SYNTHETIC and is never displayed as real observations.
 * - Dataset C is METADATA (no prices).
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

export const fetchV18Overview = () => fetchJson<AnyObj>("/api/v18/overview");
export const fetchV18Providers = () => fetchJson<AnyObj>("/api/v18/providers");
export const fetchV18Coverage = () => fetchJson<AnyObj>("/api/v18/coverage");
export const fetchV18Quality = () => fetchJson<AnyObj>("/api/v18/quality");
export const fetchV18Licensing = () => fetchJson<AnyObj>("/api/v18/licensing");
export const fetchV18Runs = (limit = 20) =>
  fetchJson<AnyObj>(`/api/v18/ingestion/runs?limit=${limit}`);

export const postGateCheck = (providerId: string, purpose: string) =>
  postJson<AnyObj>("/api/v18/gate/check", { provider_id: providerId, purpose });

export const postIngestDatasetB = (body: {
  timeframe?: string;
  instrument_id?: string;
  limit?: number;
}) => postJson<AnyObj>("/api/v18/ingest/dataset-b", body);

export function fmtTs(ts?: number | null): string {
  if (ts === null || ts === undefined) return "—";
  return new Date(ts * 1000).toISOString().slice(0, 10);
}

export function fmtNum(v: unknown): string {
  const n = typeof v === "number" ? v : Number(v ?? NaN);
  return Number.isFinite(n) ? n.toLocaleString("en-US") : "—";
}
