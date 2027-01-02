"""Supported candle timeframes and grid arithmetic (all UTC, epoch seconds).

Timeframes align to the Unix epoch grid: a bar's ``ts`` is the start of its
bucket, ``ts % seconds == 0``. Multi-day/week alignment subtleties are out
of scope for the intraday educational timeframes plus ``1d`` (epoch-aligned
days = UTC days).
"""

from __future__ import annotations

TIMEFRAMES: dict[str, int] = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "1d": 86400,
}

# Resampling ladder: each timeframe may be aggregated from the next finer one.
NEXT_FINER: dict[str, str | None] = {
    "1d": "1h",
    "1h": "15m",
    "15m": "5m",
    "30m": "15m",
    "5m": "1m",
    "1m": None,
}

BASE_TIMEFRAME = "1m"


def timeframe_seconds(timeframe: str) -> int:
    try:
        return TIMEFRAMES[timeframe]
    except KeyError:
        raise ValueError(
            f"unsupported timeframe {timeframe!r}; supported: {sorted(TIMEFRAMES)}"
        ) from None


def floor_to_grid(ts: int, timeframe: str) -> int:
    seconds = timeframe_seconds(timeframe)
    return (int(ts) // seconds) * seconds


def is_aligned(ts: int, timeframe: str) -> bool:
    return int(ts) % timeframe_seconds(timeframe) == 0


def expected_bar_starts(start_ts: int, end_ts: int, timeframe: str) -> list[int]:
    """All grid bar starts in [start_ts, end_ts] inclusive (aligned start)."""
    seconds = timeframe_seconds(timeframe)
    first = floor_to_grid(start_ts, timeframe)
    last = floor_to_grid(end_ts, timeframe)
    return list(range(first, last + 1, seconds))


def bars_per_bucket(finer: str, coarser: str) -> int:
    """How many ``finer`` bars make one ``coarser`` bar (must divide evenly)."""
    coarse_s = timeframe_seconds(coarser)
    fine_s = timeframe_seconds(finer)
    if coarse_s <= fine_s or coarse_s % fine_s != 0:
        raise ValueError(f"cannot resample {finer} -> {coarser}: not an even multiple")
    return coarse_s // fine_s
