"""Synthetic volume generator.

Volume responds to simulated activity: it scales with absolute return and
volatility (busy bars trade more in this simulation), follows a mild
intraday U-shape across each session, and carries lognormal noise. Units
are fictional — they do not represent actual trading volume of any company.
"""

from __future__ import annotations

import numpy as np


def generate_volumes(
    rng: np.random.Generator,
    returns: np.ndarray,
    sigma: np.ndarray,
    base_volume: float,
    bars_per_session: int,
) -> np.ndarray:
    n = len(returns)
    idx_in_session = np.arange(n) % max(bars_per_session, 1)
    frac = idx_in_session / max(bars_per_session - 1, 1)
    u_shape = 1.0 + 0.6 * (2.0 * frac - 1.0) ** 2  # busier at open/close
    activity = 1.0 + 8.0 * np.abs(returns) + 40.0 * sigma
    noise = rng.lognormal(mean=0.0, sigma=0.45, size=n)
    volumes = base_volume * u_shape * activity * noise
    return np.maximum(volumes, 1.0)
