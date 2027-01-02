# Strategy Research (V1.5 §8)

`research_engine/strategies.py` — nine causal, reproducible, independently
testable research rules. Each returns per-bar target weights in [0, 1]
(long-only research convention); the backtest engine executes at the next
bar's open (or later, per delay config), so a signal at bar *t* can never
trade on bar *t*.

| Strategy | Logic (entry → exit) | Parameters |
| --- | --- | --- |
| `buy_and_hold` | benchmark: weight 1 from bar 0 | — |
| `cash` | baseline: weight 0 always | — |
| `ma_crossover` | SMA(fast) > SMA(slow) → long | fast, slow |
| `momentum` | trailing N-bar return > 0 → long | lookback |
| `mean_reversion` | RSI < entry → long; RSI > exit → flat (stateful) | period, entry, exit |
| `breakout` | close > prior N-bar high → long; close < prior M-bar low → flat | entry_n, exit_n |
| `volatility_filtered_trend` | MA trend AND trailing-vol percentile ≤ limit | fast, slow, vol_window, pct_limit, pct_window |
| `trend_following` | close > EMA(slow) and EMA(fast) > EMA(slow) | fast_span, slow_span |
| `multi_indicator` | ≥ min_votes of {MA trend, MACD>signal, RSI 50–70, momentum>0} | min_votes |

Every strategy carries metadata (id, name, version, description, required
data, feature dependencies, entry/exit logic, sizing, supported timeframes)
and validated parameter bounds (`fast < slow` etc. raise `ValueError`).

## Measured behaviour on the synthetic universe (stored, 5m)

- Trend-family rules (ma_crossover, momentum, breakout, trend_following)
  show very large simulated returns on SYNTH_NVDA (+1,384% … +9,922%) —
  **driven by the generator's extreme intra-path excursion** (137 → 1580 →
  collapse; see V1.4_EVALUATION §20). These numbers describe the synthetic
  path, are not evidence of edge, and must not be quoted as profitability.
- `mean_reversion` loses −99.65% on SYNTH_NVDA (whipsawed by trends + costs)
  — recorded honestly.
- Walk-forward folds for ma_crossover (1h) are inconsistent (positive-fold
  fraction 0.5, fold-return stdev 1.21): the full-period result does not
  survive chronological partitioning. That is the robustness answer.
- Parameters are **never** selected on the final test period; sensitivity
  runs vary one parameter at a time and report the full distribution.

These are experimental algorithms for studying hypotheses, not investment
recommendations. Past simulated performance does not imply future results.
