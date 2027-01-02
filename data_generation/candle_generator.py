"""OHLC candle generator + session calendar for synthetic datasets.

Sessions: weekday (Mon-Fri) UTC sessions starting 14:00 UTC, 78 five-minute
bars each (6.5 simulated hours). Overnight/weekend gaps are real absences —
no candles are fabricated to fill them. Intrabar high/low are derived from
the bar sigma so every candle satisfies the OHLC invariants enforced by
``data.ingestion.candles.validate_candle``.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np

from data_generation.assets import AssetSimulationConfig
from data_generation.price_generator import generate_close_path
from data_generation.regime_generator import REGIME_STATES
from data_generation.volume_generator import generate_volumes

SESSION_START_HOUR_UTC = 14
BARS_PER_SESSION = 78
DEFAULT_TIMEFRAME = "5m"
DEFAULT_START_DATE = "2024-01-01"  # a Monday


def session_timestamps(n_sessions: int, bars_per_session: int = BARS_PER_SESSION,
                       start_date: str = DEFAULT_START_DATE) -> list[int]:
    """Epoch-second starts for every bar of ``n_sessions`` weekday sessions."""
    day = datetime.strptime(start_date, "%Y-%m-%d").replace(
        hour=SESSION_START_HOUR_UTC, tzinfo=timezone.utc
    )
    stamps: list[int] = []
    sessions_done = 0
    while sessions_done < n_sessions:
        if day.weekday() < 5:  # Mon-Fri only
            base = int(day.timestamp())
            stamps.extend(base + 300 * i for i in range(bars_per_session))
            sessions_done += 1
        day += timedelta(days=1)
    return stamps


def generate_candles(
    config: AssetSimulationConfig,
    n_sessions: int = 252,
    bars_per_session: int = BARS_PER_SESSION,
    start_date: str = DEFAULT_START_DATE,
    seed: int | None = None,
) -> list[dict]:
    """Generate one asset's full synthetic 5m candle list (deterministic)."""
    n_bars = n_sessions * bars_per_session
    path = generate_close_path(config, n_bars, seed=seed)
    rng = np.random.default_rng((config.seed if seed is None else seed) + 7919)
    volumes = generate_volumes(rng, path["returns"], path["sigma"], config.volume_base, bars_per_session)
    stamps = session_timestamps(n_sessions, bars_per_session, start_date)
    closes = path["closes"]
    sigmas = path["sigma"]
    regimes = path["regime_index"]

    candles: list[dict] = []
    prev_close = float(config.start_price)
    for i in range(n_bars):
        close = float(closes[i])
        open_ = prev_close
        # Intrabar excursion: fraction of bar sigma beyond open/close.
        up = abs(float(rng.standard_normal())) * float(sigmas[i]) * close * 0.6
        down = abs(float(rng.standard_normal())) * float(sigmas[i]) * close * 0.6
        high = max(open_, close) + up
        low = min(open_, close) - down
        if low <= 0:
            low = min(open_, close) * 0.5
        high = max(high, open_, close)
        low = min(low, open_, close)
        candles.append({
            "symbol": config.asset_id,
            "timeframe": DEFAULT_TIMEFRAME,
            "ts": int(stamps[i]),
            "open": round(open_, 10),
            "high": round(high, 10),
            "low": round(low, 10),
            "close": round(close, 10),
            "volume": round(float(volumes[i]), 2),
            "source": "simulated",
            "quality": "simulated",
            "_generator_regime": REGIME_STATES[int(regimes[i])],
        })
        prev_close = close
    return candles
