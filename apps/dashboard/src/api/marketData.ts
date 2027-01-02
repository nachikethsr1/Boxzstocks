/** Market-data REST client (same backend as the MCP server).

Endpoints are served by `python3 -m data.rest_api` and proxied by Vite
under the relative /api path. All candles carry provenance (source +
quality); nothing here fabricates missing bars.
*/

export interface Candle {
  symbol: string;
  timeframe: string;
  ts: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  source: "fictional" | "historical" | "simulated";
  quality: "observed" | "resampled" | "partial" | "simulated";
}

export interface ReplayStatus {
  initialized: boolean;
  mode?: string;
  symbol?: string;
  timeframe?: string;
  total?: number;
  emitted?: number;
  remaining?: number;
  playing?: boolean;
  finished?: boolean;
  speed_items_per_second?: number;
  dataset_hash?: string;
  emission_hash?: string;
  message?: string;
}

const TIMEFRAME_SECONDS: Record<string, number> = {
  "1m": 60,
  "5m": 300,
  "15m": 900,
  "1h": 3600,
  "1d": 86400,
};

export function timeframeSeconds(tf: string): number {
  return TIMEFRAME_SECONDS[tf] ?? 60;
}

async function getJson<T>(path: string): Promise<T> {
  const resp = await fetch(path, { cache: "no-store" });
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const body = (await resp.json()) as { error?: string };
      if (body.error) detail = body.error;
    } catch {
      /* keep default detail */
    }
    throw new Error(detail);
  }
  return (await resp.json()) as T;
}

export async function fetchHealth(): Promise<boolean> {
  try {
    const data = await getJson<{ status: string }>("/api/health");
    return data.status === "ok";
  } catch {
    return false;
  }
}

export async function fetchCandles(
  symbol: string,
  timeframe: string,
  limit = 1000,
): Promise<Candle[]> {
  const data = await getJson<{ candles: Candle[] }>(
    `/api/candles?symbol=${encodeURIComponent(symbol)}&timeframe=${timeframe}&limit=${limit}`,
  );
  return data.candles;
}

export interface QualityReport {
  symbol: string;
  timeframe: string;
  bar_count: number;
  expected_bars: number;
  missing_count: number;
  coverage: number;
  by_quality: Record<string, number>;
  by_source: Record<string, number>;
}

export async function fetchQuality(symbol: string, timeframe: string): Promise<QualityReport | null> {
  try {
    const data = await getJson<{ reports: QualityReport[] }>(
      `/api/quality?symbol=${encodeURIComponent(symbol)}&timeframe=${timeframe}`,
    );
    return data.reports[0] ?? null;
  } catch {
    return null;
  }
}

export async function fetchReplayStatus(): Promise<ReplayStatus> {
  return getJson<ReplayStatus>("/api/replay/status");
}

export async function fetchReplayItems(): Promise<{ status: ReplayStatus; items: Candle[] }> {
  return getJson<{ status: ReplayStatus; items: Candle[] }>("/api/replay/candles");
}

export type ReplayAction = "configure" | "play" | "pause" | "reset" | "step" | "seek" | "speed" | "advance";

export async function postReplayControl(payload: {
  action: ReplayAction;
  value?: number;
  symbol?: string;
  timeframe?: string;
}): Promise<ReplayStatus> {
  const resp = await fetch("/api/replay/control", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const body = (await resp.json()) as { error?: string };
      if (body.error) detail = body.error;
    } catch {
      /* keep default */
    }
    throw new Error(detail);
  }
  const data = (await resp.json()) as { status: ReplayStatus };
  return data.status;
}
