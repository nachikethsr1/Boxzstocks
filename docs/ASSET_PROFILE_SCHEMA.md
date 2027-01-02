# Asset Intelligence Profile Schema (V1.3)

Location: `asset_intelligence/profiles/<ASSET_ID>/`. All five assets share the
same universal schema; contents are calculated independently per asset.
Unknown values are `null` until calculated — never placeholder numbers.

## profile.json

```json
{
  "schema_version": "1.0",
  "profile_id": "SYNTH_NVDA",
  "identity": {
    "display_name": "NVIDIA — Synthetic Demo",
    "symbol": "NVDA",
    "asset_type": "equity",
    "exchange": "NASDAQ",
    "country": "United States",
    "currency": "USD"
  },
  "provenance": {
    "data_origin": "synthetic",
    "data_quality": "simulated",
    "dataset_id": "SYNTH_NVDA",
    "dataset_hash": "<sha256 of dataset>",
    "generated_at": "<ISO-8601>",
    "generator_version": "1.3"
  },
  "profile_metadata": {
    "profile_version": 1,
    "analysis_version": "1.3",
    "created_at": "<ISO-8601>",
    "updated_at": "<ISO-8601>",
    "status": "complete | pending_analysis"
  },
  "historical_range": {
    "start": 1704117600,
    "end": 1734456600,
    "candle_count": 19656,
    "available_timeframes": ["15m", "1d", "1h", "1w", "5m"]
  },
  "knowledge_summary": {
    "historical_characteristics": ["5m log-return std 0.00588 across 19656 bars (synthetic).", …],
    "observed_behaviours": ["Positive-return bars: 49.7% (synthetic generator).", …],
    "detected_regimes": ["HIGH_VOLATILITY", "LOW_VOLATILITY", "MEAN_REVERTING", "TRENDING_DOWN", "TRENDING_UP"],
    "research_findings": ["momentum_continuation: status=research_candidate, holdout mean forward return 0.00902 over 473 occurrences.", …]
  },
  "notice": "All statistics … SYNTHETIC educational data …"
}
```

Cache rule: the profile is reused only while `provenance.dataset_hash` equals
the current manifest hash **and** `profile_metadata.analysis_version` equals
the running analyzer version. Otherwise it is rebuilt, `profile_version`
increments, and the previous `profile.json` is archived to
`versions/v{N}.json`.

## statistics.json

`{asset_id, statistics_version: 1, timeframes: {5m, 15m, 1h, 1d, 1w}, calculation_metadata}`.
Each timeframe block is actually computed from that timeframe's candles:

- `sample_count`, `mean_return`, `median_return`, `return_std` (log returns)
- `average_volume`, `median_volume`, `volume_std`, `volume_cv`
- `average_candle_range`, `average_range_pct`
- `max_drawdown`, `current_drawdown` (close path)
- `return_skewness`, `return_kurtosis_excess`
- `rolling_volatility_mean/max/latest` (20-bar causal rolling std)
- `trend_statistics` (fraction positive, longest up/down runs, 20-bar return stats)
- `momentum_statistics` (mean return, 1-lag autocorrelation)
- `return_distribution` (p01…p99, min, max)
- `regime_distribution` (5m only; documented synthetic heuristic labels)
- `start_ts`, `end_ts`, `first_close`, `last_close`, `total_log_return`

1d = complete session-day aggregation (78 bars), 1w = 5 session-days grouped;
both are statistics-only derivations (the canonical store ladder builds
5m→15m→1h and would drop incomplete UTC days — by design, no fabrication).

Worked example (SYNTH_NVDA 5m, reference run): bars 19,656; return std
0.005881; max drawdown −94.2% on the synthetic path; skewness −0.153;
excess kurtosis 6.365; regime fractions MEAN_REVERTING 30.8%,
HIGH_VOLATILITY 29.5%, TRENDING_UP 16.5%, TRENDING_DOWN 14.6%,
LOW_VOLATILITY 8.6%.

## patterns.json

`{asset_id, patterns: [...], notice}`. Each pattern:

```json
{
  "pattern_id": "PATTERN_005",
  "name": "momentum_continuation",
  "category": "momentum",
  "description": "Strong trailing 12-bar advance above the 50-bar average; test whether gains continued.",
  "conditions": {"trailing_12bar_return_gt": "2 * trailing_sigma_12", "above_sma50": true, "forward_horizon_bars": 12},
  "observations": {"sample_count": 19656, "discovery_occurrences": 0, "holdout_occurrences": 473, "occurrences": 473},
  "evaluation": {
    "protocol": "chronological 70% discovery / 30% untouched holdout; conditions causal (bars <= t only)",
    "out_of_sample_tested": true,
    "holdout_forward_return_mean": 0.00902,
    "holdout_hit_rate_positive": 0.0,
    "unconditional_holdout_baseline": {"mean_forward_return": 0.0, "sample_count": 0},
    "limitations": ["…"]
  },
  "status": "research_candidate | insufficient_evidence"
}
```

Rules: conditions are causal; discovery uses the first 70% chronologically,
evaluation the untouched last 30%. `research_candidate` means “enough holdout
occurrences to study” (≥30) — it does **not** mean the pattern works; the
holdout forward-return numbers and any baseline shortfall are recorded in
`evaluation.limitations`. Negative findings are kept.

## research.json

`{asset_id, experiments: [...], notice}`. Each experiment records:
experiment id, strategy/hypothesis name, dataset hash, feature configuration,
training/validation/test periods (timestamp ranges + bar counts), baseline
comparison basis, observation count, results (per-horizon MAE + directional
accuracy + mean MAE), uncertainty note, limitations, timestamp, status.
Reference set per asset: persistence baseline, moving-average drift baseline,
momentum-following rule (all scored on an identical 60/20/20 chronological
split), plus `EXP_004` referencing the V1.2 Transformer result (clearly marked
`reference_only` — not retrained per asset).

## limitations.json

`{asset_id, limitations: [{category, severity, description}], insufficient_evidence, notice}`.
Always includes the synthetic-data limitation; also missing-session gaps,
pattern reliability, model weaknesses (Transformer did not beat baselines in
V1.2), unsupported horizons, and insufficient-sample findings when present.
A profile explicitly reports insufficient evidence instead of filler.

## SQLite index (same canonical DB)

Tables `asset_catalog`, `dataset_manifests`, `profile_versions`,
`analysis_runs`, `pattern_index`, `research_experiments_index` mirror the JSON
metadata for querying/audit; JSON files remain the portable profile store.
Event tables (`event_forecasts`, `event_resolutions`,
`evaluation_summaries`) live in the same database — see EVENT_INTELLIGENCE.md.
