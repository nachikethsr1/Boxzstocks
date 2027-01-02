# V1.6 Release Notes — Adaptive Decision Intelligence Engine

V1.6 adds a decision layer on top of the V1.5 research platform. It does
not rewrite anything: features, accounting, risk and ML comparison are
reused. It produces **hypothetical BUY/SELL/HOLD/WAIT research labels**
with explanations, scenario probabilities and measured uncertainty —
never orders, never transactions, never advice. No broker exists; the
licensed data provider remains **not configured**; no live feed exists.

## Shipped

- `decision_engine/` — ObservationProcessor (new/unchanged/stale/missing/
  market-closed), causal FeatureSnapshotBuilder over V1.5 features,
  MarketConditionClassifier, 7-source DecisionScorer, versioned
  DecisionPolicy state machine, causal ScenarioEvaluator, explanation
  builder with counterfactual invalidation, append-only DecisionHistoryStore
  (`decision_*` tables), chronological ReplayEngine + evaluator, shared
  service, evidence-based decision analyst.
- REST `/api/v16/*` (11 GET + 4 POST) and 10 read-only MCP tools
  (57 total).
- Dashboard: Adaptive Decision Intelligence Center (8 pages).
- `scripts/run_v16_replay.py`, `scripts/bench_v16.py`; 30 tests in
  `tests/v16/`; CI step added.

## Honest headline results (synthetic universe)

- 1h directional accuracy 0.60–0.79 on n≈20 per asset — inside noise; no
  skill claim.
- Scenario Brier 0.72–0.76 ≈ uniform 0.75: vol-tercile conditioning has
  near-zero discrimination out of sample.
- Simulated-position returns beat the benchmark on 3 of 5 assets at 1h
  and trail badly on AMD — with extreme threshold fragility (±0.15 →
  −76%…+1,156% on NVDA 1h). The 5m NVDA +23,136% figure is the known
  generator-excursion artifact, not edge.
- Stale-gate verified: 3-bar receive lag → zero decisions (correct).

## Boundaries (unchanged)

No brokerage, real orders, deposits/withdrawals, credential collection,
guaranteed returns, or personalised advice. Hypothetical decisions are
never presented as transactions. Future live-data integration would
require permissions, licensing and legal oversight and is not present.
