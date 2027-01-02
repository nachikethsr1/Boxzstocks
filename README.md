# STOCKMIND AI

A professional **autonomous algorithmic trading research & paper-trading simulation
platform**. STOCKMIND AI combines a high-performance C++ simulation/numerical
engine, a reliability-focused Rust market-data infrastructure layer, a Python
PyTorch Transformer intelligence layer (~10M parameters), and a TypeScript
trading dashboard.

> **Safety boundary.** STOCKMIND AI is a research and simulation system. It
> operates **only on fictional symbols and fictional/generated or historical
> bars**. It never connects to a brokerage, never executes real-money orders,
> and never enables live automated trading. Model outputs are research signals
> for simulation — they are estimates under uncertainty, not predictions of the
> future with any certainty.

## Vertical slice

```
fictional market feed (Rust generator / Python fallback)
  → validated tick stream (Rust validator, JSONL wire format v1)
  → C++20 simulation engine (indicators, strategy modes, risk, execution, portfolio)
  → Python PyTorch Transformer inference (multi-horizon return, volatility,
    regime, signal, uncertainty) exported to ONNX
  → merged simulation state (state.json)
  → TypeScript dashboard (apps/dashboard)
```

### V1.1 — Data Intelligence Layer

A normalized candle/tick data platform (`docs/DATA_LAYER.md`):

- **Candle schema v1** with timestamps, OHLCV, multiple timeframes
  (1m/5m/15m/1h/1d), `source` (fictional/historical/simulated) and
  `quality` (observed/resampled/partial/simulated) labelling. Missing bars
  are reported as gaps — **never fabricated**.
- **SQLite store** (`data/store.py`) fed by tick aggregation, complete-only
  resampling, and educational historical-CSV ingest; seeded via
  `scripts/seed_market_data.py`.
- **Deterministic historical replay** (`data/replay.py`): play/pause/speed/
  step/seek/reset with identical outputs for identical inputs (hash-verified).
- **One shared backend**: a stdlib REST API (`python3 -m data.rest_api`,
  proxied by Vite) powers the upgraded dashboard — candlestick + volume
  charts, SMA/EMA/RSI overlays, timeframe tabs, zoom/pan, replay controls,
  and a strict visual separation between observed candles and dashed AI
  prediction estimates.
- **Read-only MCP server** (`mcp_server/`, stdio or streamable-http) with
  structured-JSON tools: `get_market_snapshot`, `get_candles`,
  `get_historical_range`, `get_indicator_values`, `get_replay_status`,
  `get_data_quality_report`.

## Repository layout

| Path | Contents |
| --- | --- |
| `apps/dashboard/` | TypeScript (Vite + React) trading dashboard |
| `core/cpp-engine/` | C++20 numerical/simulation engine (fees, spread, slippage, risk limits, 4 modes) |
| `core/rust-infrastructure/` | Rust infrastructure: fictional feed generator + tick validation pipeline (zero external crates) |
| `intelligence/` | Python ML: custom Transformer (`architecture/`), training (`training/`), ONNX/PyTorch inference (`inference/`), evaluation (`evaluation/`), fictional dataset generation (`datasets/`) |
| `simulation/` | Shared simulation-mode specifications and the live mode configs used by the engine |
| `data/` | Normalized candle/tick schemas, SQLite store, ingestion + validation, deterministic replay, REST backend (`docs/DATA_LAYER.md`) |
| `mcp_server/` | Read-only MCP server for AI agents (6 market-data + 6 intelligence + 10 asset/event tools, structured JSON) |
| `data_generation/` | Deterministic synthetic dataset generation for the 5 demo assets (V1.3) |
| `asset_intelligence/` | Per-asset historical profiles: statistics, patterns, research, limitations (V1.3) |
| `event_intelligence/` | Causal event detector, empirical probabilities, immutable event memory, lifecycle tracker (V1.3) |
| `tests/` | End-to-end integration test for the vertical slice |
| `benchmarks/` | Benchmarks (C++ engine throughput) and measured results |
| `configs/` | Global + per-mode risk configuration |
| `docs/` | Architecture, build, and schema documentation |
| `scripts/` | Pipeline orchestration and build scripts |
| `DEVELOPMENT_STATUS.md` | Honest living status: done / in progress / missing / bugs / test results |

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/BUILD.md](docs/BUILD.md).

## Quick start

```bash
# C++ engine (g++ only; a CMake build is also provided)
make -C core/cpp-engine            # builds build/stockmind-engine
make -C core/cpp-engine test       # unit tests

# Rust infrastructure (requires a Rust toolchain; zero external crates)
cargo test --manifest-path core/rust-infrastructure/Cargo.toml

# Python intelligence
pip install -r intelligence/requirements.txt
python3 -m intelligence.training.train --epochs 2 --quick
python3 -m unittest discover -s intelligence/tests -t . -v

# Dashboard
cd apps/dashboard && npm install && npm run dev

# Full vertical slice (feed → validate → infer → simulate → dashboard state)
python3 scripts/run_pipeline.py

# V1.1 data layer: seed candles, serve the shared backend, talk MCP
python3 scripts/seed_market_data.py --ticks 36000 --seed 42 --clear
python3 -m data.rest_api            # :8787 — dashboard backend (Vite proxies /api here)
python3 -m mcp_server.server        # read-only MCP server over stdio
python3 -m unittest discover -s tests/data -t .   # data-layer tests
```

## Communication contract

Components exchange versioned JSON/JSONL documents (see `data/schemas/`):
ticks v1, mode configs, prediction bundles, and the engine `state.json`
consumed by the dashboard. The C++ engine defines an `IPredictionProvider`
interface: the shipped provider reads a Python-produced `predictions.json`;
an ONNX Runtime provider can be compiled in with `-DSTOCKMIND_WITH_ONNXRUNTIME=ON`
when the ONNX Runtime C++ SDK is available (see `docs/ARCHITECTURE.md`).

## V1.2 Intelligence & Model Evaluation

The model is evaluated with leakage-safe chronological walk-forward splits
(train earlier → validation → 60-window purge → unseen future test),
competed against persistence, moving-average and linear-regression baselines,
checked for uncertainty calibration and regime classification quality, and
tracked in an append-only model registry (dataset hash, seed, config, metrics).
The dashboard Intelligence Center and six new MCP tools
(`get_model_info`, `get_prediction_report`, `get_evaluation_metrics`,
`compare_model_versions`, `get_uncertainty_report`, `get_regime_analysis`)
surface the same measured results. In the reference run the Transformer does
**not** beat the simple baselines — see [docs/INTELLIGENCE.md](docs/INTELLIGENCE.md)
for the honest numbers, protocol, and limitations. Reproduce with
`python3 -m intelligence.evaluation.run_experiment`.

## V1.3 Asset + Event Intelligence (synthetic demo assets)

STOCKMIND now generates five deterministic synthetic demo datasets
(NVIDIA / AMD / Apple / Microsoft / BSE Sensex — educational labels only,
prices are fictional) at `data/synthetic/<ASSET>/`, loads them into the
canonical SQLite store, and builds a permanent per-asset intelligence
profile (statistics, holdout-tested patterns, baseline experiments,
limitations) that is cached and invalidated by dataset hash. A separate
causal event-intelligence system watches observations, issues timestamped
multi-horizon forecasts (1h/4h/24h/1w in trading bars) with volatility-scaled
outcome definitions fixed at forecast time, resolves them later, and reports
measured calibration (reference run: accuracy 0.43–0.50, Brier ≈ climatology
— no skill claimed). Ten new MCP tools and `/api/v13/*` REST routes expose
the same backend; the dashboard shows an Asset Explorer, profile panels,
Event Radar and Forecast History under a visible
`SYNTHETIC EDUCATIONAL DATA — NOT REAL MARKET PRICES` watermark. Bootstrap
with `python3 scripts/generate_v13_data.py`. Details:
[docs/V1.3_ARCHITECTURE.md](docs/V1.3_ARCHITECTURE.md).

## V1.4 Cross-Asset Intelligence (synthetic demo assets)

V1.4 adds a multi-asset research layer over the five stored synthetic assets
(`cross_asset_intelligence/`): timestamp-aligned Pearson/Spearman correlation
(matrices, pairwise, rolling — missing bars are absent, never zero-filled,
paired counts reported), z-standardized asset similarity with ranked
neighbours and feature contributions, deterministic Ward clustering with
silhouette quality, equal-weighted market-wide aggregates, a rule-defined
market-regime monitor (the collapsed V1.2 regime head is not reused), and
descriptive cross-asset events (153 stored append-only; no probabilities).

- **MCP**: 12 new read-only cross-asset tools — **34 total**. **REST**:
  `/api/v14/*` over the same `CrossAssetService` backend.
- **Experiments** EXPX_001–007 are recorded with dataset hashes and
  limitations; EXPX_007 measures that cross-asset features do **not** improve
  direction prediction over own-asset features — reported honestly.
- **Dashboard**: Cross-Asset Intelligence Center (7 pages) with synthetic
  watermark and loading/empty/error/insufficient states.
- Measured on the stored universe: NVDA×AMD Pearson ≈ 0.0036 (n=19,404) —
  the generator's assets are near-independent, and V1.4 reports that rather
  than inventing coupling. See `docs/V1.4_EVALUATION.md` (incl. §20
  investigations: NVDA −94.22% intra-path drawdown, V1.2 regime collapse,
  parameter-count discrepancy — all documented, history unchanged).

```bash
python3 scripts/run_cross_asset_experiments.py   # events + EXPX_001-007
python3 scripts/bench_cross_asset.py             # measured benchmarks
python3 -m unittest discover -s tests/v14 -t .   # 36 tests
```

## V1.5 Research & Product Foundation

Historical research on stored data: provider registry (synthetic/user-CSV/
fictional configured; **licensed real-market provider explicitly not
configured** — nothing is fetched or fabricated), instrument registry,
data-quality engine, 25 causal features, 9-strategy library, chronological
backtesting with explicit costs/slippage/delay, risk + robustness analytics
(parameter sensitivity, cost stress, walk-forward folds), honest ML
comparison vs baselines, and an evidence-based AI analyst that cites stored
experiment IDs. 13 new read-only MCP tools (**47 total**), REST `/api/v15/*`,
and an 8-page dashboard center. All outputs are labelled simulated/
hypothetical — no brokerage or real-money functionality exists.

```bash
python3 scripts/run_v15_research.py        # backtests + robustness + ML on stored universe
python3 scripts/bench_v15.py               # measured benchmarks
python3 scripts/import_historical_csv.py --file daily.csv --timeframe 1d --symbol AAPL
python3 -m unittest discover -s tests/v15 -t .   # 34 tests
```

Headline honesty: trend-rule returns on SYNTH_NVDA are inflated by the
generator's 137→1580→collapse excursion (V1.4 §20) and do **not** survive
walk-forward partitioning (0.5 positive folds); mean reversion loses
−99.65%. See `docs/V1_5_RELEASE_NOTES.md` and `docs/MODEL_EVALUATION.md`.

## Status

See [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) for what is implemented,
what is tested, and what is intentionally not yet built. Nothing in this
repository claims profitability or real-market accuracy: all market data is
fictional or explicitly historical-replay material, and all results are
simulation research output.

## V1.6 — Adaptive Decision Intelligence Engine

V1.6 adds an explainable decision layer on top of V1.5: an observation
processor (new/unchanged/stale/missing/market-closed — stale data never
decides), causal feature snapshots reusing the V1.5 features, a market
condition classifier, a 7-source weighted scorer with a versioned policy
state machine (NO_POSITION ↔ SIMULATED_POSITION_OPEN, plus
INSUFFICIENT_DATA / OBSERVATION_ONLY), empirical scenario probabilities,
and append-only decision records with explanations and invalidation
conditions. Decisions are **hypothetical research labels** — never orders
or transactions; no broker or live feed exists (licensed provider still
`not_configured`).

Chronological replay persists decisions before outcomes, then evaluates
them honestly (directional accuracy, calibration, Brier, accounting vs
buy-and-hold). Headline honesty: 1h directional accuracy 0.60–0.79 on
n≈20 (noise), scenario Brier ≈0.72–0.76 vs 0.75 uniform (near-zero
discrimination), and extreme threshold fragility (±0.15 → −76%…+1,156%
on NVDA 1h). See `docs/DECISION_ENGINE.md`.

Interfaces: REST `/api/v16/*`, 10 read-only MCP tools (57 total), and the
8-page Adaptive Decision Intelligence Center dashboard.

```bash
python3 scripts/run_v16_replay.py   # 1h replays (5 assets) + 5m NVDA + robustness
python3 scripts/bench_v16.py
python3 -m unittest discover -s tests/v16 -t .
```
