# Correlation Engine (V1.4 §5)

## Alignment rules — missing data is absent, never zero

- For each asset, a log-return exists at timestamp *t* **only** when candles
  exist at both *t* and the exact preceding grid step (*t − Δ*, where Δ is the
  timeframe step). A gap therefore produces **no return at the bar after the
  gap** — gaps are reported, never bridged with a fabricated return.
- The common aligned series uses the inner join of timestamps present for
  **all** assets.
- Pairwise queries use pairwise-complete timestamps (both assets have a strict
  return), and every result reports the paired `count`.
- Alignment diagnostics (per-asset dropped timestamps, aligned count) are
  returned with the data, not discarded.

## Estimators

- **Pearson** correlation over paired log-returns.
- **Spearman** rank correlation with average (tie-correct) ranks — monotone
  relationships without normality assumptions.
- **Rolling windows** of 20/50/100/200 bars (step 6 for sampled rolling
  series), each window evaluated on its own paired count.
- **Average pairwise correlation** for market-wide summaries (rolling 100,
  step 6).
- **Stability**: correlation computed on chronological halves and compared
  (EXPX_001).

## Insufficient-data states

A value is returned as `null` with `status="insufficient_data"` and a reason
when:

- fewer than `MIN_PAIRS = 3` paired observations exist, or
- either series has zero variance over the paired window (undefined
  correlation — e.g. a constant price series).

The matrix endpoint returns per-cell `statuses` alongside values and counts,
so `n/a` cells are explainable rather than hidden. The dashboard heatmap
renders `n/a` cells explicitly.

## Measured results on the stored universe (5m)

- Aligned observations: 19,404; pairwise NVDA×AMD Pearson ≈ **0.0036**
  (n=19,404) — effectively uncorrelated, consistent with the generator's
  independent per-asset processes. V1.4 measures this rather than inventing
  coupling.
- Rolling correlation (window 50, step 6): 3,226 windows, 0 insufficient.
- Half-sample stability (EXPX_001): mean max |Δρ| across pairs = **0.0238**
  — near-zero correlations are stable near zero.

## Reproducibility

Cache keys include dataset universe hash + timeframe + method/window +
algorithm version (`1.4.0`). Identical inputs reproduce identical matrices;
the correlation cache is stored in SQLite (`cross_cache`).

## Edge cases covered by tests (`tests/v14/test_correlation_engine.py`)

Hand-checked Pearson/Spearman values (including ties), constant series,
single-asset and two-asset universes, short series, gap → absent return
(never zero-filled), inner-join diagnostics, matrix symmetry, diagonal = 1,
rolling no-lookahead (window ending at *t* uses only data ≤ *t*).
