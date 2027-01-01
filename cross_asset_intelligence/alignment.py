"""Timestamp alignment of per-asset candles into paired return matrices.

Rules (no fabrication):
- A log-return at bar ts exists only when the previous bar is exactly one
  timeframe step earlier (strict grid adjacency). Gaps therefore produce
  *absent* returns, never zero returns.
- The aligned matrix keeps timestamps where **all** requested assets have a
  return (inner join). Pairwise functions elsewhere use pairwise-complete
  observations with explicit counts.
- Alignment reports original counts, aligned counts and dropped timestamps
  so missing-data impact is always visible.
"""

from __future__ import annotations

import numpy as np

from data.timeframes import timeframe_seconds


def strict_log_returns(candles: list[dict], timeframe: str = "5m") -> dict[int, float]:
    """{ts: log_return} with strict grid adjacency (previous bar exactly 1 step)."""
    step = timeframe_seconds(timeframe)
    by_ts = {int(c["ts"]): float(c["close"]) for c in candles}
    out: dict[int, float] = {}
    for ts in sorted(by_ts):
        prev = ts - step
        if prev in by_ts and by_ts[prev] > 0 and by_ts[ts] > 0:
            out[ts] = float(np.log(by_ts[ts] / by_ts[prev]))
    return out


def align_returns(
    candles_by_asset: dict[str, list[dict]],
    timeframe: str = "5m",
    start_ts: int | None = None,
    end_ts: int | None = None,
) -> dict:
    """Inner-join aligned log-return matrix across assets.

    Returns dict with assets (sorted), timestamps (aligned), matrix
    (rows=timestamps × cols=assets, numpy array), per-asset return maps,
    and alignment diagnostics.
    """
    assets = sorted(candles_by_asset.keys())
    if len(assets) < 1:
        raise ValueError("at least one asset is required")
    return_maps = {a: strict_log_returns(candles_by_asset[a], timeframe) for a in assets}
    common: set[int] | None = None
    for a in assets:
        keys = set(return_maps[a].keys())
        common = keys if common is None else (common & keys)
    timestamps = sorted(
        ts for ts in (common or set())
        if (start_ts is None or ts >= start_ts) and (end_ts is None or ts <= end_ts)
    )
    if timestamps:
        matrix = np.array(
            [[return_maps[a][ts] for a in assets] for ts in timestamps], dtype=np.float64
        )
    else:
        matrix = np.zeros((0, len(assets)), dtype=np.float64)
    universe_stamps: set[int] = set()
    for a in assets:
        universe_stamps |= set(return_maps[a].keys())
    diagnostics = {
        "assets": assets,
        "timeframe": timeframe,
        "aligned_observations": len(timestamps),
        "per_asset_return_counts": {a: len(return_maps[a]) for a in assets},
        "per_asset_candle_counts": {a: len(candles_by_asset[a]) for a in assets},
        "dropped_timestamps": len(universe_stamps) - len(timestamps),
        "note": (
            "Inner join: only timestamps where every asset has a strict "
            "grid-adjacent log-return are aligned. Missing returns are absent, never zero-filled."
        ),
    }
    return {
        "assets": assets,
        "timestamps": timestamps,
        "matrix": matrix,
        "return_maps": return_maps,
        "diagnostics": diagnostics,
    }


def pairwise_series(
    candles_by_asset: dict[str, list[dict]], asset_a: str, asset_b: str, timeframe: str = "5m"
) -> dict:
    """Pairwise-complete return series for two assets (common timestamps)."""
    ra = strict_log_returns(candles_by_asset[asset_a], timeframe)
    rb = strict_log_returns(candles_by_asset[asset_b], timeframe)
    common = sorted(set(ra) & set(rb))
    return {
        "timestamps": common,
        "x": np.array([ra[t] for t in common], dtype=np.float64),
        "y": np.array([rb[t] for t in common], dtype=np.float64),
        "count_a_total": len(ra),
        "count_b_total": len(rb),
    }
