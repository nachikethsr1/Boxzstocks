"""Asset similarity engine: standardized measurable characteristics.

Features (from each asset's own calculated statistics): mean return, return
std, skewness, excess kurtosis, max drawdown, log average volume, 1-lag
autocorrelation, and the 5 regime-distribution fractions. Features are
z-standardized across the compared universe (constant features dropped and
reported), distance is Euclidean in standardized space, and
similarity = 1 / (1 + distance). Per-feature contributions explain each
pair's distance. Nothing is manually assigned.
"""

from __future__ import annotations

import math

import numpy as np

from asset_intelligence.historical_analyzer.analyzer import REGIME_CLASSES

SCALAR_FEATURES = (
    "mean_return",
    "return_std",
    "return_skewness",
    "return_kurtosis_excess",
    "max_drawdown",
    "log_average_volume",
    "autocorrelation_1lag",
)


def asset_feature_vector(stats_5m: dict) -> dict[str, float] | None:
    """Extract the similarity feature dict from a 5m statistics block."""
    if not stats_5m or stats_5m.get("sample_count", 0) < 30:
        return None
    feats: dict[str, float] = {}
    for key in ("mean_return", "return_std", "return_skewness", "return_kurtosis_excess", "max_drawdown"):
        v = stats_5m.get(key)
        if v is None or not np.isfinite(v):
            return None
        feats[key] = float(v)
    avg_vol = stats_5m.get("average_volume")
    if avg_vol is None or avg_vol <= 0:
        return None
    feats["log_average_volume"] = float(np.log(avg_vol))
    autocorr = stats_5m.get("momentum_statistics", {}).get("autocorrelation_1lag")
    if autocorr is None or not np.isfinite(autocorr):
        return None
    feats["autocorrelation_1lag"] = float(autocorr)
    regime_dist = stats_5m.get("regime_distribution", {})
    for cls in REGIME_CLASSES:
        frac = regime_dist.get(cls, {}).get("fraction")
        if frac is None:
            return None
        feats[f"regime_{cls}"] = float(frac)
    return feats


def standardize(feature_map: dict[str, dict[str, float]]) -> dict:
    """Z-standardize across assets; drop constant features (reported)."""
    assets = sorted(feature_map.keys())
    feature_names = sorted({k for v in feature_map.values() for k in v})
    dropped = []
    usable = []
    means: dict[str, float] = {}
    stds: dict[str, float] = {}
    for name in feature_names:
        vals = np.array([feature_map[a][name] for a in assets], dtype=np.float64)
        sd = float(vals.std())
        if sd == 0 or not np.isfinite(sd):
            dropped.append(name)
            continue
        usable.append(name)
        means[name] = float(vals.mean())
        stds[name] = sd
    matrix = np.array(
        [[(feature_map[a][name] - means[name]) / stds[name] for name in usable] for a in assets],
        dtype=np.float64,
    ) if usable and assets else np.zeros((len(assets), 0))
    return {
        "assets": assets,
        "features": usable,
        "dropped_constant_features": dropped,
        "means": means,
        "stds": stds,
        "matrix": matrix,
        "raw": {a: feature_map[a] for a in assets},
    }


def _pair_distance(std: dict, i: int, j: int) -> dict:
    a, b = std["assets"][i], std["assets"][j]
    diffs = std["matrix"][i] - std["matrix"][j]
    sq = diffs**2
    total = float(sq.sum())
    distance = math.sqrt(total)
    contributions = {}
    for idx, name in enumerate(std["features"]):
        contributions[name] = float(sq[idx] / total) if total > 0 else 0.0
    return {
        "pair": [a, b],
        "distance": distance,
        "similarity": 1.0 / (1.0 + distance),
        "feature_contributions": contributions,
        "largest_contributors": sorted(contributions.items(), key=lambda kv: -kv[1])[:3],
    }


def similarity_report(feature_map: dict[str, dict[str, float]]) -> dict:
    """Full pairwise similarity report for a universe of assets."""
    usable_assets = {a: v for a, v in feature_map.items() if v is not None}
    missing = [a for a, v in feature_map.items() if v is None]
    if len(usable_assets) < 2:
        return {"status": "insufficient_data",
                "reason": "fewer than 2 assets have complete feature vectors",
                "missing_assets": missing}
    std = standardize(usable_assets)
    if std["matrix"].shape[1] == 0:
        return {"status": "insufficient_data",
                "reason": "all features constant across the universe",
                "missing_assets": missing}
    pairs = []
    n = len(std["assets"])
    for i in range(n):
        for j in range(i + 1, n):
            pairs.append(_pair_distance(std, i, j))
    pairs_sorted = sorted(pairs, key=lambda p: -p["similarity"])
    return {
        "status": "ok",
        "assets": std["assets"],
        "missing_assets": missing,
        "features_used": std["features"],
        "dropped_constant_features": std["dropped_constant_features"],
        "feature_means": std["means"],
        "feature_stds": std["stds"],
        "pairs": pairs_sorted,
        "most_similar_pair": pairs_sorted[0] if pairs_sorted else None,
        "method": "z-standardized Euclidean distance over documented features; similarity = 1/(1+distance)",
    }


def neighbours(feature_map: dict[str, dict[str, float]], asset_id: str, k: int = 3) -> dict:
    report = similarity_report(feature_map)
    if report.get("status") != "ok":
        return {**report, "asset_id": asset_id}
    if asset_id not in report["assets"]:
        return {"status": "insufficient_data", "asset_id": asset_id,
                "reason": "asset has no complete feature vector in this universe"}
    mine = []
    for pair in report["pairs"]:
        if asset_id in pair["pair"]:
            other = pair["pair"][1] if pair["pair"][0] == asset_id else pair["pair"][0]
            mine.append({
                "asset_id": other,
                "similarity": pair["similarity"],
                "distance": pair["distance"],
                "largest_contributors": [{"feature": f, "share": s} for f, s in pair["largest_contributors"]],
                "feature_contributions": pair["feature_contributions"],
            })
    mine.sort(key=lambda m: -m["similarity"])
    return {
        "status": "ok",
        "asset_id": asset_id,
        "neighbours": mine[:k],
        "features_used": report["features_used"],
        "method": report["method"],
    }
