/**
 * V1.3 Asset Intelligence + Event Intelligence API client.
 *
 * Talks to the same shared backend as MCP (AssetIntelligenceService via
 * REST /api/v13/*). All payloads are synthetic-data labelled; the client
 * returns null on failure so the UI shows honest empty states.
 */

export interface AssetSummary {
  asset_id: string;
  display_name: string;
  symbol: string;
  asset_type: string;
  exchange?: string;
  country?: string;
  currency?: string;
  data_origin: string;
  profile_exists: boolean;
  dataset_exists: boolean;
  cached?: boolean;
  stale?: boolean;
  dataset_hash?: string;
  candle_count?: number;
  profile_version?: number;
  analysis_version?: string;
  profile_status?: string;
  last_analysis_at?: string;
  available_timeframes?: string[];
}

export interface DirectionProbabilities {
  upward: number;
  downward: number;
  sideways: number;
}

export interface EventForecast {
  horizon: string;
  horizon_bars: number;
  direction_probabilities: DirectionProbabilities | null;
  expected_change_percent: number | null;
  change_range_percent: { lower: number | null; upper: number | null } | null;
  outcome_threshold_percent: number | null;
  uncertainty: string;
  bucket?: string | null;
  based_on_resolved_samples?: number | null;
  direction_hint?: string | null;
}

export interface EvidenceItem {
  metric: string;
  value: number | string;
  threshold: number | string;
  description: string;
}

export interface EventRecord {
  event_id: string;
  asset_id: string;
  event_type: string;
  created_at: number;
  forecast: EventForecast;
  evidence: EvidenceItem[];
  invalidation_conditions: { type: string; description: string; threshold_percent?: number }[];
  model_version: string | null;
  dataset_hash: string | null;
  data_origin: string;
  status: string;
  resolution: {
    resolved_at: number | null;
    actual_return_percent: number | null;
    actual_outcome: string | null;
    forecast_correct: boolean | null;
  };
}

export interface ReliabilityBin {
  confidence_bin: string;
  count: number;
  mean_confidence: number;
  accuracy: number;
}

export interface EventEvaluationSlice {
  resolved_events: number;
  scored_events: number;
  insufficient_evidence_events: number;
  accuracy: number | null;
  brier_score: number | null;
  climatology_brier_score: number | null;
  calibration_error: number | null;
  reliability_bins: ReliabilityBin[];
}

export interface EventEvaluation {
  asset_id: string | null;
  overall: EventEvaluationSlice;
  per_horizon: Record<string, EventEvaluationSlice>;
  active_events: number;
  notice?: string;
}

async function fetchJson<T>(path: string): Promise<T | null> {
  try {
    const res = await fetch(path, { cache: "no-cache" });
    if (!res.ok) return null;
    const data = (await res.json()) as T & { error?: string };
    if (data && typeof data === "object" && "error" in data && data.error) return null;
    return data;
  } catch {
    return null;
  }
}

export const fetchAssets = () => fetchJson<{ assets: AssetSummary[] }>("/api/v13/assets");
export const fetchAssetProfile = (id: string) =>
  fetchJson<{ profile: Record<string, unknown>; cached: boolean }>(`/api/v13/assets/${id}`);
export const fetchAssetStatistics = (id: string) =>
  fetchJson<{ timeframes: Record<string, Record<string, unknown>> }>(`/api/v13/assets/${id}/statistics`);
export const fetchAssetPatterns = (id: string) =>
  fetchJson<{ patterns: Record<string, unknown>[] }>(`/api/v13/assets/${id}/patterns`);
export const fetchAssetResearch = (id: string) =>
  fetchJson<{ experiments: Record<string, unknown>[] }>(`/api/v13/assets/${id}/research`);
export const fetchAssetLimitations = (id: string) =>
  fetchJson<{ limitations: { category: string; severity: string; description: string }[] }>(
    `/api/v13/assets/${id}/limitations`,
  );
export const fetchAssetDataset = (id: string) =>
  fetchJson<{ manifest: Record<string, unknown>; validation: Record<string, unknown> }>(
    `/api/v13/assets/${id}/dataset`,
  );
export const fetchActiveEvents = (assetId?: string) =>
  fetchJson<{ events: EventRecord[] }>(
    `/api/v13/events?status=monitoring${assetId ? `&asset_id=${assetId}` : ""}&limit=60`,
  );
export const fetchForecastHistory = (assetId?: string, limit = 40) =>
  fetchJson<{ events: EventRecord[] }>(
    `/api/v13/events/history?status=resolved${assetId ? `&asset_id=${assetId}` : ""}&limit=${limit}`,
  );
export const fetchEventEvaluation = (assetId?: string) =>
  fetchJson<EventEvaluation>(`/api/v13/evaluation${assetId ? `?asset_id=${assetId}` : ""}`);

export function fmtTs(ts: number | null | undefined): string {
  if (!ts) return "—";
  return new Date(ts * 1000).toISOString().replace("T", " ").slice(0, 19) + " UTC";
}
