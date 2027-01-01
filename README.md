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

## Repository layout

| Path | Contents |
| --- | --- |
| `apps/dashboard/` | TypeScript (Vite + React) trading dashboard |
| `core/cpp-engine/` | C++20 numerical/simulation engine (fees, spread, slippage, risk limits, 4 modes) |
| `core/rust-infrastructure/` | Rust infrastructure: fictional feed generator + tick validation pipeline (zero external crates) |
| `intelligence/` | Python ML: custom Transformer (`architecture/`), training (`training/`), ONNX/PyTorch inference (`inference/`), evaluation (`evaluation/`), fictional dataset generation (`datasets/`) |
| `simulation/` | Shared simulation-mode specifications and the live mode configs used by the engine |
| `data/` | Ingestion/validation/processing notes, JSON schemas, Python fallback feed |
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
```

## Communication contract

Components exchange versioned JSON/JSONL documents (see `data/schemas/`):
ticks v1, mode configs, prediction bundles, and the engine `state.json`
consumed by the dashboard. The C++ engine defines an `IPredictionProvider`
interface: the shipped provider reads a Python-produced `predictions.json`;
an ONNX Runtime provider can be compiled in with `-DSTOCKMIND_WITH_ONNXRUNTIME=ON`
when the ONNX Runtime C++ SDK is available (see `docs/ARCHITECTURE.md`).

## Status

See [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) for what is implemented,
what is tested, and what is intentionally not yet built. Nothing in this
repository claims profitability or real-market accuracy: all market data is
fictional or explicitly historical-replay material, and all results are
simulation research output.
