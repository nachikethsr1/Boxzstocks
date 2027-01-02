# Simulation layer

The simulation *engine* is implemented in C++ for performance and testability
(see `core/cpp-engine/include/stockmind/`):

| Subsystem | Location | Responsibility |
| --- | --- | --- |
| Exchange / market model | `exchange.hpp` | Applies bid/ask spread from the tick, no invented fills beyond available liquidity model |
| Execution | `execution.hpp` | Fees (bps + flat), slippage (bps), fractional/whole shares, fill price degradation |
| Portfolio | `portfolio.hpp` | Virtual wallet, positions, avg cost, realized/unrealized P&L |
| Risk | `risk.hpp` | Position-value limits, max positions, session max-loss halt, per-symbol trade caps, cooldowns |
| Strategy modes | `strategy.hpp` + `configs/modes/*.json` | LOW / BALANCED / HIGH / PRIME signal policies |

This directory holds the mode specifications (mirrored by the live configs in
`configs/modes/`):

- **LOW** — strongest confirmation (`min_signal_strength` 0.65, confidence ≥ 0.60),
  trend agreement required, small target positions, long cooldowns.
- **BALANCED** — moderate confirmation, trend + volume + volatility considered.
- **HIGH** — weakest confirmation gates, more frequent evaluation, but the
  *global* loss/position limits in `configs/global.json` still bind.
- **PRIME** — technicals + model prediction + volatility + regime; when
  `prime_adaptation_enabled` is true the strategy scales its effective
  thresholds/target size by a bounded factor derived from rolling simulated
  trade outcomes, clamped to `[0.5, 1.5]` and never able to loosen global
  risk limits.

Every mode must respect the global envelope: position-value fraction,
maximum concurrent positions, and the session max-loss halt are enforced by
`RiskManager` independently of mode.
