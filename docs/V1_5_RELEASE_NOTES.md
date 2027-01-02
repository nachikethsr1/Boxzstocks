# V1.5 Release Notes — Research & Product Foundation

Date: 2027-01-01 · Branch: `arena/fe1acb3d-boxzstocks` · Builds on V1.4
(`3aac785`, CI 53170929915 green).

## Summary
V1.5 turns STOCKMIND into a historical research platform: provider registry
with honest licensing, instrument registry, data-quality engine, causal
feature engineering, a 9-strategy research library, a chronological
backtesting engine with explicit costs, risk/robustness analytics, an ML
comparison suite, an evidence-based AI analyst, and 8 new dashboard pages —
all over the canonical SQLite store, with REST (`/api/v15/*`) and 13 new
read-only MCP tools (47 total) sharing one backend. No brokerage, no real
orders, no fabricated data.

## Added
- `research_engine/`: providers (+user-CSV adapter), quality engine,
  instruments, features (25 documented causal features), strategies (9),
  backtest, risk, robustness, ml_research, analyst, store, service.
- `30m` timeframe (additive; schema enum extended).
- REST `/api/v15/*` (GET + simulation POSTs), MCP research tools (13).
- Dashboard V1.5 Center: Research Overview, Market Explorer, Strategy
  Laboratory, Backtest Studio, Risk Intelligence, AI Research Analyst,
  Experiment Center, Product & System.
- Scripts: `run_v15_research.py`, `bench_v15.py`, `import_historical_csv.py`.
- Tests: `tests/v15` (34). Docs: this file + DATA_SOURCES, DATA_QUALITY,
  STRATEGY_RESEARCH, BACKTESTING, RISK_METRICS, MODEL_EVALUATION,
  MCP_TOOLS, API_REFERENCE, PRODUCT_READINESS, TESTING, V1.5_INSPECTION.
- Stored research records: 21 backtests (9 strategies × NVDA + headlines ×
  other assets), robustness runs (sensitivity/cost-stress/walk-forward),
  2 ML comparisons, analyst reports.

## Honest headline results
- Trend rules show extreme simulated returns on SYNTH_NVDA — an artifact of
  the generator's 137→1580→collapse excursion (V1.4 §20), not evidence of
  edge. Walk-forward folds for ma_crossover are inconsistent (0.5 positive),
  mean reversion loses −99.65%: the robustness suite earns its keep.
- ML: ridge/logistic beat persistence on synthetic test splits
  (0.62–0.64 vs 0.51–0.55 dir-acc) — synthetic-only, single-split; the V1.2
  Transformer record (did not beat baselines; regime collapse) stands.
- Licensed real-market data remains **not configured** by design.

## Bug found & fixed during V1.5
Backtest micro-rebalancing traded on nearly every bar (19,655 fills for
buy-and-hold). Fixed with a documented no-trade band
(`rebalance_band_fraction`, default 0.1%); affected research records were
cleared and regenerated. Buy-and-hold now maintains its target within the
band (still some fills on volatile series — disclosed in BACKTESTING.md).

## Preserved
V1.0–V1.4 behaviour and tests (C++ 69, intelligence 45, data 27,
integration 3, v13 33, v14 36), Candle schema (additive enum), all 34
pre-V1.5 MCP tools, simulation-only boundaries. Migrations are additive
(`research_*` tables in the canonical DB; no existing data touched).

## Local setup
```bash
python3 scripts/generate_v13_data.py          # synthetic universe (once)
python3 scripts/run_v15_research.py           # stored research records
python3 -m data.rest_api                      # :8787
cd apps/dashboard && npm run dev              # :5173 (proxies /api)
python3 scripts/import_historical_csv.py --file your.csv --timeframe 1d --symbol AAPL
```
No credentials required for any core path.
