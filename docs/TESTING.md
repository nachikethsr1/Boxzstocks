# Testing (V1.5 §22)

## Suites & counts (all executed locally for V1.5; CI repeats them)

| Suite | Tests | Covers |
| --- | --- | --- |
| C++ engine (`make -C core/cpp-engine test`) | 69 checks | indicators, portfolio, risk, execution, accounting |
| `intelligence/tests` | 45 | Transformer shapes, leakage-safe splits, walk-forward, registry, calibration |
| `tests/data` | 27 | store, resampling, gaps, replay determinism, REST/MCP |
| `tests/integration` | 3 | end-to-end vertical slice |
| `tests/v13` | 33 | synthetic generation, profiles, causal events, leakage invariance |
| `tests/v14` | 36 | correlation/alignment, similarity/clustering, market/regime/events, REST/MCP |
| `tests/v15` | 34 | features + leakage invariance, strategies, hand-checked backtest accounting, risk metrics, robustness shape/chronology, providers/instruments/quality, CSV import, service idempotence, analyst citations, ML comparison, REST+MCP (47 tools) |
| Dashboard | build | `tsc -b && vite build` must pass |

Rust: `cargo test` runs in CI (no local toolchain in the sandbox — stated,
not hidden). C++ ASan/UBSan run was clean in V1.3 and the engine is
untouched since.

## V1.5-specific guarantees under test

- **Leakage**: truncating the future leaves every feature's prefix
  bit-identical; backtest executions occur exactly at `signal_bar + delay`.
- **Accounting**: hand-computed buy-and-hold equity (no-cost and costed),
  cash flatness, benchmark excess identity.
- **Idempotence/append-only**: identical backtest config+data → same ID,
  `created=false`; experiments only append.
- **Analyst honesty**: missing evidence → `inconclusive`/`unavailable`,
  never invented numbers; answers cite stored IDs.
- **Registration**: MCP exposes exactly 47 tools (asserted in data/v13/v14/
  v15 suites).

## Run locally

```bash
make -C core/cpp-engine test
python3 -m unittest discover -s intelligence/tests -t intelligence
python3 -m unittest discover -s tests/data -t .
python3 -m unittest discover -s tests/integration -t .
python3 -m unittest discover -s tests/v13 -t .
python3 -m unittest discover -s tests/v14 -t .
python3 -m unittest discover -s tests/v15 -t .
cd apps/dashboard && npm run build
```

CI (`.github/workflows/ci.yml`, 4 jobs) runs Rust, C++, dashboard build and
the full Python stack including the v15 step added in V1.5.
