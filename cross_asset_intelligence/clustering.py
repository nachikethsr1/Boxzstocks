"""Asset clustering: deterministic Ward hierarchical agglomeration.

Implemented directly (no scipy/sklearn dependency): repeatedly merge the
pair of clusters whose union increases within-cluster sum of squares least
(Ward criterion), tie-breaking deterministically by cluster member order.
Features are the z-standardized similarity features. Quality is reported
with per-asset and mean silhouette scores. Stability is measured by
re-clustering features recomputed from chronological dataset halves and
comparing pairwise co-membership agreement. Clusters are statistical
groupings of these synthetic assets — not real-world sectors.
"""

from __future__ import annotations

import itertools

import numpy as np

from cross_asset_intelligence.similarity import standardize


def _ward_merge_cost(points: np.ndarray, members_a: list[int], members_b: list[int]) -> float:
    ca = points[members_a].mean(axis=0)
    cb = points[members_b].mean(axis=0)
    na, nb = len(members_a), len(members_b)
    return float((na * nb) / (na + nb) * np.sum((ca - cb) ** 2))


def ward_clustering(points: np.ndarray, assets: list[str]) -> dict:
    """Full merge history (for dendrograms) down to a single cluster."""
    clusters: list[list[int]] = [[i] for i in range(len(assets))]
    merges = []
    next_id = len(assets)
    # Track cluster labels for merge records.
    labels: dict[int, list[int]] = {i: [i] for i in range(len(assets))}
    active = list(range(len(assets)))
    step = 0
    while len(active) > 1:
        best = None
        for x, y in itertools.combinations(sorted(active), 2):
            cost = _ward_merge_cost(points, labels[x], labels[y])
            key = (cost, x, y)
            if best is None or key < best[0]:
                best = (key, x, y, cost)
        _, x, y, cost = best
        new_members = labels[x] + labels[y]
        merges.append({
            "step": step,
            "new_cluster_id": next_id,
            "merged": [x, y],
            "members": [assets[m] for m in sorted(new_members)],
            "height": float(np.sqrt(max(cost, 0.0))),
            "ward_cost": float(cost),
        })
        labels[next_id] = new_members
        active = [c for c in active if c not in (x, y)] + [next_id]
        next_id += 1
        step += 1
    return {"merges": merges, "assets": assets}


def cut_clusters(merges: list[dict], n_assets: int, k: int) -> list[list[int]]:
    """Apply merges until ``k`` clusters remain; return member-index groups."""
    if k < 1 or k > n_assets:
        raise ValueError(f"k must be in [1, {n_assets}]")
    clusters: dict[int, list[int]] = {i: [i] for i in range(n_assets)}
    remaining = n_assets
    for merge in merges:
        if remaining <= k:
            break
        a, b = merge["merged"]
        clusters[merge["new_cluster_id"]] = clusters.pop(a) + clusters.pop(b)
        remaining -= 1
    groups = [sorted(m) for m in clusters.values()]
    groups.sort(key=lambda g: g[0])
    return groups


def silhouette(points: np.ndarray, groups: list[list[int]], assets: list[str]) -> dict:
    """Per-asset silhouette (Euclidean in standardized feature space)."""
    n = len(assets)
    if len(groups) < 2:
        return {"mean_silhouette": None, "per_asset": {},
                "note": "silhouette needs at least 2 clusters"}
    owner = {}
    for gi, g in enumerate(groups):
        for m in g:
            owner[m] = gi

    def dist(i: int, j: int) -> float:
        return float(np.linalg.norm(points[i] - points[j]))

    per_asset = {}
    values = []
    for i in range(n):
        own = [m for m in groups[owner[i]] if m != i]
        if not own:
            per_asset[assets[i]] = None
            continue
        a = float(np.mean([dist(i, m) for m in own]))
        b = min(
            float(np.mean([dist(i, m) for m in g]))
            for gi, g in enumerate(groups) if gi != owner[i]
        )
        s = (b - a) / max(a, b) if max(a, b) > 0 else 0.0
        per_asset[assets[i]] = float(s)
        values.append(s)
    return {
        "mean_silhouette": float(np.mean(values)) if values else None,
        "per_asset": per_asset,
        "interpretation": "near 1 = tight/well-separated; near 0 = overlapping; negative = possibly misassigned (descriptive, 5-asset caveat applies)",
    }


def cluster_report(feature_map: dict[str, dict[str, float]], k: int = 2) -> dict:
    usable = {a: v for a, v in feature_map.items() if v is not None}
    missing = [a for a, v in feature_map.items() if v is None]
    if len(usable) < 2:
        return {"status": "insufficient_data", "reason": "fewer than 2 assets with complete features",
                "missing_assets": missing}
    if k > len(usable):
        return {"status": "insufficient_data", "reason": f"k={k} exceeds asset count {len(usable)}",
                "missing_assets": missing}
    std = standardize(usable)
    if std["matrix"].shape[1] == 0:
        return {"status": "insufficient_data", "reason": "no usable (non-constant) features",
                "missing_assets": missing}
    assets = std["assets"]
    points = std["matrix"]
    ward = ward_clustering(points, assets)
    groups = cut_clusters(ward["merges"], len(assets), k)
    sil = silhouette(points, groups, assets)
    clusters_out = []
    for ci, group in enumerate(groups, start=1):
        member_names = [assets[m] for m in group]
        centroid = points[group].mean(axis=0) if group else np.zeros(points.shape[1])
        characteristics = {}
        for fi, fname in enumerate(std["features"]):
            raw_vals = [std["raw"][a][fname] for a in member_names]
            characteristics[fname] = {
                "cluster_mean_raw": float(np.mean(raw_vals)),
                "centroid_z": float(centroid[fi]),
            }
        clusters_out.append({
            "cluster_id": f"C{ci}",
            "members": member_names,
            "size": len(group),
            "characteristics": characteristics,
        })
    return {
        "status": "ok",
        "algorithm": "Ward hierarchical agglomerative clustering on z-standardized features (deterministic tie-breaking)",
        "k": k,
        "assets": assets,
        "missing_assets": missing,
        "features_used": std["features"],
        "clusters": clusters_out,
        "quality": sil,
        "dendrogram_merges": ward["merges"],
        "note": "Clusters describe similarity in these calculated synthetic-data features; they are not real-world sectors.",
    }


def co_membership_agreement(groups_a: list[list[str]], groups_b: list[list[str]], assets: list[str]) -> float | None:
    """Fraction of asset pairs whose same/different-cluster status agrees."""
    def owner_map(groups):
        out = {}
        for gi, g in enumerate(groups):
            for a in g:
                out[a] = gi
        return out
    oa, ob = owner_map(groups_a), owner_map(groups_b)
    pairs = list(itertools.combinations(sorted(assets), 2))
    if not pairs:
        return None
    agree = 0
    for x, y in pairs:
        if (oa.get(x) == oa.get(y)) == (ob.get(x) == ob.get(y)):
            agree += 1
    return agree / len(pairs)
