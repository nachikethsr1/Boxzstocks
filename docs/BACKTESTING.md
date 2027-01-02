# Backtesting Engine (V1.5 §9)

`research_engine/backtest.py` — chronological simulation over stored bars
with explicit, configurable execution assumptions. **Simulated execution is
not market execution.**

## Rules

1. Signals are computed from bars ≤ *t* (causal features/strategies).
2. A signal at bar *t* executes at the **open of bar *t + delay*** (default
   delay 1). Delay 0 is diagnostic-only and carries an explicit warning
   (same-bar open precedes the close that produced the signal).
3. Execution price = open adjusted by slippage + spread (buys pay up, sells
   receive less); commission in bps with optional per-trade minimum.
4. Long-only fractional-share accounting (documented simplification), sized
   on equity at the execution open, marked to close each bar.
5. A no-trade band (`rebalance_band_fraction`, default 0.1% of equity)
   suppresses micro-rebalances; smaller deltas are not traded.
6. Benchmarks (buy-and-hold, cash) run on the **identical bars with the
   identical cost model**. Buy-and-hold rebalances to its target within the
   band, so it shows small maintenance fills on volatile series — disclosed,
   not hidden.
7. Missing bars are absent rows: no trades execute at fabricated timestamps;
   gaps wider than one step produce a warning with the count.

## Configuration (stored with every result)

`initial_balance` (default $10,000 virtual), `commission_bps`, `slippage_bps`,
`spread_bps`, `min_commission`, `execution_delay_bars`, `max_exposure`,
`rebalance_band_fraction`. Invalid values raise `ValueError`.

## Reproducibility

Backtest IDs are deterministic: `BT_<sha256(strategy, symbol, timeframe,
dataset_hash, params, config)[:16]>`. Re-running an identical experiment
returns the existing record (`created=false`) — history is never silently
overwritten. Equity curves are stored downsampled to ≤1500 points with the
final point preserved; fills are stored in full (API returns the first 500).

## Bias controls & disclosed limitations

- **Look-ahead**: prevented by construction + delay; tested by
  execution-timestamp assertions and feature truncation-invariance tests.
- **Data snooping / overfitting**: parameters fixed before robustness runs;
  walk-forward folds never re-select parameters; full-period winners are
  not promoted (see STRATEGY_RESEARCH.md fold inconsistency).
- **Survivorship/selection**: the universe is five fixed synthetic assets —
  disclosed; no survivorship inference is possible or claimed.
- **Adjustment handling**: prices are used exactly as stored; corporate-action
  adjustment is whatever the source file/generator produced (synthetic: none).
- **Duplicate/alignment**: store PK + strict grid; quality engine flags issues.
