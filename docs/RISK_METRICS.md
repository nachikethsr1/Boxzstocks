# Risk & Performance Analytics (V1.5 §11)

`research_engine/risk.py` computes the metric suite for a backtest result.
**Every metric documents its assumptions; insufficient samples return `None`
plus a reason in `insufficient` — never a fabricated number.**

## Assumptions (stored with each report)

- Risk-free rate: 0% annual by default (configurable).
- Annualisation: 252 trading days; bars/year = {1m: 98280, 5m: 19656,
  15m: 6552, 30m: 3276, 1h: 1764, 1d: 252} (`features.BARS_PER_YEAR`).
- VaR/CVaR: historical empirical quantiles of bar returns; require ≥100
  returns, else reported insufficient.
- Round trips: sequential long-only buy→sell pairs from simulated fills;
  win rate / avg gain / avg loss / profit factor derive from these.

## Metrics

Performance: total return, annualised return, benchmark total return &
excess, trade count, round trips, win rate, average gain/loss, profit
factor. Risk: max drawdown (+ peak/trough indices + duration in bars),
per-bar & annualised volatility, downside deviation, Sharpe, Sortino,
Calmar, VaR 95/99 & CVaR 95 (per bar), exposure (fraction of bars invested),
strategy↔benchmark bar-return correlation.

## Robustness (§12)

`research_engine/robustness.py`:

- **Parameter sensitivity** — one-at-a-time variants; reports n, positive
  fraction, min/median/max total return, and a *fragile* flag under a
  documented descriptive rule (<50% positive). No arbitrary robustness
  score is manufactured.
- **Cost stress** — 0×/1×/2×/4× cost multipliers and execution delays 1/2/4.
- **Walk-forward folds** — chronological contiguous folds, fixed parameters
  (no per-fold re-selection, no shuffling); fold returns + dispersion.
- **Block bootstrap** — CI for mean bar return (seeded); dependence beyond
  block length is a stated limitation.

## Measured example (stored)

ma_crossover on SYNTH_NVDA (1h): sensitivity 7/7 variants positive
(fragile=false) yet walk-forward folds are inconsistent (positive fraction
0.5, stdev 1.21) and cost_x4 cuts the simulated return from +94.6% to
+58.2%. The honest summary: a full-period winner that does not survive
partitioning — exactly what robustness testing exists to reveal. All of
this is on synthetic data with generator excursions (see V1.4 §20).
