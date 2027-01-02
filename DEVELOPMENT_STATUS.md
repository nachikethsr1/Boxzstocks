# STOCKMIND AI — Development Status

Last updated: 2027-01-01 (V1.1 data intelligence layer, branch `arena/fe1acb3d-boxzstocks`, PR #1).
V1.0 CI run `53130656002` on commit `b3bccfd`: **all four jobs passed**.
V1.1 CI run `53135651933` on commit `9e03c87`: **all four jobs passed**
(incl. new data-layer tests + seed smoke + MCP SDK install) — PR #1 updated.

## Completed features

### Rust infrastructure (`core/rust-infrastructure/`)
- Zero-external-crate stable Rust crate: fictional feed generator (seeded,
  regime-switching GBM-style ticks, Tick v1 JSONL), stateful validator
  (schema rules, seq monotonicity, per-symbol timestamps, crossed-market /
  non-finite / out-of-spread rejection with structured errors), minimal
  JSON parser, CLI with `generate` / `validate` / `check` subcommands and
  documented exit codes. Unit tests included (see Testing caveat below).

### C++20 engine (`core/cpp-engine/`)
- Streaming indicators (SMA10/30, EMA12/26, Wilder RSI14, realized vol,
  momentum, volume ratio) with bounded ring buffers.
- Simulation: spread-crossing execution with slippage (bps) + fees
  (bps + flat), fractional/whole-share modes, long-only portfolio with
  fee-inclusive average cost and realized/unrealized P&L.
- Risk manager enforcing the global envelope independent of mode
  (position-value fraction cap, max concurrent positions, session max-loss
  halt + liquidation, per-symbol caps/cooldowns).
- Four modes (LOW/BALANCED/HIGH/PRIME) from `configs/modes/*.json`;
  PRIME adds bounded `[0.5, 1.5]×` adaptation from rolling closed-trade
  outcomes, clamped so it cannot loosen global limits.
- `IPredictionProvider` interface + JSON-bundle provider (shipped path);
  ONNX Runtime in-process provider behind a CMake option (documented, off
  by default). State v1 snapshot includes positions, trades, symbol
  indicators, series, risk, stats, predictions, model metadata.
- Makefile (g++ 12) and CMake builds; ASan/UBSan clean on the full
  6,000-tick pipeline input.

### Python intelligence (`intelligence/`)
- Custom multi-task Transformer: **10,977,806 trainable parameters**
  (default config: d_model 384, 6 layers, 8 heads, seq 64, 12 causal
  features) with heads for multi-horizon expected returns (5/20/60 ticks)
  + Gaussian log-variance (uncertainty), volatility, 4-class regime, and
  BUY/SELL/HOLD signal.
- Deterministic fictional OHLCV universe generator (6 invented symbols,
  regime-switching), chronological 70/15/15 splits with max-horizon purge
  gaps (leakage-safe), reproducible training (seeded, AdamW + cosine,
  Gaussian-NLL + CE + Huber losses), checkpoint + metrics JSON.
- Common inference interface: PyTorch and ONNX Runtime predictors emitting
  the same predictions bundle v1. ONNX export (opset 17) verified with
  measured parity (max abs diff ~1e-6 torch vs ORT; prediction records
  agree to ~1e-7 on expected returns).
- Held-out evaluation CLI (directional accuracy, MAE vs naive zero-return
  baseline, regime/signal accuracy, confidence ECE).

### Dashboard (`apps/dashboard/`)
- Vite + React + TypeScript terminal: system/mode status, watchlist,
  SVG price chart with SMA overlays, AI prediction cards (confidence +
  uncertainty meters, regime, per-horizon returns), portfolio & risk
  panels, trade history, mode selector + risk sliders with draft-config
  JSON export. Fetches the real engine `state.json`; shows an explicit
  empty state (never fabricated data) when absent. Dark responsive theme.

### V1.1 Data Intelligence Layer (`data/`, `mcp_server/`)
- Normalized **candle schema v1**: timestamps, symbol, OHLCV, `source`
  (fictional/historical/simulated) and `quality`
  (observed/resampled/partial/simulated) on every bar; timeframes
  1m/5m/15m/1h/1d (epoch-aligned). Missing bars are absent rows reported
  by the quality layer — never fabricated or forward-filled.
- **SQLite store** (`data/store.py`): validated candle/tick tables,
  duplicate-safe inserts with ingest reports, tick→candle aggregation
  (partial edge buckets flagged), complete-buckets-only resampling ladder,
  per-symbol quality reports (expected-grid gaps, coverage, breakdowns).
- **Historical ingest**: educational CSV parser (epoch or ISO timestamps)
  with reject/out-of-order accounting, labelled `source=historical`.
- **Deterministic replay** (`data/replay.py`): play/pause/speed/step/seek/
  reset over candles or ticks; identical control scripts produce identical
  emission sequences (SHA-256 emission hash). State mirrored to a JSON
  sidecar so the separate-process MCP server reads the same status.
- **Shared backend**: `MarketDataService` + stdlib REST API
  (`data/rest_api.py`: snapshot/candles/range/indicators/quality/replay
  endpoints + ticker-driven replay advancement). Dashboard (via Vite
  `/api` proxy) and MCP server read the same database.
- **Read-only MCP server** (`mcp_server/`): six structured-JSON tools —
  `get_market_snapshot`, `get_candles`, `get_historical_range`,
  `get_indicator_values`, `get_replay_status`, `get_data_quality_report`.
  Works on mcp SDK 1.x (FastMCP) and 2.x (MCPServer); verified live over
  the stdio protocol with the SDK client (structured content returned).
  Errors are `{"error": ...}` payloads, never exceptions/screenshots.
- **Dashboard upgrade**: candlestick + volume charts, SMA/EMA overlays,
  RSI subplot, timeframe tabs, drag-pan/wheel-zoom/button zoom controls,
  replay transport controls (load/play/pause/step/speed/reset) with
  emitted-prefix reveal, gap markers, source/quality/coverage provenance
  line, and a dashed-amber AI-estimate annotation visually distinct from
  observed candles. Falls back to the V1.0 snapshot line chart (labelled)
  when the REST backend is offline.
- Seeded store: 36,000 fictional ticks → 601 1m bars/symbol (6 symbols),
  resampled 5m/15m/1h/1d ladder with incomplete buckets dropped+counted.
  Database is gitignored and regenerable via `scripts/seed_market_data.py`.

### V1.2 Intelligence & Model Evaluation (`intelligence/evaluation/`, `intelligence/registry.py`)
- Chronological walk-forward protocol: expanding train → validation →
  60-window purge → unseen future test, with structural leakage invariants
  (`assert_fold_integrity`) and a seeded, reproducible experiment runner
  (`python3 -m intelligence.evaluation.run_experiment`). See
  `docs/INTELLIGENCE.md` for the full methodology and measured results.
- Baseline competition scored identically (directional accuracy, MAE, RMSE,
  bias; overall + per horizon): Transformer vs persistence (zero-return) vs
  trailing-drift moving average vs ridge linear regression. Reference run
  (3 folds, 1500 bars/symbol, fictional data): Transformer dir-acc 0.5212 /
  MAE 0.06769 / RMSE 0.10731; persistence MAE 0.06593 (dir-acc 0 by
  construction); moving average dir-acc 0.5357 / MAE 0.09981; linear
  regression MAE 0.06579 / RMSE 0.10567. **The Transformer does not beat the
  baselines in this run — no improvement is claimed.**
- Uncertainty calibration: coverage vs nominal (50/80/90/95%), interval
  widths, calibration error (final fold 0.0402), and error-vs-predicted-σ
  bins with Spearman correlation.
- Regime intelligence: 5-class head (added `LOW_VOLATILITY`; legacy 4-class
  checkpoints still load). Labels are a documented synthetic heuristic —
  reference-run macro F1 0.0781 (near chance), reported honestly with
  confusion matrices and per-class P/R/F1.
- Model registry (`intelligence/registry/registry.json`, committed):
  version, parameters (10,978,191 for v1.0.0), dataset id + SHA-256
  fingerprint, training config, seed, duration, validation/test metrics,
  feature schema version, timestamp, checkpoint path (artifacts gitignored).
- Six new read-only MCP intelligence tools (`get_model_info`,
  `get_prediction_report`, `get_evaluation_metrics`,
  `compare_model_versions`, `get_uncertainty_report`,
  `get_regime_analysis`) over the shared registry/evaluation backend; the
  six V1.1 market tools are unchanged (12 tools total, verified over stdio).
- Dashboard Intelligence Center: baseline table with honest per-metric
  winners, walk-forward fold chart (train/val/test + purge gaps), per-horizon
  errors, calibration + error-vs-σ charts, regime performance, version
  history; empty state when no report exists.
- Tests: 45/45 intelligence tests pass (incl. walk-forward invariants,
  hand-checked metrics/calibration, registry persistence, intelligence MCP
  tools, tiny-experiment reproducibility).

### V1.3 Asset & Event Intelligence (`data_generation/`, `asset_intelligence/`, `event_intelligence/`)
- Synthetic datasets: five seeded demo assets (SYNTH_NVDA/AMD/AAPL/MSFT/
  SENSEX), 252 sessions × 78 five-minute bars = 19,656 candles each,
  `source=simulated`/`quality=simulated`, SHA-256 manifest hashes
  (NVDA `b5a94710…`, AMD `2abe6cc7…`, AAPL `dbf72da6…`, MSFT `c1eaa34b…`,
  SENSEX `88ded1c2…`). Generated by `python3 scripts/generate_v13_data.py`;
  loaded into the canonical SQLite store (15m/1h ladder; incomplete buckets
  dropped+counted, never fabricated).
- Asset Intelligence profiles for all five assets (v1): statistics across
  5m/15m/1h/1d-session/1w-session, chronological 70/30 holdout-tested
  patterns (negative/insufficient findings kept), per-asset baseline
  experiments (persistence/moving-average/momentum), limitations.
  `ProfileManager` caches by dataset hash + analysis version, versions and
  archives on rebuild. Example (NVDA 5m): return std 0.00588, max drawdown
  −94.2% (synthetic path), regime mix led by MEAN_REVERTING 30.8%.
- Predictive Event Intelligence: causal detector (evidence-tagged),
  empirical probability engine (volatility-scaled thresholds fixed at
  forecast time; null probabilities → `insufficient_evidence`), immutable
  SQLite event memory, lifecycle tracker
  (monitoring→developing→resolved/invalidated/expired). Reference backtest:
  2,492–2,876 events/asset; scored accuracy 0.4309–0.5017, Brier ≈
  climatology (0.629–0.662 vs 0.655–0.665), calibration error 0.022–0.044 —
  reported honestly; no skill claim on synthetic data.
- Interfaces: 10 new MCP tools (22 total, verified over stdio), REST
  `/api/v13/*` over the shared `AssetIntelligenceService`, dashboard
  Advanced Intelligence Center (Asset Explorer, profile panel, Event Radar,
  Forecast History) with visible synthetic watermark. V1.0–V1.2 tooling and
  routes preserved (candle symbol pattern widened for `_` asset ids only).
- Bugs caught by new tests and fixed: generator regime-volatility semantics
  + transition bias (paths were systematically downward); detector
  future-peeking range slice (now prefix-relative, invariance-tested).
- Docs: `docs/V1.3_ARCHITECTURE.md`, `ASSET_PROFILE_SCHEMA.md`,
  `SYNTHETIC_DATA_GENERATION.md`, `EVENT_INTELLIGENCE.md`,
  `FORECAST_EVALUATION.md`, `V1.3_CHANGELOG.md`.
- Tests: `tests/v13/` 33/33 pass; full regression green locally (intelligence
  45/45, data 27/27, integration 3/3, C++ 69/69, dashboard build).

### Platform
- `scripts/run_pipeline.py` vertical slice: feed → validate → train →
  ONNX export (best-effort, reported) → predict → C++ simulate →
  dashboard state. Python mirrors of feed/validator for toolchain-free
  environments (same rules/schema).
- Schemas in `data/schemas/`; configs in `configs/`; docs in `docs/`.
- GitHub Actions CI: C++ (make + CMake/ctest + bench smoke), Rust
  (cargo test/build + feed/validate smoke), Python (unit tests, quick
  train, ONNX parity, evaluation, integration test), dashboard (npm ci +
  build).
- `scripts/build_all.sh` runs whatever toolchains exist and reports skips.

## In progress

- V1.3 Asset & Event Intelligence: synthetic datasets, per-asset profiles,
  event detector/forecaster/tracker/evaluation, MCP + REST + dashboard
  integration — implemented, tested locally (33/33 new tests), and
  CI-verified (run 53167950024, commit `b03bd5f`: 4/4 jobs passed).
- V1.2 Intelligence & Model Evaluation: CI-verified (run 53139657104,
  commit `721b5d7`: 4/4 jobs passed).
- Longer model training (beyond 2 epochs) to see whether measured rankings
  vs baselines change; V1.2 makes no superiority claim from the current run.
- Remaining known sandbox limitation: Rust could not be compiled *locally*
  (network allowlist); it is verified by the CI Rust job instead.

## Missing features (intentional, documented)

- Tick-mode replay is exposed via the service/API (`timeframe="ticks"`)
  but the dashboard chart replays candles (the useful educational view).

- In-process ONNX Runtime C++ provider implementation (interface + CMake
  option exist; SDK not vendored). JSON-bundle provider is the shipped path.
- LibTorch provider (deliberately not forced; see docs/ARCHITECTURE.md).
- True streaming mode: engine CLI reads all stdin before processing;
  tick-at-a-time streaming over stdin/websocket is a future milestone.
- Historical CSV replay importer (any Tick-v1-conforming file already
  works; a dedicated OHLCV→ticks importer is future work).
- Live market-data connectors and any broker integration — **out of scope
  by design** (research/paper-trading only).

## Known bugs / limitations

- **Rust not compiled in the dev sandbox** (network allowlist blocks
  rustup/apt), so local verification was grammar-level (tree-sitter parse:
  all 6 files OK). The CI Rust job compiled the crate and ran `cargo test`
  plus a feed→validate smoke — **passed** in run `53130656002`. Python
  mirrors implement identical rules and are tested locally.
- **Model quality after quick training is near baseline.** 2-epoch quick
  run (seed 42, fictional test split, n=528 windows): directional accuracy
  51.5% / 55.3% / 58.0% at horizons 5/20/60; return MAE ≈ naive
  zero-return baseline (marginally worse at 5/20, marginally better at
  60); regime accuracy 19.5% (heuristic labels are hard); signal accuracy
  49.4%, ECE 0.02. These are smoke-pipeline numbers on fictional data —
  **not** evidence of market skill. Longer training is required before
  drawing any conclusion, and conclusions would still only concern the
  fictional generator.
- Training the default model is slow on CPU (2-epoch quick run on
  1,500×6 fictional bars took several minutes on 2 cores).
- Benchmark workload (pure random walk) produces 0 fills, so the recorded
  ~1.05–1.22M ticks/s covers the indicator/strategy/risk path, not
  fill-heavy paths. See `benchmarks/README.md`.

## Test results (actual runs, dev sandbox)

| Suite | Result |
| --- | --- |
| C++ unit tests (`make -C core/cpp-engine test`) | **69/69 checks passed** |
| C++ benchmark (1M ticks) | 0.82–0.95 s (~1.05–1.22M ticks/s) |
| Python unit tests (`unittest discover intelligence/tests`) | **45/45 passed** (V1.0/V1.1 core incl. ~10M-param budget, shapes, leakage-safe splits, training smoke + checkpoint round-trip; V1.2: walk-forward invariants, baselines/metrics, calibration/regime, registry, intelligence MCP tools) |
| Integration test (`tests.integration.test_vertical_slice`) | **3/3 passed** (state schema, accounting identities, HIGH ≥ LOW fills on trend, validator agreement) |
| ONNX export + parity | exported; max abs diff ≈ 9.5e-07 |
| Evaluation CLI (fictional test split) | ran; numbers above |
| Dashboard (`npm run build`) | **passed** (tsc + vite; 161 kB JS / 51.6 kB gzip) |
| End-to-end pipeline (BALANCED, 6,000 ticks) | completed: 4 fills, equity $101,697.98 on $100,000 virtual cash (fictional; 0 open positions at end) |
| Rust `cargo test` + feed/validate smoke | **passed in CI** (run `53130656002`, 17 s job); not run locally (no toolchain obtainable in sandbox); grammar-parse clean locally |
| GitHub Actions CI (all jobs) | **run 53130656002: 4/4 passed; run 53135651933 (V1.1): 4/4 passed; run 53139657104 (V1.2): 4/4 passed; run 53167950024 (V1.3): 4/4 passed; run 53170929915 (V1.4): 4/4 passed; run 53175945939 (V1.5): 4/4 passed** |
| V1.1 data tests (`tests/data`: store, aggregation, resampling, gaps, CSV, replay determinism, service, MCP tools+registration, REST) | **27/27 passed** |
| MCP protocol smoke (SDK client over stdio) | **passed** — 6 tools listed, `call_tool` returns structured content |
| V1.3 tests (`tests/v13`: synthetic generation, profiles+cache, events lifecycle, leakage invariance, MCP/REST) | **33/33 passed** |
| MCP protocol smoke (V1.3, SDK client over stdio) | **passed** — 22 tools listed; asset statistics/evaluation/history structured content; unknown-asset error payload |
| V1.3 full bootstrap (`scripts/generate_v13_data.py`, 252×78×5) | **completed** — 19,656 candles/asset valid, profiles v1 built, 2,492–2,876 events/asset created and resolved, evaluations stored |
| Dashboard build (V1.3 center) | **passed** (tsc + vite); live `/api/v13/assets` via Vite proxy verified |
| Dashboard build (V1.1 candlestick/replay UI) | **passed**; live-debug against REST API via Vite proxy (health/candles/quality/replay configure+step) verified |
| ASan/UBSan engine run on pipeline input | clean |
| V1.4 tests (`tests/v14`: alignment/correlation hand-checks, similarity+clustering invariants, market/regime/events, append-only store, REST+MCP integration, 34-tool registration) | **36/36 passed** |
| V1.4 experiments (`scripts/run_cross_asset_experiments.py`) | **completed** — 153 events stored (idempotent), EXPX_001–007 recorded; EXPX_007 cross-features do not beat own-only |
| V1.4 benchmarks (`scripts/bench_cross_asset.py`) | measured — pearson matrix 0.006s, spearman 0.533s, rolling 0.178s, similarity 0.0004s, clustering 0.0009s, overview 4.048s |

## V1.4 Cross-Asset Intelligence (2027-01-01)

- New engine `cross_asset_intelligence/` (alignment, correlation, similarity,
  Ward clustering, market aggregates, rule-defined regimes, descriptive
  cross-asset events, append-only SQLite store, EXPX_001–007 experiments,
  shared service). 12 new read-only MCP tools (**34 total**), REST
  `/api/v14/*`, dashboard Cross-Asset Intelligence Center (7 pages).
- Stored universe: 19,404 aligned 5m observations, universe hash
  `d130155e2c0768f029e7bcb4b128038bcb4b090d9730a1763a94ac2c7b4cebad`.
  153 cross-asset events stored (idempotent deterministic IDs).
- Honest results: pairwise correlations ≈ 0.00–0.01 (generator independence);
  EXPX_007 cross-features dir-acc 0.5888 vs own-only 0.5902 — **no improvement
  claimed**. Regime macro-F1 0.179 vs majority-vote reference (circularity
  caveat recorded). §20 investigations documented in `docs/V1.4_EVALUATION.md`
  (NVDA −94.22% intra-path drawdown is generator behaviour — datasets not
  rewritten; V1.2 regime head collapsed 100% to TRENDING_DOWN and is not
  reused; parameter discrepancy = stale `state.json` vs registry).
- Tests: `tests/v14` 36/36 (36), plus full regression C++ 69/69,
  intelligence 45/45, data 27/27, integration 3/3, v13 33/33, dashboard
  build OK. Benchmarks measured (`scripts/bench_cross_asset.py`): pearson
  matrix 0.006 s, spearman 0.533 s, overview 4.05 s — no C++ kernel justified.

## V1.5 Research & Product Foundation (2027-01-01)

- New `research_engine/` (providers, quality, instruments, features,
  strategies, backtest, risk, robustness, ML comparison, analyst, store,
  service) over the canonical store; `30m` timeframe added additively.
  REST `/api/v15/*`, 13 read-only MCP tools (**47 total**), 8-page
  dashboard center. Licensed provider recorded `not_configured` — no
  real-market data is fetched or fabricated; user CSV import via
  `scripts/import_historical_csv.py`.
- Stored records: 21 deterministic backtests, robustness runs
  (sensitivity/cost-stress/walk-forward), 2 ML comparisons, analyst reports.
  Bug found & fixed: per-bar micro-rebalancing → documented no-trade band;
  affected records regenerated.
- Honest results: NVDA trend returns are generator-excursion artifacts
  (137→1580→collapse) and fail walk-forward consistency (0.5 positive
  folds); mean reversion −99.65% on NVDA; ridge/logistic beat persistence
  on synthetic test splits (0.62–0.64 vs 0.51–0.55) with caveats recorded
  in `docs/MODEL_EVALUATION.md`. V1.2 findings stand (Transformer < baselines,
  regime collapse, param-count reconciled).
- Tests: `tests/v15` 34/34; full regression C++ 69/69, intelligence 45/45,
  data 27/27, integration 3/3, v13 33/33, v14 36/36, dashboard build OK.
  Benchmarks measured (`scripts/bench_v15.py`): features 1.23s (19,656 bars),
  backtest 0.013s (1h), sensitivity 7 variants 0.044s.

## Next development milestone

0. ~~V1.1 data intelligence layer (schemas, store, replay, REST, MCP,
   candlestick dashboard).~~ Done in this change set.
1. ~~Push → watch CI; fix any Rust compile issues surfaced by the Rust job.~~
   Done: run `53130656002` green across all jobs.
2. Longer training run (10+ epochs, larger fictional universe) + publish
   the evaluation table with the same honest framing; ablate feature set.
3. Implement the ONNX Runtime C++ provider behind
   `STOCKMIND_WITH_ONNXRUNTIME` and benchmark JSON-bundle vs in-process
   inference latency *with measurements* before choosing defaults.
4. Streaming engine mode (incremental stdin) + fill-heavy benchmark.
5. Historical-replay OHLCV→Tick importer with provenance labelling.

## V1.6 — Adaptive Decision Intelligence Engine

Status: **implemented and locally verified** (CI run `53238111156 (4/4 jobs passed)`).

- `decision_engine/`: observations (new/unchanged/stale/missing/closed,
  stale gate verified — 3-bar lag ⇒ 0 decisions), snapshots (V1.5 causal
  features, prefix-invariance tested), condition classifier, 7-source
  scorer, versioned policy state machine, scenario evaluator (prefix
  counts, causal; <200 windows ⇒ insufficient_data), explanation builder,
  append-only `decision_*` store, chronological replay reusing the V1.5
  `_run` accounting core, shared service, evidence-based analyst.
- REST `/api/v16/*` (11 GET + 4 POST); 10 read-only MCP tools (57 total);
  8-page Adaptive Decision Intelligence Center dashboard (build OK,
  83 modules, JS 302.73 kB / gzip 88.11 kB).
- Seed replays (synthetic universe): 1h H12 dir-acc NVDA 0.6364 (n=22) /
  AMD 0.7000 (20) / AAPL 0.6000 (20) / MSFT 0.7895 (19) / SENSEX 0.6154
  (26); Brier 0.7254–0.7595 (≈ uniform 0.75 — near-zero discrimination);
  5m NVDA 0.6529 (n=170), +23,136.16% vs −21.78% benchmark = generator
  excursion artifact, not edge. Robustness NVDA 1h: thresholds ±0.15 →
  −75.63%…+1,156.19% (fragile); missing-5% → 0.6667 (n=18).
- Tests: v16 30/30 new; full regression C++ 69/69, intelligence 45/45,
  data 27/27, integration 3/3, v13 33/33, v14 36/36, v15 34/34.
- Benches: engine build 5m 2.067s; live preview 0.256s; scenario 0.206s;
  replay 1h rerun 2.998s; analyst 0.065s; overview 0.063s.
- Boundaries unchanged: no broker/orders/live feed; licensed provider
  `not_configured`; decisions are hypothetical research labels only.

## Post-V1.6 audit — STOCKMIND V1.7 data preparation (no new version)

- Retrieved `STOCKMIND_V17_DATASETS.zip` from Google Drive (md5 + internal
  SHA256SUMS verified; originals untouched). Dataset B (synthetic, 189
  scenarios) and Dataset C (instrument metadata, 1,529 records) audited
  independently: B 72/73, C 52/53 (sole failures: repo symbol pattern vs raw
  SYN ids; 11 partial source dates — both handled by documented adapter
  annotation, no data altered). Packaged validators rerun in sandbox:
  B 52/53 (only numpy-version-locked byte-identical regeneration), C 43/43.
- Prepared copies under `STOCKMIND_DATA_PREPARATION/` (adapter rules R1–R8,
  repair log, 0 quarantined, 0 fabricated). Compatibility tested on isolated
  DBs only: prepared B ingests/idempotent-replays cleanly; V1.6 warm at bar
  50 for all 189 symbols; event processor handles dup/stale by design.
- Independent 189-scenario evaluation: criteria 255/255; verdicts
  PASS 126 / PARTIAL 48 / FAIL 15 — all FAILs engine limitations
  (corporate-action adjustment absent; ingestion accepts naive/far-future
  timestamps), zero dataset defects. Report:
  `reports/data_preparation/STOCKMIND_DATA_PREPARATION_REPORT.md`.
  No engine code changed; no version started.

## STOCKMIND V1.8 — historical data infrastructure

- Built on V1.7 (`b87e4ea`). New `historical_data/` package extending the
  V1.5 provider registry: modular adapters (Dataset B synthetic, mock,
  user_csv wrapper, licensed-provider capability-only — fetch raises),
  exchange-qualified instrument mapping over Dataset C (23 instruments;
  ambiguity-safe resolution, NSE/BSE never merged, persisted engine-symbol
  minting), timestamp/session engine over Dataset C calendars (2027;
  UNKNOWN honesty outside; future/grid rejection), auditable corporate-
  action adjustment (adjusted series separate in provenance store; raw
  prices never overwritten), per-record provenance + licensing gates
  (training requires EXPLICITLY_ALLOWED or a recorded approval), and an
  idempotent/resumable ingestion pipeline with conflict quarantine writing
  to sidecar stores only (live `market.db` schema/contents untouched).
- Replay compatibility proven on synthetic Dataset B: daily + 5m
  chronological, prefix/no-leakage, multi-instrument isolation,
  missing/stale/duplicate/closure handling. No real data held or fetched —
  Dataset A remains research-only; Dataset B stays labelled synthetic.
- Dashboard: Historical Data Management section (datasets & coverage,
  providers & licensing, ingestion & quality) over new `/api/v18/*`
  endpoints (additive dispatch in `data/rest_api.py`).
- Tests executed locally 2027-01-02: V1.8 suite 84/84 PASS; regression
  suites all OK (data 27, v13 33, v14 36, v15 34, v16 30); dashboard
  `npm run build` OK; live `/api/v18` smoke OK on a throwaway DB.
  Report: `reports/v18/V1_8_COMPLETION_REPORT.md`.
  CI: runs 53314644931 + 53314648627 on `83d649f` — 4/4 jobs pass each
  (Rust, Python incl. the new V1.8 suite, TypeScript dashboard, C++
  engine). This status-only follow-up re-runs CI on the same code.

## STOCKMIND V1.9 — adversarial validation of the V1.8 infrastructure

- Built on V1.8 (`24245d4`). Validation-focused release: no redesign, no new
  data sources. Baseline audit first (`reports/v19/BASELINE_V18_AUDIT.md`,
  probes P1–P5), then a 31-scenario adversarial suite
  (`historical_data/validation.py`, synthetic fixtures only, persisted runs
  in provenance `validation_runs`) covering raw-vs-adjusted, corporate
  actions/replay, missing 5m intervals, provider conflicts, late/out-of-order
  data, ML leakage, end-to-end chains, and performance/reproducibility.
- Twelve defects fixed (D1–D12): early-close/`SCHEDULED_OPEN` session
  misclassification (1,004 rows), daily-bar probe false gaps, duplicate
  corporate-action double-application (25.0 → 50.0), missing announcement
  gating (future-action leakage), undetected adjusted/unadjusted basis
  mixing, silent first-wins provider conflicts (now opt-in `provider_priority`
  with logged supersession, default quarantine), 63-bar train/test purge
  overlap (now 0), payload-keys-as-features leakage in `compare_models`
  (now catalog whitelist), silent gap bridging in features (now emitted +
  strict mode), non-monotonic decision `_last`, resume re-applying stored
  limit (0 further records), global out-of-order counting (now per-stream).
  Plus an FD leak: all 7 stores' `_connect()` never closed connections
  (`with conn:` commits only) — now closing context managers; measured FD
  delta 0 over 9,000 ops. Full register:
  `reports/v19/V1_9_ARCHITECTURE_REVIEW.md`.
- `/api/v19/*` endpoints (overview / latest / POST run) appended to
  `data/rest_api.py`; dashboard V1.9 Validation Center (synthetic-labelled,
  failed scenarios shown, per-scenario exact evidence). Stage reports 1–6
  and 8 under `reports/v19/`; benchmark measured, not claimed (945.2 ingest
  rec/s, 85,964.4 replay bars/s on sandbox hardware, deterministic hash).
- Tests executed locally: `tests/v19` 70/70 OK; regression data 27, v13 33,
  v14 36, v15 34, v16 30, v18 84, intelligence 45 — 359 Python tests OK;
  C++ 69/69; dashboard build OK (92 modules); live `/api/v19` smoke 31/31.
  No assertions weakened; three V1.9 test-expectation bugs corrected
  (ET/UTC session times, staleness boundary, documented rename tolerance).
  Report: `reports/v19/V1_9_COMPLETION_REPORT.md`.
  CI: run 53337203881 on `cd69d45` failed in 0s (workflow-file error —
  unquoted colon-space in the new V1.9 step name); fixed by quoting.
  Runs 53337277479 (push) + 53337288105 (PR) on `c0b333a` — 4/4 jobs pass
  each (Rust, Python incl. the new V1.9 suite, TypeScript dashboard, C++).
  This status-only follow-up re-runs CI on the same code.
