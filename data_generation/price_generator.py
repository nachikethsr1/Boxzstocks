"""Synthetic price process: regime drift + volatility clustering + shocks.

Returns are log-returns per 5-minute bar:
``r = drift + sigma_t * z + shock`` where ``sigma_t`` follows a GARCH-like
recursion around the regime's target volatility ``base * multiplier``
(clustering: large |z| raises near-term volatility), ``z`` is standard
normal from the seeded RNG, and rare bounded shocks add tail moves. The
output is a close-price path starting at the configured synthetic anchor.
Regime drifts are symmetric, so generated paths have no systematic
directional bias.
"""

from __future__ import annotations

import numpy as np

from data_generation.assets import AssetSimulationConfig
from data_generation.regime_generator import REGIME_STATES, generate_regime_sequence, regime_parameters

MAX_SHOCK_SIGMA = 6.0  # shocks bounded at 6 sigma — large but finite


def generate_close_path(config: AssetSimulationConfig, n_bars: int, seed: int | None = None) -> dict:
    rng = np.random.default_rng(config.seed if seed is None else seed)
    regime_idx = generate_regime_sequence(rng, n_bars, config.regime_persistence)
    z = rng.standard_normal(n_bars)
    shock_mask = rng.random(n_bars) < config.shock_probability
    shock_sign = rng.choice(np.array([-1.0, 1.0]), size=n_bars)
    shock_size = rng.uniform(2.5, MAX_SHOCK_SIGMA, size=n_bars)

    closes = np.empty(n_bars, dtype=np.float64)
    returns = np.empty(n_bars, dtype=np.float64)
    sigma_path = np.empty(n_bars, dtype=np.float64)
    price = float(config.start_price)
    # GARCH-like variance state initialised at the calm target variance.
    variance = config.base_volatility**2
    alpha, beta = 0.10, 0.85
    prev_z = 0.0
    for i in range(n_bars):
        state = REGIME_STATES[int(regime_idx[i])]
        drift, vol_mult = regime_parameters(state, config.base_volatility, config.trend_drift)
        target_var = (config.base_volatility * vol_mult) ** 2
        # Mean-reverting variance toward the regime target, lifted by the
        # previous bar'sstandardised shock (clustering).
        omega = (1.0 - alpha - beta) * target_var
        variance = omega + alpha * target_var * prev_z**2 + beta * variance
        variance = float(np.clip(variance, target_var * 0.05, target_var * 9.0))
        sigma = float(np.sqrt(variance))
        r = drift + sigma * float(z[i])
        if shock_mask[i]:
            r += float(shock_sign[i]) * float(shock_size[i]) * sigma
        returns[i] = r
        sigma_path[i] = sigma
        prev_z = float(z[i]) if sigma > 0 else 0.0
        price *= float(np.exp(r))
        # Safety floor/ceiling keeps the synthetic path finite and positive.
        price = float(min(max(price, config.start_price * 1e-3), config.start_price * 1e3))
        closes[i] = price
    return {
        "closes": closes,
        "returns": returns,
        "sigma": sigma_path,
        "regime_index": regime_idx,
        "rng_final_state": None,  # reproducibility is via seed, not state dumps
    }
