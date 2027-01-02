# V1.6 — Adaptive Decision Intelligence Engine

Status: **implemented, tested, simulation only.** The engine emits
BUY / SELL / HOLD / WAIT **research labels** over stored historical data.
A label is never an order, never a transaction, and never advice. There is
no broker, no live feed, and no real position anywhere in this system.

## Why this exists

V1.5 answered "which historical strategy would have done what, after
costs?" V1.6 answers a different question: *"at each moment, given only
what was observable then, what would a careful research process have
concluded — and how well did those conclusions hold up?"* Every decision
record stores what was observed, what changed, which evidence voted which
way, the scenario probabilities, the uncertainty, and the conditions that
would invalidate the conclusion. Outcomes are attached afterwards as
separate evaluation rows; decision rows are append-only and never edited.

## Architecture (`decision_engine/`)

| Component | Module | Role |
|---|---|---|
| ObservationProcessor | `observations.py` | Classifies each incoming observation relative to the previous one |
| FeatureSnapshotBuilder | `snapshots.py` | Causal per-bar feature snapshot (reuses V1.5 `compute_features`) |
| MarketConditionClassifier | `conditions.py` | Rule-based market-condition label from snapshot |
| DecisionScorer | `scoring.py` | 7 weighted evidence votes → score / confidence / uncertainty |
| DecisionPolicy | `scoring.py` (`decide`) | Explicit state machine + guards; versioned thresholds |
| ScenarioEvaluator | `scenarios.py` | Empirical conditioned scenario probabilities |
| DecisionExplanationBuilder | `explanation.py` | observed / changed / why / alternatives / invalidation |
| DecisionHistoryStore | `store.py` | Append-only SQLite (`decision_*` tables) |
| ReplayEngine + evaluation | `replay.py` | Chronological replay; decisions before outcomes |
| DecisionIntelligenceService | `service.py` | Shared backend for REST + MCP + dashboard |
| Decision analyst | `analyst.py` | Evidence-citing answers (§12 intents) |

Inspection findings that shaped the design are recorded in
`docs/V1.6_INSPECTION.md`.

## Observation model

Every observation (candle bar here; ticks/quotes later) is classified
before any decision is considered:

- `new` — new event time; the only kind that triggers evaluation by default
- `unchanged_price` — new bar, identical price (no repeated decision)
- `stale` — receive time lags event time beyond `stale_after_seconds`
  (default 2 × timeframe step; configurable)
- `missing_observation_gap` — event-time gap > 1 step within a UTC day
- `market_closed_period` — gap spanning UTC midnight (documented heuristic;
  no exchange calendar is configured)

No decision is ever generated merely because time passes. A robustness
variant with a 3-bar receive lag (threshold 2 bars) produced **zero**
decisions over 1,512 bars — the stale gate working as specified.

## Feature snapshots

`FeatureSnapshotBuilder` slices the V1.5 causal feature payload at bar *i*
(20 core features + trailing extras: 20/50-bar distance to recent
high/low, drawdown from 252-bar peak, range expansion, vol percentile,
distance to highs/lows) plus optional cross-asset trailing context from
V1.4. Snapshots carry deterministic `SNAP_` ids and warm-up flags; below
the warm-up the engine reports `INSUFFICIENT_DATA` instead of guessing.
Leakage is test-enforced: truncating the series after bar *i* must not
change the snapshot at *i* (prefix-invariance test).

## Market conditions

`insufficient_data`, `high_volatility_stress`, `low_volatility`,
`overextended_up/down`, `trending_up/down`, `ranging`, `mixed` — a fixed
priority order over snapshot quantities. Conditions gate entries (e.g. no
BUY while `overextended_up`) and are used for per-condition evaluation.

## Scorer and policy

Seven evidence sources vote in [−1, 1]; the score is their weighted mean:

| Source | Weight |
|---|---|
| Trend (momentum + SMA distance + ADX) | 0.25 |
| Momentum (12/20-bar returns) | 0.20 |
| MACD vs signal | 0.15 |
| Breakout (distance to 20-bar high/low) | 0.15 |
| Cross-asset trailing context | 0.10 |
| RSI (deliberately weak, contrarian tilt) | 0.10 |
| Volume confirmation | 0.05 |

Confidence = |score| reduced by the conflicting-vote share; uncertainty =
conflict share blended with missing-evidence share. RSI is capped at
weight 0.10 precisely so that "oversold" alone cannot trigger a BUY
(unit-tested).

State machine (`NO_POSITION`, `SIMULATED_POSITION_OPEN`,
`INSUFFICIENT_DATA`, `OBSERVATION_ONLY`):

```
NO_POSITION + BUY  → SIMULATED_POSITION_OPEN
SIMULATED_POSITION_OPEN + SELL → NO_POSITION
HOLD keeps state; WAIT never changes position state;
SELL from NO_POSITION and BUY while open are impossible by construction.
```

Guards: warm-up incomplete → WAIT/`INSUFFICIENT_DATA`; score beyond the
overextension band → WAIT; vol percentile above `max_vol_percentile_for_entry`
(0.95) → WAIT; stale/missing/closed observation → no decision at all.
Thresholds live in a validated, versioned policy dict (horizon included);
invalid policies are rejected, never silently clamped.

## Scenarios

Four mutually exclusive buckets over horizon *H* by σ_H = trailing_vol_50 × √H:
`further_decline` (< −0.5σ_H), `sideways` (±0.5σ_H), `recovery`
(+0.5…+1.5σ_H), `strong_upward` (> +1.5σ_H). Probabilities are empirical
frequencies over historical windows in the same trailing-volatility
tercile whose outcomes were fully realized by decision time (prefix
counts ⇒ strictly causal, O(1) per bar). Below 200 conditioned windows
the evaluator reports `insufficient_data` — it never fabricates a
distribution.

## Replay and evaluation

Bars are processed chronologically: observe → classify → snapshot →
score → decide → persist. The H-bar outcome is attached afterwards.
Simulated-position accounting reuses the V1.5 backtest core (`_run`) with
decision-derived weights, so costs (fees/slippage/delay/band) match V1.5
exactly. Replay IDs and decision IDs are deterministic; re-running
identical inputs creates zero new rows (asserted in tests).

Evaluation reports decision mix, directional accuracy and BUY
precision/recall, confidence-calibration deciles, scenario Brier score
and predicted-vs-realized scenario frequencies, subsequent returns by
decision, per-condition accuracy, and accounting vs the buy-and-hold
benchmark. **Directional accuracy is not profitability** — the report
says so explicitly and keeps the two separate.

## Results on the stored synthetic universe (honest)

1h replays, H=12, default policy:

| Asset | Dir. accuracy (n) | Scenario Brier | Sim. return | Benchmark | Max DD |
|---|---|---|---|---|---|
| SYNTH_NVDA | 0.6364 (22) | 0.7372 | −13.61% | −21.29% | −59.33% |
| SYNTH_AMD | 0.7000 (20) | 0.7357 | +232.97% | +462.80% | −52.23% |
| SYNTH_AAPL | 0.6000 (20) | 0.7254 | −6.39% | −32.10% | −50.31% |
| SYNTH_MSFT | 0.7895 (19) | 0.7595 | +248.28% | +181.60% | −18.81% |
| SYNTH_SENSEX | 0.6154 (26) | 0.7417 | +46.31% | +13.87% | −19.18% |

5m SYNTH_NVDA (19,656 bars): dir-acc 0.6529 (n=170), Brier 0.7181,
simulated +23,136.16% vs benchmark −21.78% — the same generator-excursion
artifact documented in V1.5, **not** an edge.

Interpretation, plainly:

- 1h directional samples are tiny (n≈20); 0.60–0.79 is well inside noise.
  No skill claim is made.
- Scenario Brier ≈ 0.72–0.76 vs 0.75 for uniform probabilities: the
  vol-tercile conditioning adds **near-zero discrimination**. The
  probabilities are honest climatology-like frequencies, and calibration
  tables in the dashboard show exactly where they do/don't hold up.
- Robustness (NVDA 1h): thresholds −0.15 → +1,156.19%; thresholds +0.15 →
  −75.63% (n=1, meaningless); 5% missing bars → 0.6667 (n=18), +4.59%;
  3-bar receive lag → no decisions (correct). **The policy is fragile to
  threshold choice** — two extra BUY/SELL pairs around the excursion
  swing the result by ~1,200 points. That fragility is the finding.

Reproduce: `python3 scripts/run_v16_replay.py`,
`python3 scripts/bench_v16.py`.

## ML comparison status

The V1.5 ML harness (persistence / ridge / logistic / MLP, purged splits)
remains the comparison layer and is surfaced read-only in the Model
Registry. The rule policy is not assumed superior to those baselines; no
V1.6 ML model is trained, and V1.2's finding (Transformer does not beat
simple baselines) is untouched.

## Interfaces

- REST: `/api/v16/*` (see `docs/API_REFERENCE.md`)
- MCP: 10 read-only decision tools, 57 total (see `docs/MCP_TOOLS.md`)
- Dashboard: Adaptive Decision Intelligence Center, 8 pages

## Limitations

- Synthetic data only; the licensed provider is **not configured** and no
  live feed exists. Generator excursions dominate long-horizon returns.
- UTC-midnight session heuristic; no exchange calendar.
- Scenario conditioning uses trailing-vol terciles only — near-uniform
  out-of-sample, as measured above.
- Directional n at 1h is too small for skill claims; 5m n=170 is still
  excursion-dominated synthetic data.
- Threshold fragility (see robustness) — the ±0.15 variants bracket
  −76%…+1,156% on NVDA 1h.
