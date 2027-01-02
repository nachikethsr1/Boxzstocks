"""Volatility-regime generator: Markov chain over simulated market states.

States: ``calm_trend_up``, ``calm_trend_down``, ``sideways``,
``high_volatility``, ``low_volatility``. Each state maps to (drift, vol
multiplier) used by the price generator. Transitions are drawn from the
asset's seeded RNG with a persistence bias; the state sequence is fully
deterministic for a given seed.
"""

from __future__ import annotations

import numpy as np

REGIME_STATES = (
    "calm_trend_up",
    "calm_trend_down",
    "sideways",
    "high_volatility",
    "low_volatility",
)


def regime_parameters(state: str, base_volatility: float, trend_drift: float) -> tuple[float, float]:
    """(drift, volatility_multiplier) per bar for a simulated regime state.

    The multiplier scales the asset's base volatility (1.0 = calm), so the
    effective per-bar sigma is ``base_volatility * multiplier``.
    """
    if state == "calm_trend_up":
        return trend_drift, 1.0
    if state == "calm_trend_down":
        return -trend_drift, 1.0
    if state == "sideways":
        return 0.0, 0.7
    if state == "high_volatility":
        return 0.0, 2.6
    if state == "low_volatility":
        return 0.0, 0.35
    raise ValueError(f"unknown regime state {state!r}")


def generate_regime_sequence(rng: np.random.Generator, n_bars: int, persistence: float) -> np.ndarray:
    """Seeded Markov regime path (index array into REGIME_STATES)."""
    n_states = len(REGIME_STATES)
    stay = min(max(persistence, 0.0), 0.999)
    indices = np.empty(n_bars, dtype=np.int64)
    current = int(rng.integers(0, n_states))
    for i in range(n_bars):
        if i > 0 and rng.random() >= stay:
            # Transition: uniform random *other* state (no adjacency bias —
            # a reflecting neighbour walk would over-visit interior states
            # and bias the drift of generated paths).
            choices = [s for s in range(n_states) if s != current]
            current = int(choices[int(rng.integers(0, len(choices)))])
        indices[i] = current
    return indices
