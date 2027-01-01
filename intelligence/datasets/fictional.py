"""Deterministic *fictional* OHLCV generation.

Symbols are invented companies. Prices follow a seeded geometric random
walk with Markov-style regime switching between trending-up, trending-down,
mean-reverting and high-volatility states. This generator exists so the
whole research pipeline (features -> model -> training -> evaluation ->
simulation dashboard) can run end-to-end without any real market data.

Generated data must never be presented as real market data, and results
measured on it say nothing about real-market performance.
"""

from __future__ import annotations

import numpy as np

FICTIONAL_SYMBOLS: tuple[str, ...] = ("ACME", "NOVQ", "HELX", "ORBL", "PINE", "ZETA")
_START_PRICES: dict[str, float] = {
    "ACME": 142.5,
    "NOVQ": 38.2,
    "HELX": 265.0,
    "ORBL": 83.7,
    "PINE": 57.9,
    "ZETA": 119.3,
}

# regime name -> (per-bar drift, per-bar sigma, anchor pull for mean reversion)
_REGIMES: dict[str, tuple[float, float, float]] = {
    "TRENDING_UP": (0.0009, 0.011, 0.0),
    "TRENDING_DOWN": (-0.0009, 0.011, 0.0),
    "MEAN_REVERTING": (0.0, 0.008, 0.02),
    "HIGH_VOLATILITY": (0.0, 0.032, 0.0),
}
_REGIME_NAMES = tuple(_REGIMES.keys())


class FictionalMarketGenerator:
    """Seeded generator of fictional OHLCV bars (one symbol at a time)."""

    def __init__(self, seed: int = 42) -> None:
        self.seed = int(seed)

    def generate_bars(
        self,
        symbol: str,
        n_bars: int = 2000,
        start_price: float | None = None,
    ) -> dict[str, np.ndarray]:
        rng = np.random.default_rng(np.random.SeedSequence([self.seed, _symbol_offset(symbol)]))
        price = float(start_price if start_price is not None else _START_PRICES.get(symbol, 100.0))
        anchor = price
        regime = _REGIME_NAMES[int(rng.integers(0, len(_REGIME_NAMES)))]
        bars_left_in_regime = int(rng.integers(120, 420))

        open_ = np.empty(n_bars)
        high = np.empty(n_bars)
        low = np.empty(n_bars)
        close = np.empty(n_bars)
        volume = np.empty(n_bars)

        for i in range(n_bars):
            if bars_left_in_regime <= 0:
                regime = _REGIME_NAMES[int(rng.integers(0, len(_REGIME_NAMES)))]
                bars_left_in_regime = int(rng.integers(120, 420))
            bars_left_in_regime -= 1
            drift, sigma, pull = _REGIMES[regime]
            log_ret = drift + sigma * rng.standard_normal()
            if pull > 0.0:
                log_ret += pull * (np.log(anchor) - np.log(price))
            o = price
            c = max(price * float(np.exp(log_ret)), 0.01)
            hi = max(o, c) * (1.0 + abs(rng.standard_normal()) * sigma * 0.6)
            lo = min(o, c) * (1.0 - abs(rng.standard_normal()) * sigma * 0.6)
            vol_base = 800_000.0 * (1.0 + sigma * 22.0)
            v = float(rng.lognormal(mean=np.log(vol_base), sigma=0.45))
            open_[i], high[i], low[i], close[i], volume[i] = o, hi, lo, c, v
            price = c
        return {"open": open_, "high": high, "low": low, "close": close, "volume": volume}


def _symbol_offset(symbol: str) -> int:
    # Stable per-symbol offset (Python's hash() is randomized per process).
    return sum((i + 1) * ord(ch) for i, ch in enumerate(symbol)) % 100_003


def generate_universe(
    seed: int = 42,
    symbols: tuple[str, ...] = FICTIONAL_SYMBOLS,
    n_bars: int = 2000,
) -> dict[str, dict[str, np.ndarray]]:
    """Generate bars for every fictional symbol (deterministic given seed)."""
    generator = FictionalMarketGenerator(seed=seed)
    return {symbol: generator.generate_bars(symbol, n_bars=n_bars) for symbol in symbols}


def dataset_fingerprint(bars_by_symbol: dict[str, dict[str, np.ndarray]]) -> str:
    """Stable SHA-256 fingerprint of a generated universe (for the registry).

    Hashes every OHLCV array in symbol order; identical generation inputs
    produce identical fingerprints across runs/platforms (float64 bytes).
    """
    import hashlib

    hasher = hashlib.sha256()
    for symbol in sorted(bars_by_symbol):
        hasher.update(symbol.encode("utf-8"))
        bars = bars_by_symbol[symbol]
        for field in ("open", "high", "low", "close", "volume"):
            hasher.update(np.ascontiguousarray(bars[field], dtype=np.float64).tobytes())
    return hasher.hexdigest()
