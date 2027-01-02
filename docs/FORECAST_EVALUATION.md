# Forecast Evaluation Methodology & Reference Results (V1.3)

## What is scored

Every immutable event forecast (probability-bearing, resolved) is scored
against its realised outcome under the threshold stored **at forecast time**
(`τ = 0.5·σ_h(t)`, σ from trailing returns only):

- **Accuracy** — argmax probability class equals realised outcome class.
- **Brier score** (multiclass) — mean squared error of the probability
  vector vs the one-hot outcome. Lower is better.
- **Climatology Brier** — the same score for constant base-rate frequencies
  of the scored set. Brier worse than climatology ⇒ the issued probabilities
  added no value over constant frequencies.
- **Calibration error (ECE)** — count-weighted mean |bin accuracy − bin mean
  confidence| over 0.1-wide confidence bins; full reliability table reported.
- **Insufficient-evidence forecasts** are counted, excluded from scoring,
  and never counted as correct.

Per-horizon slices (1h/4h/24h/1w) are reported alongside the overall numbers.
All scoring runs on synthetic data: it measures how the empirical bucket
engine behaves **on this generator**, nothing more.

## Reference event backtest (252 sessions × 78 bars per asset)

Sequential detector run over each full dataset (step 6 bars, per-type
cooldown 96 bars), forecasts resolved by the tracker at their horizons:

| Asset | Events created | Scored | Accuracy | Brier | Climatology Brier | Calib. error |
|---|---|---|---|---|---|---|
| SYNTH_NVDA | 2,876 | 2,364 | 0.5017 | 0.6287 | 0.6555 | 0.0423 |
| SYNTH_AMD | 2,752 | 2,237 | 0.4309 | 0.6618 | 0.6618 | 0.0441 |
| SYNTH_AAPL | 2,704 | 2,224 | 0.4465 | 0.6588 | 0.6626 | 0.0415 |
| SYNTH_MSFT | 2,508 | 2,054 | 0.4761 | 0.6366 | 0.6623 | 0.0217 |
| SYNTH_SENSEX | 2,492 | 1,983 | 0.4987 | 0.6350 | 0.6648 | 0.0323 |

Honest reading:

- Directional accuracy 0.43–0.50 is at or below the ~0.5 level of a
  three-class argmax on this noisy generator — **no directional skill is
  claimed**.
- Brier scores are slightly below climatology on four assets and equal on
  AMD: the empirical bucket frequencies are barely better than (or equal to)
  constant base rates. Probabilities should be read as weakly informative
  at best.
- Calibration errors of 0.02–0.04 mean measured accuracy tracks stated
  confidence within a few percentage points on synthetic data — but these
  probabilities come from the same generator the backtest runs on, so this
  does **not** transfer to any real market.
- The V1.2 Transformer comparison stands separately: under walk-forward
  evaluation it did not beat persistence/linear baselines
  (docs/INTELLIGENCE.md). V1.3 does not retrain it per asset and makes no
  per-asset Transformer claim.

## How to reproduce / re-evaluate

```bash
python3 scripts/generate_v13_data.py --skip-generate --skip-profiles   # rerun backtests only
```

Or via MCP/REST: `get_event_evaluation` / `GET /api/v13/evaluation`
(optionally per asset/horizon). Evaluation summaries are persisted in
`evaluation_summaries` and recomputed by `evaluate_and_store`.

## Leakage protocol (applies to all of the above)

Forecasts use only bars ≤ t; bucket probabilities count only windows
resolved by t (j + h ≤ t); normalisation-free design (trailing statistics
only); pattern discovery is chronological 70/30 with causal conditions;
profile statistics are descriptive (never fed back into forecasts); stored
forecasts are immutable. Each rule has a dedicated test
(`tests/v13/test_events.py`, `tests/v13/test_asset_mcp_rest.py`).
