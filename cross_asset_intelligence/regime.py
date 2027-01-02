"""Cross-asset (market-wide) regime detector — explicit rule definitions.

Labels (computed from trailing market aggregates only):
- ``high_volatility``: median asset volatility at/above its trailing 80th pct
- ``low_volatility``: at/below trailing 20th pct and breadth near balanced
- ``broad_trending_up``: breadth (frac positive over trailing 48 bars) >= .65
  and equal-weighted 48-bar return > 0
- ``broad_trending_down``: breadth <= .35 and EW 48-bar return < 0
- ``mixed_divergent``: anything else

This is a *descriptive* rule system over synthetic aggregates. Evaluation
compares it against (a) persistence (previous label) and (b) a majority vote
of per-asset heuristic regimes mapped into the same label set. The majority
vote reference is itself heuristic — agreement metrics are reported with
that circularity caveat, never as predictive accuracy. The V1.2 Transformer
regime head is NOT reused (it collapsed to a single class; see
docs/V1.4_EVALUATION.md).
"""

from __future__ import annotations

import numpy as np

from cross_asset_intelligence.market import asset_regime_at, rolling_median_volatility

MARKET_REGIMES = (
    "broad_trending_up",
    "broad_trending_down",
    "high_volatility",
    "low_volatility",
    "mixed_divergent",
)

_ASSET_TO_MARKET = {
    "TRENDING_UP": "broad_trending_up",
    "TRENDING_DOWN": "broad_trending_down",
    "HIGH_VOLATILITY": "high_volatility",
    "LOW_VOLATILITY": "low_volatility",
    "MEAN_REVERTING": "mixed_divergent",
}


def classify_market(breadth48: float, ew_ret48: float, vol_percentile: float) -> str:
    """Pure rule classifier (explicit definitions, priority order fixed)."""
    if vol_percentile >= 0.80:
        return "high_volatility"
    if vol_percentile <= 0.20 and 0.35 <= breadth48 <= 0.65:
        return "low_volatility"
    if breadth48 >= 0.65 and ew_ret48 > 0:
        return "broad_trending_up"
    if breadth48 <= 0.35 and ew_ret48 < 0:
        return "broad_trending_down"
    return "mixed_divergent"


def market_context_at(matrix: np.ndarray, med_vol: np.ndarray, t: int, vol_window: int = 500) -> dict:
    """Context at aligned bar t (trailing data only)."""
    lo = max(0, t - 47)
    window = matrix[lo : t + 1]
    breadth = float((window > 0).mean()) if window.size else 0.5
    ew_ret48 = float(window.mean() * len(window)) if window.size else 0.0
    vol_hist = med_vol[max(0, t - vol_window) : t + 1]
    vol_hist = vol_hist[np.isfinite(vol_hist)]
    vol_now = float(med_vol[t]) if t < len(med_vol) and np.isfinite(med_vol[t]) else None
    vol_pct = float(np.mean(vol_hist <= vol_now)) if vol_now is not None and len(vol_hist) else 0.5
    return {"breadth48": breadth, "ew_ret48": ew_ret48, "vol_percentile": vol_pct,
            "median_volatility": vol_now}


def detect_market_regimes(
    timestamps: list[int], matrix: np.ndarray, assets: list[str],
    closes_by_asset: dict[str, np.ndarray], step: int = 6,
) -> list[dict]:
    """Regime timeline: one record per sampled bar with context + label."""
    med_vol = rolling_median_volatility(matrix)
    start = 500  # need trailing volatility history for percentiles
    out = []
    for t in range(start, matrix.shape[0], step):
        ctx = market_context_at(matrix, med_vol, t)
        label = classify_market(ctx["breadth48"], ctx["ew_ret48"], ctx["vol_percentile"])
        out.append({
            "ts": int(timestamps[t]),
            "bar_index": int(t),
            "regime": label,
            **ctx,
        })
    return out


def majority_vote_reference(
    matrix_rows: int, assets: list[str], closes_by_asset: dict[str, np.ndarray], indices: list[int],
) -> list[str]:
    """Majority vote of per-asset heuristic regimes mapped to market labels."""
    votes_out = []
    for t in indices:
        votes: dict[str, int] = {}
        for a in assets:
            closes = closes_by_asset[a]
            if t < len(closes):
                lab = _ASSET_TO_MARKET[asset_regime_at(closes, t)]
                votes[lab] = votes.get(lab, 0) + 1
        if not votes:
            votes_out.append("mixed_divergent")
            continue
        # Deterministic tie-break: highest votes, then MARKET_REGIMES order.
        best = max(sorted(votes.items(), key=lambda kv: (-kv[1], MARKET_REGIMES.index(kv[0]) if kv[0] in MARKET_REGIMES else 99)))
        votes_out.append(best[0])
    return votes_out


def evaluate_regimes(timeline: list[dict], reference: list[str]) -> dict:
    """Confusion matrix + per-class P/R/F1 vs majority-vote reference,
    persistence-baseline accuracy, and class distribution."""
    if not timeline or len(reference) != len(timeline):
        return {"status": "insufficient_data", "reason": "timeline/reference length mismatch or empty"}
    labels = list(MARKET_REGIMES)
    idx = {l: i for i, l in enumerate(labels)}
    cm = [[0] * len(labels) for _ in labels]
    for rec, ref in zip(timeline, reference):
        cm[idx[ref]][idx[rec["regime"]]] += 1
    per_class = {}
    f1s = []
    for i, lab in enumerate(labels):
        tp = cm[i][i]
        fp = sum(cm[r][i] for r in range(len(labels))) - tp
        fn = sum(cm[i]) - tp
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        f1s.append(f1)
        per_class[lab] = {"precision": precision, "recall": recall, "f1": f1,
                          "support": sum(cm[i])}
    total = sum(sum(r) for r in cm)
    accuracy = sum(cm[i][i] for i in range(len(labels))) / total if total else None
    seq = [r["regime"] for r in timeline]
    persistence_acc = (
        float(np.mean([seq[i] == seq[i - 1] for i in range(1, len(seq))])) if len(seq) > 1 else None
    )
    distribution = {lab: int(sum(cm[idx[lab]])) for lab in labels}
    return {
        "status": "ok",
        "labels": labels,
        "confusion_matrix_rows_reference_cols_predicted": cm,
        "per_class": per_class,
        "macro_f1": float(np.mean(f1s)) if f1s else None,
        "accuracy_vs_reference": accuracy,
        "persistence_baseline_accuracy": persistence_acc,
        "class_distribution": distribution,
        "observations": total,
        "limitations": [
            "Reference (majority vote of per-asset heuristic regimes) is itself a heuristic; agreement measures definitional overlap, not predictive skill.",
            "Labels are descriptive rules over trailing aggregates; no future prediction is claimed.",
            "Rule thresholds were fixed a priori (not tuned on the test segment).",
        ],
    }
