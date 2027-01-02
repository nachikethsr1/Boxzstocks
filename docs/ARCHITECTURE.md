# STOCKMIND AI — Architecture

## Overview

```
┌────────────────────────────── fictional / historical-replay data ──────────────────────────────┐
│ Rust feed generator (core/rust-infrastructure)        Python mirror (data/ingestion)           │
│ seeded GBM-style ticks, regime-switching volatility   (fallback when no Rust toolchain)        │
└───────────────┬────────────────────────────────────────────────────────────────────────────────┘
                │  Tick v1 JSONL  (data/schemas/tick.schema.json)
┌───────────────▼────────────────────────────────────────────────────────────────────────────────┐
│ Rust validation pipeline (validate / check)                                                     │
│ schema rules, seq monotonicity, per-symbol ts, crossed-market & non-finite rejection            │
└───────────────┬────────────────────────────────────────────────────────────────────────────────┘
                │  validated ticks
┌───────────────▼───────────────────────────────┐   ┌────────────────────────────────────────────┐
│ C++20 simulation engine (core/cpp-engine)     │   │ Python intelligence (intelligence/)        │
│ indicators (SMA/EMA/RSI/vol/momentum/stream)  │   │ causal features (12) -> StockMindTransformer│
│ strategy modes LOW/BALANCED/HIGH/PRIME        │   │ ~10.98M params, multi-task heads:          │
│ risk manager (global envelope, unconditional) │   │ returns+uncertainty, volatility, regime,   │
│ execution (spread + slippage + fees)          │   │ signal; trained on fictional data          │
│ portfolio (cash, positions, realized/unreal.) │   │ chronologically split with purge gaps      │
└───────────────▲───────────────────────────────┘   └──────────────────┬─────────────────────────┘
                │  IPredictionProvider (predictions bundle v1)        │
                │  JSON bundle shipped; ONNX Runtime in-process       │
                │  behind STOCKMIND_WITH_ONNXRUNTIME                  │
                │  state v1 JSON                                      ▼
┌───────────────┴────────────────────────────────────────────────────────────────────────────────┐
│ TypeScript dashboard (apps/dashboard) — fetches /state.json, renders watchlist, chart,         │
│ AI predictions + confidence, portfolio/risk, mode & risk config editor (draft export)          │
└────────────────────────────────────────────────────────────────────────────────────────────────┘
```

## Component boundaries & interfaces

| Boundary | Format | Producer → Consumer |
| --- | --- | --- |
| Feed → validation → engine | Tick v1, one JSON object per line | Rust generator/validator → C++ engine (`main.cpp` parses stdin/file) |
| Python ML → C++ engine | Predictions bundle v1 (JSON) | `intelligence/inference/predict.py` → `JsonPredictionProvider` (`IPredictionProvider`) |
| C++ engine → dashboard/tests | State v1 (JSON) | `SimulationEngine::snapshot()` → dashboard `fetch("/state.json")`, integration tests |
| Mode/global config → engine | JSON (`configs/`) | parsed by `ModeConfig`/`GlobalConfig::fromJson` with range validation |

Schemas live in `data/schemas/` and are enforced by hand-written validators
(Rust, Python) and structural checks (C++, dashboard) to keep every
component buildable with stock toolchains and zero network fetches.
Migration path to generated bindings (serde/flatc) is mechanical because
the wire types are small and versioned (`schema_version: 1`).

## Inference integration

The engine depends only on `IPredictionProvider::predictionFor(symbol)`.

- **Shipped path:** Python produces `predictions.json` (PyTorch or ONNX
  Runtime backend — both behind the same `predictor.predict()` interface).
  The C++ `JsonPredictionProvider` loads it. This keeps the hot engine free
  of ML-runtime ABI coupling.
- **In-process ONNX:** `export_onnx.py` exports the exact graph the C++
  provider would consume (single `prediction_vector` tensor, opset 17;
  parity vs PyTorch measured in CI/dev runs). CMake option
  `STOCKMIND_WITH_ONNXRUNTIME=ON` links the ONNX Runtime SDK when present.
- **LibTorch:** deliberately not forced into the initial build — the
  JSON-bundle boundary plus ONNX graph covers the requirement without
  toolchain coupling; LibTorch can be added as another
  `IPredictionProvider` implementation later.

## Why no external crates/headers in Rust/C++ hot paths

The Rust crate and C++ engine use small hand-written JSON modules
(`json_min`) with unit tests, so `cargo build` / `make` succeed offline
with stock toolchains. This avoids registry/time coupling in CI and in
restricted sandboxes. The tradeoff (a limited but sufficient JSON subset)
is documented in each `json_min` module.

## Safety model

- Long-only simulated positions (shorting is not modeled).
- `RiskManager` enforces the global envelope (max position value fraction,
  max concurrent positions, session max-loss halt with liquidation of
  longs) independently of mode; PRIME adaptation is clamped to
  `[0.5, 1.5]×` on thresholds/sizes and can never loosen global limits.
- Execution crosses the spread and applies slippage/fees — flat markets
  lose to costs by construction (asserted in C++ tests).
- No broker connectivity, no credentials, no live trading anywhere.

## Performance notes

- C++ indicators are streaming with bounded ring buffers (O(1) amortized,
  no allocation after warm-up); the market-data path is separate from
  Python training and dashboard rendering.
- Measured: see `benchmarks/README.md` (numbers recorded from actual runs;
  no latency claims beyond them).

---

## V1.5 Research Foundation (added 2027-01-01)

V1.5 adds a historical-research layer (`research_engine/`) on top of the
canonical SQLite store — no competing source of truth, no changes to the
Rust/C++ boundaries above:

```
providers (synthetic generator / user CSV / fictional feed / licensed=not configured)
  → CandleStore (canonical, provenance-labelled)
  → quality engine + instrument registry
  → causal feature engineering (25 documented features, leakage-tested)
  → strategy library (9 rules, target weights)
  → backtesting (signal@t → execute open@t+delay, costs/slippage/delay/band)
  → risk metrics + robustness (sensitivity, cost stress, walk-forward folds, bootstrap)
  → ML comparison (persistence/ridge/logistic/MLP, purged chronological splits)
  → evidence-based analyst (stored records only, cited) + append-only experiment store
  → REST /api/v15/*  +  MCP research tools (13, read-only; 47 total)
  → dashboard V1.5 Center (8 pages)
```

Language roles are unchanged: Rust infrastructure/validation, C++20
simulation engine + indicators/portfolio/risk, Python research/models,
TypeScript dashboard, SQLite canonical store. V1.5 Python research code is
dependency-light (numpy; torch only for the optional MLP comparison).
See `V1_5_RELEASE_NOTES.md` and `V1.5_INSPECTION.md`.

## V1.6 — Adaptive Decision Intelligence

New package `decision_engine/` layered on V1.5 (`research_engine`), V1.4
(cross-asset context) and the canonical candle store. No V1.5/V1.4 module
was rewritten; the replay accounting reuses `research_engine.backtest._run`
so cost assumptions match exactly.

```
candles ──► ObservationProcessor ──► FeatureSnapshotBuilder ──► MarketConditionClassifier
                │ classification        │ (V1.5 causal features)        │
                │ stale/missing ──► skip│                               ▼
                ▼                       └──────────────► DecisionScorer (7 votes)
        DecisionHistoryStore ◄── DecisionPolicy.decide (state machine + guards)
                ▲                            │
                │                            ├──► ScenarioEvaluator (prefix counts, causal)
   ReplayEngine ┘                            └──► DecisionExplanationBuilder
        │  decisions at bar i, outcome at i+H attached afterwards
        ▼
   evaluate_decisions (accuracy/calibration/Brier/accounting vs benchmark)
        │
        ├──► REST /api/v16/* ──► dashboard Adaptive Decision Intelligence Center (8 pages)
        └──► MCP decision tools (10 read-only; 57 total)
```

Decision, observation, snapshot, evaluation(state), replay and policy
records live in `decision_*` tables in the canonical SQLite store;
decision rows are insert-or-ignore by deterministic DEC id (append-only).
See `docs/DECISION_ENGINE.md` for semantics and honest results.
