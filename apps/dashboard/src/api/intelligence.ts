/**
 * Intelligence Center types + loader (V1.2).
 *
 * Mirrors the intelligence-report v1 JSON written by
 * `python3 -m intelligence.evaluation.run_experiment` to
 * apps/dashboard/public/intelligence.json (and the artifact copy in
 * intelligence/artifacts/). All numbers are measured on fictional
 * synthetic data; the loader returns null when no report exists yet so
 * the UI shows an honest empty state instead of placeholders.
 */

export interface MetricAgg {
  mean: number;
  std: number;
  folds: number[];
}

export interface ModelAggregate {
  overall: Record<string, MetricAgg>;
  per_horizon: Record<string, Record<string, MetricAgg>>;
}

export interface FoldModelMetrics {
  overall: Record<string, number>;
  per_horizon: Record<string, Record<string, number>>;
}

export interface WalkForwardFold {
  fold: number;
  train: [number, number];
  validation: [number, number];
  test: [number, number];
  purge_windows: number;
  n_train: number;
  n_val: number;
  n_test: number;
  models: Record<string, FoldModelMetrics>;
}

export interface CoverageRow {
  level: number;
  coverage: number;
  width: number;
}

export interface SigmaBin {
  sigma_min: number;
  sigma_max: number;
  count: number;
  rmse: number;
  mae: number;
}

export interface HorizonUncertainty {
  coverage: CoverageRow[];
  calibration_error: number;
  mean_sigma: number;
  error_vs_uncertainty: { bins: SigmaBin[]; spearman: number | null };
}

export interface RegimeClassMetrics {
  precision: number;
  recall: number;
  f1: number;
  support: number;
}

export interface IntelligenceReport {
  schema_version: number;
  generated_by: string;
  disclaimer: string;
  dataset: {
    dataset_id: string;
    dataset_hash: string;
    seed: number;
    n_bars_per_symbol: number;
    symbols: string[];
    source: string;
  };
  feature_schema_version: number;
  model: {
    family: string;
    parameters: number;
    config: Record<string, unknown>;
    registered_version?: string;
    model_id?: string;
  };
  walk_forward: {
    n_folds: number;
    purge_windows: number;
    folds: WalkForwardFold[];
    aggregate: Record<string, ModelAggregate>;
  };
  uncertainty: {
    per_horizon: Record<string, HorizonUncertainty>;
    calibration_error: number;
    mean_coverage_by_level: CoverageRow[];
  };
  regime: {
    labels: string[];
    confusion_matrix: number[][];
    per_class: Record<string, RegimeClassMetrics>;
    macro_precision: number;
    macro_recall: number;
    macro_f1: number;
    accuracy: number;
    note?: string;
  };
  seed: number;
}

export async function fetchIntelligenceReport(): Promise<IntelligenceReport | null> {
  try {
    const res = await fetch("/intelligence.json", { cache: "no-cache" });
    if (!res.ok) return null;
    const data = (await res.json()) as IntelligenceReport;
    if (data.schema_version !== 1 || !data.walk_forward?.aggregate) return null;
    return data;
  } catch {
    return null;
  }
}
