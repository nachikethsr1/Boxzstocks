/**
 * V1.6 Adaptive Decision Intelligence API client (/api/v16/*).
 * Same shared DecisionIntelligenceService backend as the MCP decision tools.
 * Decisions are hypothetical research labels — never transactions.
 * Fetchers return null on failure → honest loading/empty/error states.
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

const enc = encodeURIComponent;

export const fetchV16Overview = () => fetchJson<AnyObj>("/api/v16/overview");
export const fetchV16State = (symbol: string, timeframe: string) =>
  fetchJson<AnyObj>(`/api/v16/state?symbol=${enc(symbol)}&timeframe=${enc(timeframe)}`);
export const fetchLatestDecision = (symbol: string, timeframe: string) =>
  fetchJson<AnyObj>(`/api/v16/decisions/latest?symbol=${enc(symbol)}&timeframe=${enc(timeframe)}`);
export const fetchDecisionHistory = (symbol?: string, decision?: string, limit = 120) => {
  const qs = new URLSearchParams({ limit: String(limit) });
  if (symbol && symbol !== "ALL") qs.set("symbol", symbol);
  if (decision && decision !== "ALL") qs.set("decision", decision);
  return fetchJson<AnyObj>(`/api/v16/decisions?${qs.toString()}`);
};
export const fetchDecision = (id: string) => fetchJson<AnyObj>(`/api/v16/decisions/${enc(id)}`);
export const fetchSnapshot16 = (symbol: string, timeframe: string) =>
  fetchJson<AnyObj>(`/api/v16/snapshot?symbol=${enc(symbol)}&timeframe=${enc(timeframe)}`);
export const fetchScenarios16 = (symbol: string, timeframe: string, horizon: number) =>
  fetchJson<AnyObj>(`/api/v16/scenarios?symbol=${enc(symbol)}&timeframe=${enc(timeframe)}&horizon=${horizon}`);
export const fetchReplayStatus16 = (symbol?: string) =>
  fetchJson<AnyObj>(`/api/v16/replay/status${symbol && symbol !== "ALL" ? `?symbol=${enc(symbol)}` : ""}`);
export const fetchEvaluation16 = (symbol?: string) =>
  fetchJson<AnyObj>(`/api/v16/evaluation${symbol && symbol !== "ALL" ? `?symbol=${enc(symbol)}` : ""}`);
export const fetchPolicies16 = () => fetchJson<AnyObj>("/api/v16/policies");
export const fetchFreshness16 = (symbol: string, timeframe: string) =>
  fetchJson<AnyObj>(`/api/v16/freshness?symbol=${enc(symbol)}&timeframe=${enc(timeframe)}`);

export const evaluateLive16 = (body: AnyObj) => postJson<AnyObj>("/api/v16/decisions/evaluate-live", body);
export const runReplay16 = (body: AnyObj) => postJson<AnyObj>("/api/v16/replay/run", body);
export const runRobustness16 = (body: AnyObj) => postJson<AnyObj>("/api/v16/robustness/run", body);
export const askAnalyst16 = (question: string) => postJson<AnyObj>("/api/v16/analyst/ask", { question });

export const fmtPct = (x: any): string =>
  typeof x === "number" && Number.isFinite(x) ? `${(x * 100).toFixed(2)}%` : "—";
export const fmtNum = (x: any, digits = 4): string =>
  typeof x === "number" && Number.isFinite(x) ? x.toFixed(digits) : "—";
export const fmtTs = (ts: any): string =>
  typeof ts === "number" ? new Date(ts * 1000).toISOString().slice(0, 19).replace("T", " ") : "—";
