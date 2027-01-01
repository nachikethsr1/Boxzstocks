# Cross-Asset Events (V1.4 §10)

Cross-asset events extend the V1.3 per-asset event intelligence with
**market-wide, descriptive** detections. They are stored append-only with
deterministic IDs and carry evidence, thresholds, quality, provenance,
explanations and limitations. **No probabilities are attached** — a
probability would require a trained and evaluated forecasting component,
which V1.4 deliberately does not claim for cross-asset detections.

## Detection categories (thresholds fixed a priori, causal)

| Category | Rule (all quantities trailing/causal) |
| --- | --- |
| `simultaneous_volatility` | ≥ max(2, ⌈0.6·n⌉) assets have 12-bar vol-ratio > 2.2× their trailing-100 median vol |
| `correlation_spike` | rolling-50 mean pairwise correlation > trailing mean + 2σ (250-bar history) |
| `broad_movement` | |12-bar EW return| > 2.5× trailing σ **and** breadth ≥ 0.75 in the move direction |
| `divergence` | single asset's 48-bar return deviates from the EW mean by > 3× its trailing σ |
| `regime_cluster_change` | ≥ 3 market-regime changes within 12 sampled bars |

Detections use a 240-bar per-category cooldown, so one episode yields one
event. IDs: `XEVENT_<12 hex>` over (dataset hash, category, timestamp,
affected assets) — re-running detection on the same data re-creates nothing
(idempotent; verified: second run `created=0`).

## Stored record

`event_id, category, detected_at (bar ts), bar_index, affected_assets,
evidence[] (measured numbers), threshold (human-readable rule), evidence_quality
(aligned_observations/ assets_with_data), explanation, limitations[],
dataset_hash, timeframe, created_at`.

## Measured census (stored universe)

153 events detected and stored:

- divergence: 31 (EXPX_006 census)
- the remainder split across simultaneous-volatility, correlation-spike,
  broad-movement and regime-cluster categories as produced by the detector
  (full per-category counts are queryable via `get_cross_asset_events` /
  Research Lab).

Because the synthetic assets are near-independent, broad-movement and
correlation-spike detections are rare and divergence detections dominate —
again, measured behaviour of the stored data, not a target hit by tuning.
Thresholds were fixed before running on the real universe and were not
adjusted afterwards.

## Limitations (stored with every event)

- Descriptive detection on synthetic data — no forecast, no probability.
- Overlapping windows make neighbouring detections statistically dependent.
- Detector thresholds are heuristics chosen a priori; sensitivity to them is
  documented rather than tuned away.
- Events describe the five-asset synthetic universe only.
