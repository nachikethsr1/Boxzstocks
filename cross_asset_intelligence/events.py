"""Cross-asset event detector (descriptive detections, no probabilities).

Scans the aligned universe for:
- simultaneous_volatility: >= max(2, ceil(0.6·n)) assets with vol20 ratio
  > 2.2 at the same bar
- correlation_spike: average pairwise rolling correlation (50-bar) above
  its trailing mean + 2σ (strictly past values)
- broad_movement: |EW 12-bar return| > 2.5σ with breadth >= 0.8 / <= 0.2
- divergence: one asset's 48-bar return deviates from the EW mean by
  > 3σ of trailing deviations
- regime_cluster_change: >= 3 assets changed heuristic regime within 12 bars

Each event stores affected assets, supporting observations, the exact
threshold, evidence quality, explanation and limitations. Cooldowns per
category prevent duplicate floods; IDs are deterministic per
(dataset, category, bar) so re-runs are idempotent.
"""

from __future__ import annotations

import hashlib
import math

import numpy as np

from cross_asset_intelligence.correlation import average_pairwise_correlation
from cross_asset_intelligence.market import asset_regime_at

CATEGORIES = (
    "simultaneous_volatility",
    "correlation_spike",
    "broad_movement",
    "divergence",
    "regime_cluster_change",
)
STEP = 6
COOLDOWN_BARS = 240


def _event_id(dataset_hash: str, category: str, bar_index: int) -> str:
    digest = hashlib.sha256(f"{dataset_hash}:{category}:{bar_index}".encode()).hexdigest()
    return f"XEVENT_{digest[:12].upper()}"


def _vol_ratios(closes: np.ndarray) -> np.ndarray:
    """Rolling-20 vol / trailing-median(250) vol per bar (causal, bars <= t)."""
    n = len(closes)
    log_ret = np.concatenate([[0.0], np.diff(np.log(np.maximum(closes, 1e-12)))])
    vol20 = np.full(n, np.nan)
    w = 20
    if n >= w:
        cs = np.concatenate([[0.0], np.cumsum(log_ret)])
        cs2 = np.concatenate([[0.0], np.cumsum(log_ret**2)])
        means = (cs[w:] - cs[:-w]) / w
        var = (cs2[w:] - cs2[:-w]) / w - means**2
        vol20[w - 1 : w - 1 + len(var)] = np.sqrt(np.maximum(var, 0.0))
    ratio = np.full(n, np.nan)
    for t in range(n):
        hist = vol20[max(0, t - 250) : t]
        hist = hist[np.isfinite(hist)]
        if len(hist) >= 30 and np.isfinite(vol20[t]) and np.median(hist) > 0:
            ratio[t] = vol20[t] / float(np.median(hist))
    return ratio


def detect_cross_asset_events(
    timestamps: list[int],
    matrix: np.ndarray,
    assets: list[str],
    closes_by_asset: dict[str, np.ndarray],
    dataset_hash: str,
    timeframe: str = "5m",
    now_iso: str = "",
) -> list[dict]:
    n, n_assets = matrix.shape
    if n < 600 or n_assets < 2:
        return []
    vol_ratios = np.column_stack([_vol_ratios(closes_by_asset[a]) for a in assets])
    ew = matrix.mean(axis=1)
    # EW trailing returns:
    ew_ret12 = np.full(n, np.nan)
    cum = np.concatenate([[0.0], np.cumsum(ew)])
    for t in range(12, n):
        ew_ret12[t] = cum[t + 1] - cum[t + 1 - 12]
    breadth12 = np.full(n, np.nan)
    for t in range(12, n):
        breadth12[t] = float((matrix[t - 11 : t + 1].sum(axis=0) > 0).mean())
    # Asset 48-bar returns and deviations
    ret48 = np.full((n, n_assets), np.nan)
    for t in range(48, n):
        ret48[t] = matrix[t - 47 : t + 1].sum(axis=0)
    with np.errstate(all="ignore"):
        ew48 = np.array([np.nanmean(row) if np.isfinite(row).any() else np.nan for row in ret48])
    dev48 = ret48 - ew48[:, None]

    events: list[dict] = []
    last_bar: dict[str, int] = {}
    vol_threshold_count = max(2, math.ceil(0.6 * n_assets))
    regime_history: dict[str, list[tuple[int, str]]] = {a: [] for a in assets}
    avg_corr_history: list[tuple[int, float]] = []

    def emit(category, t, affected, evidence, threshold, explanation, quality):
        if t - last_bar.get(category, -10**9) < COOLDOWN_BARS:
            return
        last_bar[category] = t
        events.append({
            "event_id": _event_id(dataset_hash, category, t),
            "category": category,
            "detected_at": int(timestamps[t]),
            "bar_index": int(t),
            "affected_assets": affected,
            "evidence": evidence,
            "threshold": threshold,
            "evidence_quality": quality,
            "explanation": explanation,
            "limitations": [
                "Descriptive detection on synthetic data; no probability is attached.",
                "Thresholds fixed a priori; overlapping windows mean neighbouring detections are correlated.",
            ],
            "dataset_hash": dataset_hash,
            "timeframe": timeframe,
            "created_at": now_iso,
        })

    for t in range(300, n, STEP):
        # simultaneous volatility
        hot = [assets[i] for i in range(n_assets) if np.isfinite(vol_ratios[t, i]) and vol_ratios[t, i] > 2.2]
        if len(hot) >= vol_threshold_count:
            emit("simultaneous_volatility", t, hot,
                 [{"asset": a, "vol_ratio": float(vol_ratios[t, assets.index(a)])} for a in hot],
                 f">= {vol_threshold_count} of {n_assets} assets with 20-bar vol ratio > 2.2 at the same bar",
                 f"{len(hot)} assets simultaneously show unusually high volatility versus their own trailing history.",
                 f"aligned_observations={n}; assets_with_data={n_assets}")
        # broad movement
        if np.isfinite(ew_ret12[t]) and t >= 260:
            trail = ew_ret12[max(0, t - 250) : t]
            trail = trail[np.isfinite(trail)]
            if len(trail) >= 50 and trail.std() > 0:
                z = ew_ret12[t] / trail.std()
                if abs(z) > 2.5 and (breadth12[t] >= 0.8 or breadth12[t] <= 0.2):
                    emit("broad_movement", t, list(assets),
                         [{"ew_return_12bar": float(ew_ret12[t]), "z": float(z), "breadth_12bar": float(breadth12[t])}],
                         "|EW 12-bar return| > 2.5 trailing σ and breadth >= 0.8 or <= 0.2",
                         f"Broad {'positive' if ew_ret12[t] > 0 else 'negative'} movement across the synthetic universe (z={z:.2f}).",
                         f"aligned_observations={n}; assets_with_data={n_assets}")
        # divergence
        if t >= 300:
            devs = dev48[t]
            if np.isfinite(devs).all():
                worst = int(np.argmax(np.abs(devs)))
                hist = dev48[max(0, t - 500) : t, worst]
                hist = hist[np.isfinite(hist)]
                if len(hist) >= 100 and hist.std() > 0 and abs(devs[worst]) > 3.0 * hist.std():
                    emit("divergence", t, [assets[worst]],
                         [{"asset": assets[worst], "deviation_48bar": float(devs[worst]),
                           "trailing_dev_sigma": float(hist.std())}],
                         "single-asset 48-bar deviation from EW mean > 3× trailing σ",
                         f"{assets[worst]} diverged from the equal-weighted universe over 48 bars.",
                         f"aligned_observations={n}; assets_with_data={n_assets}")
        # correlation spike (checked every STEP bars)
        if t >= 200 and t % (STEP * 4) == 0:
            res = average_pairwise_correlation(matrix[t - 49 : t + 1], "pearson")
            if res["average_correlation"] is not None:
                past = [v for _, v in avg_corr_history[-40:]]
                avg_corr_history.append((t, float(res["average_correlation"])))
                if len(past) >= 20:
                    mu, sd = float(np.mean(past)), float(np.std(past))
                    if sd > 0 and res["average_correlation"] > mu + 2 * sd:
                        emit("correlation_spike", t, list(assets),
                             [{"avg_correlation_50bar": float(res["average_correlation"]),
                               "trailing_mean": mu, "trailing_std": sd, "pairs_used": res["pairs_used"]}],
                             "avg pairwise correlation (50-bar) > trailing mean + 2σ (past values only)",
                             "Average pairwise correlation spiked versus its own trailing distribution.",
                             f"aligned_observations={n}; pairs_used={res['pairs_used']}")
        # regime cluster change
        changed_recent = []
        for ai, a in enumerate(assets):
            closes = closes_by_asset[a]
            if t < len(closes):
                lab = asset_regime_at(closes, t)
                hist = regime_history[a]
                if hist and hist[-1][1] != lab and t - hist[-1][0] <= 12:
                    changed_recent.append(a)
                hist.append((t, lab))
        unique_changed = sorted(set(changed_recent))
        if len(unique_changed) >= 3:
            emit("regime_cluster_change", t, unique_changed,
                 [{"asset": a, "current_regime": regime_history[a][-1][1]} for a in unique_changed],
                 ">= 3 assets changed heuristic regime within 12 bars",
                 f"{len(unique_changed)} assets changed (heuristic) regime within a short window.",
                 f"aligned_observations={n}; assets_with_data={n_assets}")
    return events
