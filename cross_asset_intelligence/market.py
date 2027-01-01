"""Market-wide intelligence over the aligned return matrix.

Aggregates (documented assumptions):
- Equal-weighted mean return across assets with an aligned observation at t.
- Dispersion = cross-sectional std of returns at t.
- Breadth = fraction of assets with positive return at t.
- Median volatility = median across assets of trailing-48-bar return std.
- Average pairwise correlation = mean upper-triangular Pearson correlation
  over a trailing window.
- Per-asset regimes use the documented synthetic heuristic (V1.2 thresholds)
  on trailing data only.
Aggregate measurements are never presented as individual-asset ones.
"""

from __future__ import annotations

import numpy as np

from asset_intelligence.historical_analyzer.analyzer import REGIME_CLASSES, regime_label
from cross_asset_intelligence.correlation import average_pairwise_correlation

VOL_WINDOW = 48
CORR_WINDOW = 100


def rolling_median_volatility(matrix: np.ndarray, window: int = VOL_WINDOW) -> np.ndarray:
    n = matrix.shape[0]
    out = np.full(n, np.nan)
    if n < window:
        return out
    # Per-asset rolling std via cumulative sums.
    cs = np.vstack([np.zeros((1, matrix.shape[1])), np.cumsum(matrix, axis=0)])
    cs2 = np.vstack([np.zeros((1, matrix.shape[1])), np.cumsum(matrix**2, axis=0)])
    means = (cs[window:] - cs[:-window]) / window
    var = (cs2[window:] - cs2[:-window]) / window - means**2
    stds = np.sqrt(np.maximum(var, 0.0))
    out[window - 1 :] = np.median(stds, axis=1)
    return out


def asset_regime_at(closes: np.ndarray, t: int) -> str:
    """Documented heuristic label at bar t (trailing data only)."""
    if t < 21:
        return REGIME_CLASSES[2]
    ret20 = float(np.log(closes[t] / closes[t - 20]))
    trail = np.diff(np.log(closes[max(0, t - 20) : t + 1]))
    vol = float(trail.std()) * 5.0 if len(trail) else 0.0
    return REGIME_CLASSES[regime_label(ret20, vol)]


def compute_market_series(
    timestamps: list[int],
    matrix: np.ndarray,
    assets: list[str],
    closes_by_asset: dict[str, np.ndarray],
    corr_window: int = CORR_WINDOW,
    step: int = 6,
) -> dict:
    """Market-wide time series (sampled every ``step`` bars for correlation)."""
    n = matrix.shape[0]
    ew_return = matrix.mean(axis=1) if n else np.array([])
    dispersion = matrix.std(axis=1) if n else np.array([])
    pct_positive = (matrix > 0).mean(axis=1) if n else np.array([])
    med_vol = rolling_median_volatility(matrix)
    ew_cumulative = np.cumsum(ew_return) * 100.0 if n else np.array([])

    corr_points = []
    for end in range(corr_window, n + 1, step):
        res = average_pairwise_correlation(matrix[end - corr_window : end], "pearson")
        corr_points.append({
            "ts": int(timestamps[end - 1]),
            "average_correlation": res["average_correlation"],
            "pairs_used": res["pairs_used"],
        })

    # Regime distribution over sampled bars (last close-aligned index per asset).
    regime_counts: dict[str, int] = {c: 0 for c in REGIME_CLASSES}
    sampled = 0
    for t in range(21, n, 12):
        sampled += 1
        for a in assets:
            closes = closes_by_asset[a]
            # Map aligned-return index t to that asset's close index by
            # finding the close at the aligned timestamp via caller-provided
            # closes aligned to the same timestamps (closes_by_asset values
            # are full close series; index by position of ts is handled in
            # service layer by passing aligned closes). Here closes arrays
            # are assumed aligned row-for-row with matrix timestamps.
            if t < len(closes):
                regime_counts[asset_regime_at(closes, t)] += 1
    total_labels = sum(regime_counts.values())

    def _series(arr: np.ndarray, stride: int = 12) -> list[dict]:
        return [
            {"ts": int(timestamps[i]), "value": float(arr[i])}
            for i in range(0, n, stride) if np.isfinite(arr[i])
        ]

    return {
        "assets": assets,
        "observations": n,
        "start_ts": int(timestamps[0]) if timestamps else None,
        "end_ts": int(timestamps[-1]) if timestamps else None,
        "equal_weighted_return": _series(ew_return),
        "equal_weighted_cumulative_percent": _series(ew_cumulative),
        "cross_sectional_dispersion": _series(dispersion),
        "percent_positive": _series(pct_positive.astype(float)),
        "median_volatility": _series(med_vol),
        "average_pairwise_correlation": corr_points,
        "regime_distribution": {
            cls: {"count": regime_counts[cls],
                  "fraction": (regime_counts[cls] / total_labels) if total_labels else None}
            for cls in REGIME_CLASSES
        },
        "assumptions": (
            "Equal-weighted aggregates over assets with aligned strict-grid returns; "
            "missing observations are excluded (never zero-filled); per-asset regimes "
            "use the documented synthetic heuristic on trailing data only."
        ),
    }


def market_summary(series: dict, matrix: np.ndarray) -> dict:
    """Headline cards from the market series + aligned matrix."""
    def last_value(key):
        pts = series.get(key) or []
        return pts[-1]["value"] if pts else None

    def mean_value(key):
        pts = [p["value"] for p in (series.get(key) or [])]
        return float(np.mean(pts)) if pts else None

    vol_pts = [p["value"] for p in series.get("median_volatility", [])]
    latest_vol = vol_pts[-1] if vol_pts else None
    vol_percentile = None
    if vol_pts and latest_vol is not None:
        vol_percentile = float(np.mean([v <= latest_vol for v in vol_pts]))
    return {
        "assets": series["assets"],
        "observations": series["observations"],
        "latest_equal_weighted_return_percent": (
            last_value("equal_weighted_return") * 100.0 if last_value("equal_weighted_return") is not None else None
        ),
        "mean_equal_weighted_return_percent": (
            mean_value("equal_weighted_return") * 100.0 if mean_value("equal_weighted_return") is not None else None
        ),
        "latest_percent_positive": last_value("percent_positive"),
        "mean_percent_positive": mean_value("percent_positive"),
        "latest_dispersion_percent": (
            last_value("cross_sectional_dispersion") * 100.0 if last_value("cross_sectional_dispersion") is not None else None
        ),
        "median_volatility_latest": latest_vol,
        "median_volatility_trailing_percentile": vol_percentile,
        "average_correlation_latest": (
            series["average_pairwise_correlation"][-1]["average_correlation"]
            if series.get("average_pairwise_correlation") else None
        ),
        "average_correlation_mean": (
            float(np.mean([p["average_correlation"] for p in series["average_pairwise_correlation"]
                           if p["average_correlation"] is not None]))
            if series.get("average_pairwise_correlation") else None
        ),
        "regime_distribution": series.get("regime_distribution"),
        "data_origin": "synthetic",
        "quality": "simulated",
    }
