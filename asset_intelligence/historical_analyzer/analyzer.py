"""Historical statistics for one asset dataset (no look-ahead in summaries).

Statistics are descriptive over the full provided history — they describe
what happened, they do not forecast. Rolling quantities are computed
causally (window ending at bar t uses bars <= t). Regime labels reuse the
documented synthetic heuristic from
``intelligence.datasets.sequence_dataset.regime_label`` (thresholds mirrored
here to keep this package torch-free; behaviour identical).

Timeframes: 5m (native), 1h and 1d (existing complete-bucket resampling),
1w (session-day candles grouped in 5s — derived locally for statistics;
1w is not a canonical store timeframe).
"""

from __future__ import annotations

import numpy as np

from data.ingestion.candles import resample_candles

REGIME_CLASSES = (
    "TRENDING_UP",
    "TRENDING_DOWN",
    "MEAN_REVERTING",
    "HIGH_VOLATILITY",
    "LOW_VOLATILITY",
)
_HIGH_VOL_THRESHOLD = 0.025
_LOW_VOL_THRESHOLD = 0.0095
_LOW_VOL_MAX_TREND = 0.01
_TREND_THRESHOLD = 0.02


def regime_label(ret20: float, future_vol: float) -> int:
    """Mirror of the V1.2 synthetic heuristic (see sequence_dataset.py)."""
    if future_vol >= _HIGH_VOL_THRESHOLD:
        return REGIME_CLASSES.index("HIGH_VOLATILITY")
    if ret20 >= _TREND_THRESHOLD:
        return REGIME_CLASSES.index("TRENDING_UP")
    if ret20 <= -_TREND_THRESHOLD:
        return REGIME_CLASSES.index("TRENDING_DOWN")
    if future_vol <= _LOW_VOL_THRESHOLD and abs(ret20) < _LOW_VOL_MAX_TREND:
        return REGIME_CLASSES.index("LOW_VOLATILITY")
    return REGIME_CLASSES.index("MEAN_REVERTING")


def _closes(candles: list[dict]) -> np.ndarray:
    return np.array([float(c["close"]) for c in candles], dtype=np.float64)


def _volumes(candles: list[dict]) -> np.ndarray:
    return np.array([float(c["volume"]) for c in candles], dtype=np.float64)


def _safe(v: float) -> float | None:
    return float(v) if np.isfinite(v) else None


def timeframe_statistics(candles: list[dict], advances_regime: bool = True) -> dict:
    closes = _closes(candles)
    volumes = _volumes(candles)
    n = len(candles)
    if n < 3:
        return {"sample_count": n, "insufficient_evidence": True}
    log_ret = np.diff(np.log(closes))
    # Max drawdown on the close path.
    peak = np.maximum.accumulate(closes)
    drawdown = closes / peak - 1.0
    max_drawdown = float(drawdown.min())
    # Rolling volatility (20-bar std of log returns, causal).
    if len(log_ret) >= 20:
        csum = np.concatenate([[0.0], np.cumsum(log_ret)])
        csum2 = np.concatenate([[0.0], np.cumsum(log_ret**2)])
        w = 20
        roll_mean = (csum[w:] - csum[:-w]) / w
        roll_var = (csum2[w:] - csum2[:-w]) / w - roll_mean**2
        roll_vol = np.sqrt(np.maximum(roll_var, 0.0))
    else:
        roll_vol = np.array([])
    # Skewness / kurtosis (excess) of returns.
    mu = float(log_ret.mean())
    sd = float(log_ret.std())
    if sd > 0:
        z = (log_ret - mu) / sd
        skew = float(np.mean(z**3))
        kurt = float(np.mean(z**4) - 3.0)
    else:
        skew, kurt = 0.0, 0.0
    ranges = np.array([float(c["high"]) - float(c["low"]) for c in candles])
    # Trend / momentum statistics.
    up_frac = float(np.mean(log_ret > 0))
    if len(log_ret) >= 20:
        mom20 = np.log(closes[20:] / closes[:-20])
    else:
        mom20 = np.array([])
    # Longest consecutive up/down runs.
    def _longest(mask: np.ndarray) -> int:
        best = cur = 0
        for v in mask:
            cur = cur + 1 if v else 0
            best = max(best, cur)
        return best

    stats = {
        "sample_count": n,
        "mean_return": _safe(log_ret.mean()),
        "median_return": _safe(np.median(log_ret)),
        "return_std": _safe(sd),
        "historical_volatility_annualized_note": (
            "per-bar std; annualization intentionally omitted (synthetic sessions are not exchange calendars)"
        ),
        "average_volume": _safe(volumes.mean()),
        "median_volume": _safe(np.median(volumes)),
        "volume_std": _safe(volumes.std()),
        "volume_cv": _safe(volumes.std() / volumes.mean()) if volumes.mean() > 0 else None,
        "average_candle_range": _safe(ranges.mean()),
        "average_range_pct": _safe(np.mean(ranges / closes)),
        "max_drawdown": _safe(max_drawdown),
        "current_drawdown": _safe(float(drawdown[-1])),
        "return_skewness": _safe(skew),
        "return_kurtosis_excess": _safe(kurt),
        "rolling_volatility_mean": _safe(roll_vol.mean()) if len(roll_vol) else None,
        "rolling_volatility_max": _safe(roll_vol.max()) if len(roll_vol) else None,
        "rolling_volatility_latest": _safe(roll_vol[-1]) if len(roll_vol) else None,
        "trend_statistics": {
            "fraction_positive_returns": _safe(up_frac),
            "longest_up_run_bars": _longest(log_ret > 0),
            "longest_down_run_bars": _longest(log_ret < 0),
            "mean_20bar_log_return": _safe(mom20.mean()) if len(mom20) else None,
            "std_20bar_log_return": _safe(mom20.std()) if len(mom20) else None,
        },
        "momentum_statistics": {
            "mean_1bar_return": _safe(log_ret.mean()),
            "autocorrelation_1lag": _safe(np.corrcoef(log_ret[:-1], log_ret[1:])[0, 1]) if len(log_ret) > 3 else None,
        },
        "return_distribution": {
            "p01": _safe(np.quantile(log_ret, 0.01)),
            "p05": _safe(np.quantile(log_ret, 0.05)),
            "p25": _safe(np.quantile(log_ret, 0.25)),
            "p50": _safe(np.quantile(log_ret, 0.50)),
            "p75": _safe(np.quantile(log_ret, 0.75)),
            "p95": _safe(np.quantile(log_ret, 0.95)),
            "p99": _safe(np.quantile(log_ret, 0.99)),
            "min": _safe(log_ret.min()),
            "max": _safe(log_ret.max()),
        },
        "start_ts": int(candles[0]["ts"]),
        "end_ts": int(candles[-1]["ts"]),
        "first_close": _safe(closes[0]),
        "last_close": _safe(closes[-1]),
        "total_log_return": _safe(float(np.log(closes[-1] / closes[0]))),
    }
    if advances_regime and n >= 40:
        # Regime distribution over trailing windows (causal trailing vol as
        # the heuristic's vol input — documented approximation for profiles).
        counts = np.zeros(len(REGIME_CLASSES), dtype=int)
        for end in range(20, n - 20, 5):
            ret20 = float(np.log(closes[end] / closes[end - 20]))
            trail_vol = float(log_ret[end - 20 : end].std()) if end >= 20 else 0.0
            label = regime_label(ret20, trail_vol * 5.0)  # scale heuristic input comparably
            counts[label] += 1
        total = int(counts.sum())
        stats["regime_distribution"] = {
            REGIME_CLASSES[i]: {
                "count": int(counts[i]),
                "fraction": _safe(counts[i] / total) if total else None,
            }
            for i in range(len(REGIME_CLASSES))
        }
    return stats


def weekly_from_daily(daily: list[dict]) -> list[dict]:
    """Group consecutive daily candles into 5-session weeks (local stats only)."""
    out = []
    for start in range(0, len(daily), 5):
        chunk = daily[start : start + 5]
        if len(chunk) < 5:
            continue
        out.append({
            "symbol": chunk[0]["symbol"],
            "timeframe": "1w",
            "ts": int(chunk[0]["ts"]),
            "open": float(chunk[0]["open"]),
            "high": max(float(c["high"]) for c in chunk),
            "low": min(float(c["low"]) for c in chunk),
            "close": float(chunk[-1]["close"]),
            "volume": sum(float(c["volume"]) for c in chunk),
            "source": chunk[0]["source"],
            "quality": "resampled",
        })
    return out


def session_daily_candles(candles_5m: list[dict], bars_per_session: int = 78) -> list[dict]:
    """Session-day candles: group 5m bars by UTC session date.

    The canonical store resampler needs 24 complete hourly buckets per UTC
    day, which intraday sessions never provide. For descriptive profile
    statistics a *session* is the meaningful day: a session-day candle is
    emitted only from a complete session (``bars_per_session`` bars),
    otherwise the partial session is dropped and counted by the caller via
    the returned report. This is statistics-only; the store keeps 5m/15m/1h.
    """
    sessions: dict[int, list[dict]] = {}
    for c in candles_5m:
        sessions.setdefault(int(c["ts"]) // 86400, []).append(c)
    out = []
    dropped = 0
    for day in sorted(sessions):
        members = sorted(sessions[day], key=lambda c: int(c["ts"]))
        if len(members) != bars_per_session:
            dropped += 1
            continue
        out.append({
            "symbol": members[0]["symbol"],
            "timeframe": "1d",
            "ts": int(members[0]["ts"]),
            "open": float(members[0]["open"]),
            "high": max(float(c["high"]) for c in members),
            "low": min(float(c["low"]) for c in members),
            "close": float(members[-1]["close"]),
            "volume": sum(float(c["volume"]) for c in members),
            "source": members[0]["source"],
            "quality": "resampled",
        })
    return out


def compute_statistics(candles_5m: list[dict], bars_per_session: int = 78) -> dict:
    """Full per-timeframe statistics block for statistics.json."""
    by_tf: dict[str, list[dict]] = {"5m": candles_5m}
    for coarser in ("15m", "1h"):
        resampled, _report = resample_candles(candles_5m, "5m", coarser)
        by_tf[coarser] = resampled or []
    by_tf["1d"] = session_daily_candles(candles_5m, bars_per_session)
    weekly = weekly_from_daily(by_tf["1d"])
    if weekly:
        by_tf["1w"] = weekly
    return {
        tf: timeframe_statistics(cs, advances_regime=(tf == "5m"))
        for tf, cs in by_tf.items()
    }
