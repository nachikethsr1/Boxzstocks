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

- Longer model training (beyond the 2-epoch quick smoke) and a fuller
  evaluation report.
- First CI run is complete and green (see header). Remaining known
  sandbox limitation: Rust could not be compiled *locally* (network
  allowlist); it is verified by the CI Rust job instead.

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
| Python unit tests (`unittest discover intelligence/tests`) | **17/17 passed** (incl. ~10M-param budget, shapes, leakage-safe splits, 1-epoch training smoke + checkpoint round-trip) |
| Integration test (`tests.integration.test_vertical_slice`) | **3/3 passed** (state schema, accounting identities, HIGH ≥ LOW fills on trend, validator agreement) |
| ONNX export + parity | exported; max abs diff ≈ 9.5e-07 |
| Evaluation CLI (fictional test split) | ran; numbers above |
| Dashboard (`npm run build`) | **passed** (tsc + vite; 161 kB JS / 51.6 kB gzip) |
| End-to-end pipeline (BALANCED, 6,000 ticks) | completed: 4 fills, equity $101,697.98 on $100,000 virtual cash (fictional; 0 open positions at end) |
| Rust `cargo test` + feed/validate smoke | **passed in CI** (run `53130656002`, 17 s job); not run locally (no toolchain obtainable in sandbox); grammar-parse clean locally |
| GitHub Actions CI (all jobs) | **run 53130656002: 4/4 jobs passed** |
| V1.1 data tests (`tests/data`: store, aggregation, resampling, gaps, CSV, replay determinism, service, MCP tools+registration, REST) | **27/27 passed** |
| MCP protocol smoke (SDK client over stdio) | **passed** — 6 tools listed, `call_tool` returns structured content |
| Dashboard build (V1.1 candlestick/replay UI) | **passed**; live-debug against REST API via Vite proxy (health/candles/quality/replay configure+step) verified |
| ASan/UBSan engine run on pipeline input | clean |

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
