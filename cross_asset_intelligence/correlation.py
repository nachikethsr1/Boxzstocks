"""Correlation engine: Pearson + Spearman, pairwise, rolling, stability.

Every result reports the paired observation count and returns
``insufficient`` (null value) instead of a fabricated number when the data
cannot support it: fewer than 3 pairs, or a constant series (zero
variance), or a requested rolling window that cannot be filled.
"""

from __future__ import annotations

import numpy as np

MIN_PAIRS = 3
METHODS = ("pearson", "spearman")
ROLLING_WINDOWS = (20, 50, 100, 200)


def _rankdata_average(x: np.ndarray) -> np.ndarray:
    """Average ranks (ties averaged), 1-based. No scipy dependency."""
    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(len(x), dtype=np.float64)
    sorted_x = x[order]
    i = 0
    while i < len(x):
        j = i
        while j + 1 < len(x) and sorted_x[j + 1] == sorted_x[i]:
            j += 1
        avg_rank = (i + j) / 2.0 + 1.0
        ranks[order[i : j + 1]] = avg_rank
        i = j + 1
    return ranks


def pearson(x: np.ndarray, y: np.ndarray) -> float | None:
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    if len(x) < MIN_PAIRS or x.std() == 0 or y.std() == 0:
        return None
    value = float(np.corrcoef(x, y)[0, 1])
    return value if np.isfinite(value) else None


def spearman(x: np.ndarray, y: np.ndarray) -> float | None:
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    if len(x) < MIN_PAIRS or x.std() == 0 or y.std() == 0:
        return None
    return pearson(_rankdata_average(x), _rankdata_average(y))


def correlate(x: np.ndarray, y: np.ndarray, method: str = "pearson") -> dict:
    if method not in METHODS:
        raise ValueError(f"method must be one of {METHODS}, got {method!r}")
    mask = np.isfinite(x) & np.isfinite(y)
    n = int(mask.sum())
    if n < MIN_PAIRS:
        return {"value": None, "count": n, "status": "insufficient_data",
                "reason": f"only {n} paired observations (< {MIN_PAIRS})"}
    fn = pearson if method == "pearson" else spearman
    value = fn(x[mask], y[mask])
    if value is None:
        return {"value": None, "count": n, "status": "insufficient_data",
                "reason": "constant series (zero variance); correlation undefined"}
    return {"value": value, "count": n, "status": "ok", "reason": None}


def correlation_matrix(matrix: np.ndarray, assets: list[str], method: str = "pearson") -> dict:
    """Full matrix over an aligned return matrix (rows=observations)."""
    if method not in METHODS:
        raise ValueError(f"method must be one of {METHODS}, got {method!r}")
    n_assets = matrix.shape[1] if matrix.ndim == 2 else 0
    values: list[list[float | None]] = []
    counts: list[list[int]] = []
    statuses: list[list[str]] = []
    for i in range(n_assets):
        v_row, c_row, s_row = [], [], []
        for j in range(n_assets):
            if i == j:
                n = int(np.isfinite(matrix[:, i]).sum()) if n_assets else 0
                v_row.append(1.0 if n >= MIN_PAIRS else None)
                c_row.append(n)
                s_row.append("ok" if n >= MIN_PAIRS else "insufficient_data")
                continue
            res = correlate(matrix[:, i], matrix[:, j], method)
            v_row.append(res["value"])
            c_row.append(res["count"])
            s_row.append(res["status"])
        values.append(v_row)
        counts.append(c_row)
        statuses.append(s_row)
    return {
        "assets": assets,
        "method": method,
        "matrix": values,
        "counts": counts,
        "statuses": statuses,
        "observations": int(matrix.shape[0]) if matrix.ndim == 2 else 0,
    }


def rolling_correlation(
    timestamps: list[int], x: np.ndarray, y: np.ndarray,
    window: int = 50, method: str = "pearson", step: int = 1,
) -> dict:
    """Rolling correlation ending at each bar (windows use bars <= t only)."""
    if window < MIN_PAIRS:
        raise ValueError("window must be >= 3")
    points = []
    n = len(x)
    for end in range(window, n + 1, step):
        res = correlate(x[end - window : end], y[end - window : end], method)
        points.append({
            "ts": int(timestamps[end - 1]),
            "value": res["value"],
            "count": res["count"],
            "status": res["status"],
        })
    return {"window": int(window), "method": method, "step": int(step), "points": points,
            "insufficient_windows": sum(1 for p in points if p["status"] != "ok")}


def average_pairwise_correlation(matrix: np.ndarray, method: str = "pearson") -> dict:
    """Mean of unique off-diagonal correlations with counts."""
    m = correlation_matrix(matrix, list(range(matrix.shape[1])), method)
    vals = []
    for i in range(len(m["assets"])):
        for j in range(i + 1, len(m["assets"])):
            if m["matrix"][i][j] is not None:
                vals.append(m["matrix"][i][j])
    return {
        "average_correlation": float(np.mean(vals)) if vals else None,
        "pairs_used": len(vals),
        "pairs_total": len(m["assets"]) * (len(m["assets"]) - 1) // 2,
        "status": "ok" if vals else "insufficient_data",
    }


def correlation_stability(
    matrix: np.ndarray, assets: list[str], method: str = "pearson", n_chunks: int = 4
) -> dict:
    """Split the aligned history into chronological chunks; report how much
    each pairwise correlation moves between consecutive chunks."""
    if matrix.shape[0] < n_chunks * MIN_PAIRS:
        return {"status": "insufficient_data",
                "reason": f"only {matrix.shape[0]} aligned observations for {n_chunks} chunks"}
    chunks = np.array_split(matrix, n_chunks)
    chunk_mats = [correlation_matrix(c, assets, method) for c in chunks]
    pair_stats = []
    for i in range(len(assets)):
        for j in range(i + 1, len(assets)):
            series = [cm["matrix"][i][j] for cm in chunk_mats]
            usable = [v for v in series if v is not None]
            diffs = [abs(b - a) for a, b in zip(usable, usable[1:])] if len(usable) > 1 else []
            pair_stats.append({
                "pair": [assets[i], assets[j]],
                "chunk_values": series,
                "std_across_chunks": float(np.std(usable)) if len(usable) > 1 else None,
                "max_consecutive_abs_change": float(max(diffs)) if diffs else None,
            })
    all_diffs = [p["max_consecutive_abs_change"] for p in pair_stats if p["max_consecutive_abs_change"] is not None]
    return {
        "status": "ok",
        "method": method,
        "n_chunks": n_chunks,
        "chunk_observations": [int(c.shape[0]) for c in chunks],
        "pairs": pair_stats,
        "mean_max_abs_change": float(np.mean(all_diffs)) if all_diffs else None,
        "note": "Chronological chunks over the aligned sample; large changes mean the relationship is unstable over this history.",
    }
