"""Benchmarks for the V1.4 cross-asset engine on the real stored universe.

Reports measured wall-clock for: correlation matrix, rolling correlation,
similarity ranking, clustering, market overview. Run again after changes to
compare. Numbers are printed, never hard-coded into docs without re-running.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _timed(label, fn):
    started = time.perf_counter()
    result = fn()
    elapsed = time.perf_counter() - started
    print(f"{label}: {elapsed:.3f}s", flush=True)
    return elapsed, result


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark cross-asset engine")
    parser.add_argument("--db", default="data/store/market.db")
    args = parser.parse_args()

    from cross_asset_intelligence.clustering import cluster_report
    from cross_asset_intelligence.correlation import correlation_matrix, rolling_correlation
    from cross_asset_intelligence.market import compute_market_series
    from cross_asset_intelligence.service import CrossAssetService

    service = CrossAssetService(db_path=args.db)
    data = service.load_universe("5m")
    matrix = data["aligned"]["matrix"]
    assets = data["assets"]
    timestamps = data["aligned"]["timestamps"]
    print(f"universe: {assets} aligned_observations={matrix.shape[0]}", flush=True)

    results = {}
    elapsed, mat = _timed("correlation_matrix (pearson, full aligned)",
                          lambda: correlation_matrix(matrix, assets, "pearson"))
    results["correlation_matrix_s"] = elapsed
    elapsed, _ = _timed("correlation_matrix (spearman, full aligned)",
                        lambda: correlation_matrix(matrix, assets, "spearman"))
    results["correlation_matrix_spearman_s"] = elapsed
    a, b = assets[0], assets[1]
    from cross_asset_intelligence.alignment import pairwise_series
    series = pairwise_series(data["candles_by_asset"], a, b, "5m")
    elapsed, roll = _timed("rolling_correlation (window=50, step=6)",
                           lambda: rolling_correlation(series["timestamps"], series["x"], series["y"],
                                                       window=50, method="pearson", step=6))
    results["rolling_correlation_s"] = elapsed
    results["rolling_points"] = len(roll["points"])
    feature_map = service._feature_map(data)
    elapsed, _ = _timed("similarity_report (all pairs)",
                        lambda: __import__("cross_asset_intelligence.similarity", fromlist=["x"]).similarity_report(feature_map))
    results["similarity_s"] = elapsed
    elapsed, _ = _timed("cluster_report (Ward k=2 + silhouette)",
                        lambda: cluster_report(feature_map, k=2))
    results["clustering_s"] = elapsed
    elapsed, overview = _timed("market_overview (series + rolling avg corr)",
                               lambda: compute_market_series(timestamps, matrix, assets,
                                                             data["closes_by_asset_aligned"]))
    results["market_overview_s"] = elapsed
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
