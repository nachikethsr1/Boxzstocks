/**
 * V1.5 Research Engine API client (/api/v15/*).
 * Same shared ResearchService backend as the MCP research tools.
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

export const fetchOverview = () => fetchJson<AnyObj>("/api/v15/overview");
export const fetchSystem = () => fetchJson<AnyObj>("/api/v15/system");
export const fetchProviders = () => fetchJson<AnyObj>("/api/v15/providers");
export const fetchInstruments = () => fetchJson<AnyObj>("/api/v15/instruments");
export const fetchCandles15 = (symbol: string, timeframe: string, limit = 1500) =>
  fetchJson<AnyObj>(`/api/v15/candles?symbol=${symbol}&timeframe=${timeframe}&limit=${limit}`);
export const fetchFeatures15 = (symbol: string, timeframe: string, names: string, limit = 800) =>
  fetchJson<AnyObj>(`/api/v15/features?symbol=${symbol}&timeframe=${timeframe}&names=${names}&limit=${limit}`);
export const fetchQuality15 = (symbol: string, timeframe: string) =>
  fetchJson<AnyObj>(`/api/v15/quality?symbol=${symbol}&timeframe=${timeframe}`);
export const fetchStrategies = () => fetchJson<AnyObj>("/api/v15/strategies");
export const fetchBacktests = (strategyId?: string, symbol?: string) =>
  fetchJson<AnyObj>(`/api/v15/backtests?limit=60${strategyId ? `&strategy_id=${strategyId}` : ""}${symbol ? `&symbol=${symbol}` : ""}`);
export const fetchBacktest = (id: string) => fetchJson<AnyObj>(`/api/v15/backtests/${id}`);
export const fetchExperiments = () => fetchJson<AnyObj>("/api/v15/experiments?limit=60");
export const fetchModelEvals = () => fetchJson<AnyObj>("/api/v15/model-evaluations?limit=10");

export const runBacktest = (body: AnyObj) => postJson<AnyObj>("/api/v15/backtests/run", body);
export const runRobustness = (body: AnyObj) => postJson<AnyObj>("/api/v15/robustness/run", body);
export const runMlComparison = (body: AnyObj) => postJson<AnyObj>("/api/v15/ml/run", body);
export const askAnalyst = (question: string, timeframe = "5m") =>
  postJson<AnyObj>("/api/v15/analyst/ask", { question, timeframe });

export function fmtPct(x: number | null | undefined, digits = 2): string {
  if (x === null || x === undefined || !Number.isFinite(x)) return "—";
  return `${(x * 100).toFixed(digits)}%`;
}

export function fmtSignedPct(x: number | null | undefined, digits = 2): string {
  if (x === null || x === undefined || !Number.isFinite(x)) return "—";
  const v = x * 100;
  return `${v >= 0 ? "+" : ""}${v.toFixed(digits)}%`;
}

export function fmtNum(x: number | null | undefined, digits = 3): string {
  if (x === null || x === undefined || !Number.isFinite(x)) return "—";
  return Number(x).toFixed(digits);
}
