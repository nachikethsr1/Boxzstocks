# Predictive Event Intelligence (V1.3)

A separate causal system (`event_intelligence/`) that monitors observations,
detects evidence patterns, and issues timestamped multi-horizon forecasts
whose outcomes are resolved later and evaluated honestly. It does not replace
or depend on the Transformer; the Transformer remains evaluated under the
V1.2 walk-forward protocol (where it did not beat baselines).

## Live observation interface

`observation.py` defines `Observation` (asset_id, ts, timeframe, OHLCV,
source, quality, bar_index, data_availability) and providers:
`ListObservationProvider` (in-memory replay — synthetic datasets / CSV
ingestion) and `CandleStoreObservationProvider` (canonical SQLite replay).
Replayed observations are never labelled live; freshness is simply the
latest observation timestamp in the stream.

## Event detector (`event_detector/detector.py`)

At bar t only bars ≤ t are used (prefix-relative slicing enforced by the
no-lookahead tests — an early absolute-indexing bug was caught this way).
Detections carry `evidence[]` = {metric, value, threshold, description}:

| Event type | Causal trigger (examples) |
|---|---|
| `unusual_volatility` | 20-bar vol > 2.2× trailing median, or candle range > 2.5× median |
| `unusual_volume` | volume > 3× trailing 100-bar median |
| `possible_upward_movement` | 12-bar return > 1.8σ₁₂ and close > SMA50 |
| `possible_downward_movement` | 12-bar return < −1.8σ₁₂ and close < SMA50 |
| `possible_continuation_decline` | the above downward + 48-bar return < −2σ₄₈ |
| `possible_recovery` | prior 48-bar decline < −1.5σ₄₈ **and** 12-bar rebound > 0.8σ₁₂ with rising closes (stabilisation required — declines alone never imply recovery) |
| `possible_sideways_movement` | \|48-bar return\| < 0.35σ₄₈ with contracting volatility |
| `regime_change` | documented heuristic regime differs from 48 bars ago into a trending/high-vol state |
| `insufficient_evidence` | <120 bars, or no rule fired |

## Multi-horizon forecasting

Horizons in **trading bars** (5m): `1h`=12, `4h`=48, `24h`=234 (3 sessions),
`1w`=390 (5 sessions). Each horizon is forecast and evaluated separately.
No exact event times are ever output.

Outcome definitions are fixed **at forecast time** and stored with the
forecast: threshold `τ = 0.5 · σ_h(t)` where σ_h is trailing 1-bar return
std × √h (information ≤ t only). Realised h-bar return R: upward if R > τ,
downward if R < −τ, else sideways. Definitions never change afterwards.

## Probability engine (`probability_engine/engine.py`)

Probabilities are empirical frequencies of past windows in the same causal
momentum bucket (`strong_up/up/flat/down/strong_down` from trailing 48-bar
z-score) **whose outcomes were already resolved by forecast time**
(j + h ≤ t), Laplace-smoothed. Expected change = historical mean forward
return of the bucket; range = empirical 10–90% quantiles. Fewer than 40
resolved samples ⇒ `uncertainty="insufficient_evidence"` and
**null probabilities** — nothing is invented.

## Event memory & lifecycle

SQLite tables in the canonical DB (`event_forecasts`, `event_resolutions`,
`evaluation_summaries`):

- `create_event` writes the forecast JSON + evidence + invalidation
  conditions **immutably**; a sequential `EVENT_NNNNNN` id is assigned.
- Tracker (`event_tracker`) only updates `status` and inserts resolution
  rows: `monitoring → developing` (half the horizon elapsed) →
  `resolved` at horizon end (actual return/outcome/correctness recorded) |
  `invalidated` (adverse move beyond −1.5τ for upward hints, mirrored for
  downward; |move| > 1.5τ breaks sideways) | `expired` (data ended first).
- A new forecast always gets a new id/timestamp; originals are never edited.

Example resolved record (NVDA, reference run):

```json
{
  "event_id": "EVENT_002665",
  "asset_id": "SYNTH_NVDA",
  "event_type": "regime_change",
  "created_at": 1734456600,
  "forecast": {
    "horizon": "1h", "horizon_bars": 12,
    "direction_probabilities": {"upward": 0.142, "downward": 0.641, "sideways": 0.218},
    "expected_change_percent": -0.92,
    "change_range_percent": {"lower": -1.93, "upper": 0.33},
    "outcome_threshold_percent": 0.276,
    "uncertainty": "ok", "bucket": "strong_down",
    "based_on_resolved_samples": 6843
  },
  "status": "resolved",
  "resolution": {"actual_return_percent": …, "actual_outcome": "downward", "forecast_correct": true}
}
```

## Evaluation (`evaluation/evaluate.py`, FORECAST_EVALUATION.md)

Resolved, probability-bearing forecasts are scored with accuracy (argmax),
multiclass Brier score vs a climatology baseline (constant outcome
frequencies), and calibration error over confidence bins with a reliability
table. Insufficient-evidence forecasts are counted separately and never
scored as correct. Results are surfaced via MCP `get_event_evaluation` and
the dashboard Forecast History.

## No-lookahead safeguards (tested)

- Detector output at t identical on full vs truncated-to-t arrays.
- Probability queries at t identical when the engine is built only from
  bars ≤ t (bucket outcomes require resolution index ≤ t).
- Forecast JSON/evidence byte-identical before and after resolution.
- Volatile slicing is prefix-relative everywhere (regression-tested).
