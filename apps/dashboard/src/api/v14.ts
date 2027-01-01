/**
 * V1.4 Cross-Asset Intelligence API client.
 *
 * Talks to /api/v14/* (shared CrossAssetService backend with MCP).
 * Every payload is synthetic-labelled; fetchers return null on failure
 * so pages render honest loading/empty/error states.
 */

export interface CorrelationMatrixResponse {
  assets: string[];
  method: string;
  matrix: (number | null)[][];
  counts: number[][];
  statuses: string[][];
  observations: number;
  dataset_hash?: string;
  data_origin?: string;
  cached?: boolean;
}

export interface PairCorrelation {
  asset_a: string;
  asset_b: string;
  value: number | null;
  count: number;
  status: string;
  reason?: string | null;
}

export interface RollingPoint {
  ts: number;
  value: number | null;
  count: number;
  status: string;
}

export interface RollingResponse {
  asset_a: string;
  asset_b: string;
  window: number;
  method: string;
  points: RollingPoint[];
  insufficient_windows: number;
}

export interface Neighbour {
  asset_id: string;
  similarity: number;
  distance: number;
  feature_contributions: Record<string, number>;
  largest_contributors: { feature: string; share: number }[];
}

export interface SimilarityResponse {
  status: string;
  assets?: string[];
  reason?: string;
  pairs?: {
    pair: [string, string];
    similarity: number;
    distance: number;
    largest_contributors: [string, number][];
  }[];
  selected_asset?: { asset_id: string; neighbours: Neighbour[] };
  features_used?: string[];
  features_raw?: Record<string, Record<string, number>>;
}

export interface ClusterInfo {
  cluster_id: string;
  members: string[];
  size: number;
  characteristics: Record<string, { cluster_mean_raw: number; centroid_z: number }>;
}

export interface ClusterResponse {
  status: string;
  clusters: ClusterInfo[];
  quality: { mean_silhouette: number | null; per_asset: Record<string, number | null> };
  dendrogram_merges: { step: number; new_cluster_id: number; merged: [number, number]; members: string[]; height: number }[];
  assets: string[];
  features_used?: string[];
}

export interface MarketOverview {
  summary: Record<string, unknown> & {
    assets: string[];
    latest_percent_positive?: number | null;
    average_correlation_latest?: number | null;
    median_volatility_trailing_percentile?: number | null;
  };
  series: {
    equal_weighted_cumulative_percent: { ts: number; value: number }[];
    percent_positive: { ts: number; value: number }[];
    median_volatility: { ts: number; value: number }[];
    cross_sectional_dispersion: { ts: number; value: number }[];
    average_pairwise_correlation: { ts: number; average_correlation: number | null }[];
    regime_distribution?: Record<string, { count: number; fraction: number | null }>;
  };
  dataset_hash?: string;
}

export interface MarketRegime {
  current_regime: string | null;
  current_context?: Record<string, unknown>;
  timeline: { ts: number; regime: string; breadth48?: number; vol_percentile?: number }[];
  distribution_full_history?: Record<string, number>;
  evaluation_second_half?: {
    macro_f1?: number | null;
    accuracy_vs_reference?: number | null;
    persistence_baseline_accuracy?: number | null;
    per_class?: Record<string, { precision: number; recall: number; f1: number; support: number }>;
    limitations?: string[];
  };
  definitions?: Record<string, string>;
}

export interface CrossAssetEvent {
  event_id: string;
  category: string;
  detected_at: number;
  affected_assets: string[];
  evidence: Record<string, unknown>[];
  threshold: string | null;
  evidence_quality: string | null;
  explanation: string | null;
  limitations: string[];
  dataset_hash: string | null;
}

export interface CrossExperiment {
  experiment_id: string;
  kind: string;
  dataset_hash: string;
  asset_universe?: string[];
  timeframe?: string;
  feature_configuration?: string;
  periods?: Record<string, unknown>;
  metrics?: Record<string, unknown>;
  limitations?: string[];
  _duration_s?: number;
  _recorded_at?: string;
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

export const fetchCorrelationMatrix = (method = "pearson", timeframe = "5m") =>
  fetchJson<CorrelationMatrixResponse>(`/api/v14/correlation/matrix?method=${method}&timeframe=${timeframe}`);
export const fetchPairCorrelation = (a: string, b: string, method = "pearson", timeframe = "5m") =>
  fetchJson<PairCorrelation>(`/api/v14/correlation/pair?asset_a=${a}&asset_b=${b}&method=${method}&timeframe=${timeframe}`);
export const fetchRollingCorrelation = (a: string, b: string, window = 50, method = "pearson", timeframe = "5m") =>
  fetchJson<RollingResponse>(`/api/v14/correlation/rolling?asset_a=${a}&asset_b=${b}&window=${window}&method=${method}&timeframe=${timeframe}`);
export const fetchSimilarity = (assetId?: string, timeframe = "5m") =>
  fetchJson<SimilarityResponse>(`/api/v14/similarity?timeframe=${timeframe}${assetId ? `&asset_id=${assetId}` : ""}`);
export const fetchClusters = (k = 2, timeframe = "5m") =>
  fetchJson<ClusterResponse>(`/api/v14/clusters?k=${k}&timeframe=${timeframe}`);
export const fetchMarketOverview = (timeframe = "5m") =>
  fetchJson<MarketOverview>(`/api/v14/market/overview?timeframe=${timeframe}`);
export const fetchMarketRegime = (timeframe = "5m") =>
  fetchJson<MarketRegime>(`/api/v14/market/regime?timeframe=${timeframe}`);
export const fetchCrossEvents = (category?: string, limit = 60) =>
  fetchJson<{ events: CrossAssetEvent[]; total: number }>(
    `/api/v14/events?limit=${limit}${category ? `&category=${category}` : ""}`,
  );
export const fetchExperiments = (limit = 30) =>
  fetchJson<{ experiments: CrossExperiment[] }>(`/api/v14/experiments?limit=${limit}`);

export function fmtDate(ts: number): string {
  return new Date(ts * 1000).toISOString().slice(0, 10);
}
