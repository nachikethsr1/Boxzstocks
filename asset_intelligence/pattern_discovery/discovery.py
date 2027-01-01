"""Historical pattern discovery with honest out-of-sample evaluation.

Protocol: the dataset is split chronologically (first 70% = discovery,
last 30% = holdout). Rule-based candidate patterns are *defined* on the
discovery segment parameters (thresholds from discovery-segment trailing
statistics only), then evaluated on the untouched holdout segment:
occurrence counts and forward-return (12-bar) statistics. A pattern is
never declared successful from discovery data alone; negative and
insufficient-evidence results are recorded as findings too.

All pattern conditions at bar t use only bars <= t (causal features).
"""

from __future__ import annotations

import numpy as np

FORWARD_BARS = 12
DISCOVERY_FRACTION = 0.7
MIN_TEST_OCCURRENCES = 30


def _features(candles: list[dict]):
    closes = np.array([float(c["close"]) for c in candles])
    highs = np.array([float(c["high"]) for c in candles])
    lows = np.array([float(c["low"]) for c in candles])
    vols = np.array([float(c["volume"]) for c in candles])
    log_ret = np.concatenate([[0.0], np.diff(np.log(closes))])
    return closes, highs, lows, vols, log_ret


def _rolling_std(x: np.ndarray, window: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    csum = np.concatenate([[0.0], np.cumsum(x)])
    csum2 = np.concatenate([[0.0], np.cumsum(x**2)])
    for i in range(window, len(x)):
        seg = x[i - window + 1 : i + 1]
        out[i] = seg.std()
    return out


def _rolling_median(x: np.ndarray, window: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    for i in range(window, len(x)):
        out[i] = np.median(x[i - window + 1 : i + 1])
    return out


def _forward_returns(closes: np.ndarray, index: int, horizon: int = FORWARD_BARS) -> float | None:
    if index + horizon >= len(closes):
        return None
    return float(np.log(closes[index + horizon] / closes[index]))


def _condition_masks(candles: list[dict]) -> dict[str, tuple[np.ndarray, dict]]:
    """Return {pattern_name: (causal boolean mask, conditions dict)}."""
    closes, highs, lows, vols, log_ret = _features(candles)
    n = len(closes)
    sma50 = np.full(n, np.nan)
    csum = np.concatenate([[0.0], np.cumsum(closes)])
    for i in range(50, n):
        sma50[i] = (csum[i + 1] - csum[i - 49]) / 50.0
    vol20 = _rolling_std(log_ret, 20)
    vol_med_trailing = _rolling_median(vol20, 250)
    vol_base = np.nanmedian(vol20[20:]) if n > 40 else np.nan
    vol_median = _rolling_median(vols, 100)
    range_pct = (highs - lows) / closes
    range_med = _rolling_median(range_pct, 100)

    trail12 = np.full(n, np.nan)
    trail12[12:] = np.log(closes[12:] / closes[:-12])
    sigma12 = vol20 * np.sqrt(12)
    price_z = (closes - sma50) / (sma50 * np.nan_to_num(vol20, nan=np.nan) + 1e-12)

    masks: dict[str, tuple[np.ndarray, dict]] = {}
    masks["momentum_continuation"] = (
        (trail12 > 2.0 * sigma12) & (closes > sma50),
        {"trailing_12bar_return_gt": "2 * trailing_sigma_12", "above_sma50": True, "forward_horizon_bars": FORWARD_BARS},
    )
    masks["mean_reversion_after_decline"] = (
        (price_z < -2.0) & (trail12 < 0),
        {"price_z_vs_sma50_lt": -2.0, "forward_horizon_bars": FORWARD_BARS},
    )
    masks["mean_reversion_after_advance"] = (
        (price_z > 2.0) & (trail12 > 0),
        {"price_z_vs_sma50_gt": 2.0, "forward_horizon_bars": FORWARD_BARS},
    )
    masks["high_volatility_period"] = (
        vol20 > 1.8 * vol_med_trailing,
        {"rolling_vol_gt": "1.8 * trailing_median_vol", "forward_horizon_bars": FORWARD_BARS},
    )
    masks["low_volatility_contraction"] = (
        vol20 < 0.5 * vol_med_trailing,
        {"rolling_vol_lt": "0.5 * trailing_median_vol", "forward_horizon_bars": FORWARD_BARS},
    )
    masks["volume_anomaly"] = (
        vols > 3.0 * vol_median,
        {"volume_gt": "3 * trailing_median_volume_100", "forward_horizon_bars": FORWARD_BARS},
    )
    masks["range_expansion"] = (
        range_pct > 2.0 * range_med,
        {"range_gt": "2 * trailing_median_range_100", "forward_horizon_bars": FORWARD_BARS},
    )
    # Trend persistence: >=8 of last 10 bars positive log returns.
    pos = (log_ret > 0).astype(int)
    persist = np.zeros(n, dtype=bool)
    run = np.convolve(pos, np.ones(10, dtype=int), mode="full")[:n]
    persist[10:] = run[10:] >= 8
    masks["trend_persistence"] = (
        persist & (closes > sma50),
        {"positive_bars_in_last_10_gte": 8, "above_sma50": True, "forward_horizon_bars": FORWARD_BARS},
    )
    for name in masks:
        mask, cond = masks[name]
        masks[name] = (np.nan_to_num(mask, nan=False), cond)
    return masks


_CATEGORY = {
    "momentum_continuation": "momentum",
    "mean_reversion_after_decline": "mean_reversion",
    "mean_reversion_after_advance": "mean_reversion",
    "high_volatility_period": "volatility",
    "low_volatility_contraction": "volatility",
    "volume_anomaly": "volume_anomalies",
    "range_expansion": "volatility",
    "trend_persistence": "trend_persistence",
}

_DESCRIPTIONS = {
    "momentum_continuation": "Strong trailing 12-bar advance above the 50-bar average; test whether gains continued.",
    "mean_reversion_after_decline": "Price extended below its 50-bar average after a decline; test whether bounces followed.",
    "mean_reversion_after_advance": "Price extended above its 50-bar average after an advance; test whether pullbacks followed.",
    "high_volatility_period": "Rolling volatility far above its trailing median.",
    "low_volatility_contraction": "Rolling volatility far below its trailing median (range contraction).",
    "volume_anomaly": "Volume at least 3x the trailing 100-bar median.",
    "range_expansion": "Candle range at least 2x the trailing median range.",
    "trend_persistence": "At least 8 of the last 10 bars up while above the 50-bar average.",
}


def discover_patterns(candles: list[dict]) -> list[dict]:
    """Discover + holdout-evaluate candidate patterns for one asset."""
    n = len(candles)
    closes = np.array([float(c["close"]) for c in candles])
    split = int(n * DISCOVERY_FRACTION)
    masks = _condition_masks(candles)

    # Baseline: unconditional forward-return stats on the holdout segment.
    holdout_fwd = [
        _forward_returns(closes, i) for i in range(split, n - FORWARD_BARS)
    ]
    holdout_fwd = np.array([v for v in holdout_fwd if v is not None])
    baseline = {
        "mean_forward_return": float(holdout_fwd.mean()) if len(holdout_fwd) else None,
        "hit_rate_positive": float(np.mean(holdout_fwd > 0)) if len(holdout_fwd) else None,
        "sample_count": int(len(holdout_fwd)),
    }

    patterns = []
    for idx, (name, (mask, conditions)) in enumerate(sorted(masks.items()), start=1):
        def _stats(lo: int, hi: int) -> dict:
            occ_idx = [i for i in range(lo, min(hi, n - FORWARD_BARS)) if mask[i]]
            fwds = np.array([_forward_returns(closes, i) for i in occ_idx], dtype=float)
            return {
                "occurrences": int(len(occ_idx)),
                "mean_forward_return": float(fwds.mean()) if len(fwds) else None,
                "hit_rate_positive": float(np.mean(fwds > 0)) if len(fwds) else None,
            }

        disc = _stats(0, split)
        test = _stats(split, n)
        limitations = []
        if test["occurrences"] < MIN_TEST_OCCURRENCES:
            status = "insufficient_evidence"
            limitations.append(
                f"Only {test['occurrences']} holdout occurrences (< {MIN_TEST_OCCURRENCES}); no claim made."
            )
        else:
            status = "research_candidate"
            if test["mean_forward_return"] is None or baseline["mean_forward_return"] is None:
                limitations.append("Forward-return baseline unavailable.")
            elif abs(test["mean_forward_return"]) <= abs(baseline["mean_forward_return"]):
                limitations.append(
                    "Holdout mean forward return does not exceed the unconditional baseline magnitude; "
                    "no edge demonstrated."
                )
        patterns.append({
            "pattern_id": f"PATTERN_{idx:03d}",
            "name": name,
            "category": _CATEGORY.get(name, "momentum"),
            "description": _DESCRIPTIONS.get(name, ""),
            "conditions": conditions,
            "observations": {
                "sample_count": n,
                "discovery_occurrences": disc["occurrences"],
                "holdout_occurrences": test["occurrences"],
                "occurrences": test["occurrences"],
            },
            "evaluation": {
                "protocol": "chronological 70% discovery / 30% untouched holdout; conditions causal (bars <= t only)",
                "out_of_sample_tested": True,
                "discovery_forward_return_mean": disc["mean_forward_return"],
                "holdout_forward_return_mean": test["mean_forward_return"],
                "holdout_hit_rate_positive": test["hit_rate_positive"],
                "unconditional_holdout_baseline": baseline,
                "performance_metrics": {
                    "holdout_mean_forward_return": test["mean_forward_return"],
                    "holdout_hit_rate_positive": test["hit_rate_positive"],
                },
                "limitations": limitations,
            },
            "status": status,
        })
    return patterns
