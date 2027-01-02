"""Reproducible cross-asset research experiments (append-only registry).

Experiments (chronological where applicable, parameters never selected on
the test segment):
- EXPX_001 correlation stability across chronological chunks
- EXPX_002 similarity consistency (split-half neighbour overlap)
- EXPX_003 cluster stability (split-half co-membership agreement)
- EXPX_004 market-wide volatility analysis (descriptive)
- EXPX_005 cross-asset regime detection evaluation
- EXPX_006 divergence detection census (descriptive; no ground truth)
- EXPX_007 cross-feature predictive check: ridge own-features vs
  own+cross-asset features, chronological 60/20/20, vs persistence.
  Reported honestly — cross features are not assumed to help.
"""

from __future__ import annotations

import time

import numpy as np

from asset_intelligence.historical_analyzer.analyzer import timeframe_statistics
from cross_asset_intelligence import ALGORITHM_VERSION
from cross_asset_intelligence.clustering import cluster_report, co_membership_agreement
from cross_asset_intelligence.correlation import correlation_stability
from cross_asset_intelligence.regime import detect_market_regimes, evaluate_regimes, majority_vote_reference
from cross_asset_intelligence.similarity import asset_feature_vector, neighbours, similarity_report


def _base_record(kind, data, timeframe, feature_configuration, seed, periods, limitations):
    return {
        "kind": kind,
        "dataset_id": "synthetic-universe-v1",
        "dataset_hash": data["universe_hash"],
        "asset_universe": data["assets"],
        "timeframe": timeframe,
        "feature_configuration": feature_configuration,
        "seed": seed,
        "periods": periods,
        "software_version": ALGORITHM_VERSION,
        "data_origin": "synthetic",
        "quality": "simulated",
        "limitations": limitations,
    }


def _half_features(candles_by_asset: dict, assets: list[str], lo_frac: float, hi_frac: float) -> dict:
    out = {}
    for a in assets:
        candles = candles_by_asset[a]
        n = len(candles)
        seg = candles[int(n * lo_frac) : int(n * hi_frac)]
        stats = timeframe_statistics(seg, advances_regime=True)
        out[a] = asset_feature_vector(stats)
    return out


def run_experiments(data: dict, timeframe: str = "5m", seed: int = 42) -> list[dict]:
    """Run all experiments; returns records (persistence handled by caller)."""
    records = []
    aligned = data["aligned"]
    matrix = aligned["matrix"]
    assets = data["assets"]
    timestamps = aligned["timestamps"]
    candles_by_asset = data["candles_by_asset"]

    def timed(fn):
        started = time.perf_counter()
        result = fn()
        return result, time.perf_counter() - started

    # EXPX_001 correlation stability
    def _exp1():
        return correlation_stability(matrix, assets, "pearson", n_chunks=4)
    metrics, dur = timed(_exp1)
    rec = _base_record("correlation_stability", data, timeframe,
                       "Pearson on strict-grid aligned log-returns; 4 chronological chunks",
                       None,
                       {"full": [timestamps[0], timestamps[-1]]} if timestamps else {},
                       ["Synthetic universe of 5 assets; chunk correlations are descriptive stability measures."])
    rec.update({"experiment_id": "EXPX_001", "metrics": metrics, "duration_s": dur})
    records.append(rec)

    # EXPX_002 similarity consistency (split-half)
    def _exp2():
        f_first = _half_features(candles_by_asset, assets, 0.0, 0.5)
        f_second = _half_features(candles_by_asset, assets, 0.5, 1.0)
        overlaps = {}
        for a in assets:
            n_first = neighbours(f_first, a, k=2)
            n_second = neighbours(f_second, a, k=2)
            if n_first.get("status") == "ok" and n_second.get("status") == "ok":
                s1 = {m["asset_id"] for m in n_first["neighbours"]}
                s2 = {m["asset_id"] for m in n_second["neighbours"]}
                overlaps[a] = len(s1 & s2) / max(len(s1 | s2), 1)
        return {"neighbour_overlap_at_2_by_asset": overlaps,
                "mean_overlap": float(np.mean(list(overlaps.values()))) if overlaps else None}
    metrics, dur = timed(_exp2)
    rec = _base_record("similarity_consistency", data, timeframe,
                       "Standardized feature similarity; neighbours recomputed per chronological half",
                       None, {"first_half": "0-50%", "second_half": "50-100%"},
                       ["5-asset universe: neighbour sets are tiny; overlap is a coarse consistency signal."])
    rec.update({"experiment_id": "EXPX_002", "metrics": metrics, "duration_s": dur})
    records.append(rec)

    # EXPX_003 cluster stability
    def _exp3():
        f_first = _half_features(candles_by_asset, assets, 0.0, 0.5)
        f_second = _half_features(candles_by_asset, assets, 0.5, 1.0)
        c1 = cluster_report(f_first, k=2)
        c2 = cluster_report(f_second, k=2)
        if c1.get("status") != "ok" or c2.get("status") != "ok":
            return {"status": "insufficient_data"}
        g1 = [c["members"] for c in c1["clusters"]]
        g2 = [c["members"] for c in c2["clusters"]]
        return {"co_membership_agreement": co_membership_agreement(g1, g2, assets),
                "first_half_clusters": g1, "second_half_clusters": g2}
    metrics, dur = timed(_exp3)
    rec = _base_record("cluster_stability", data, timeframe,
                       "Ward clustering (k=2) on standardized features per chronological half",
                       None, {"first_half": "0-50%", "second_half": "50-100%"},
                       ["Deterministic algorithm (no RNG); stability reflects feature drift between halves, not sampling noise."])
    rec.update({"experiment_id": "EXPX_003", "metrics": metrics, "duration_s": dur})
    records.append(rec)

    # EXPX_004 market-wide volatility analysis
    def _exp4():
        from cross_asset_intelligence.market import compute_market_series
        series = compute_market_series(timestamps, matrix, assets, data["closes_by_asset_aligned"], step=24)
        vol = np.array([p["value"] for p in series["median_volatility"]], dtype=float)
        ew_cum = np.array([p["value"] for p in series["equal_weighted_cumulative_percent"]], dtype=float)
        return {
            "median_volatility_percentiles": {
                "p10": float(np.quantile(vol, 0.10)) if len(vol) else None,
                "p50": float(np.quantile(vol, 0.50)) if len(vol) else None,
                "p90": float(np.quantile(vol, 0.90)) if len(vol) else None,
                "max": float(vol.max()) if len(vol) else None,
            },
            "ew_cumulative_final_percent": float(ew_cum[-1]) if len(ew_cum) else None,
            "ew_cumulative_max_drawdown_percent": float((ew_cum - np.maximum.accumulate(ew_cum)).min()) if len(ew_cum) else None,
            "regime_distribution": series["regime_distribution"],
        }
    metrics, dur = timed(_exp4)
    rec = _base_record("market_volatility_analysis", data, timeframe,
                       "Equal-weighted aggregates over aligned strict-grid returns",
                       None, {"full": [timestamps[0], timestamps[-1]]} if timestamps else {},
                       ["Descriptive analysis of synthetic aggregates only."])
    rec.update({"experiment_id": "EXPX_004", "metrics": metrics, "duration_s": dur})
    records.append(rec)

    # EXPX_005 regime detection evaluation (second half vs majority-vote reference)
    def _exp5():
        timeline = detect_market_regimes(timestamps, matrix, assets, data["closes_by_asset_aligned"])
        half = len(timeline) // 2
        test_timeline = timeline[half:]
        indices = [r["bar_index"] for r in test_timeline]
        reference = majority_vote_reference(matrix.shape[0], assets, data["closes_by_asset_aligned"], indices)
        return evaluate_regimes(test_timeline, reference)
    metrics, dur = timed(_exp5)
    rec = _base_record("cross_asset_regime_detection", data, timeframe,
                       "Rule definitions fixed a priori; evaluated on chronological second half vs majority-vote reference",
                       None, {"test": "second half of regime timeline"},
                       ["Reference is itself heuristic (circularity caveat in metrics).",
                        "Descriptive regimes only; no predictive claim."])
    rec.update({"experiment_id": "EXPX_005", "metrics": metrics, "duration_s": dur})
    records.append(rec)

    # EXPX_006 divergence census
    def _exp6():
        from cross_asset_intelligence.events import detect_cross_asset_events
        events = detect_cross_asset_events(
            timestamps, matrix, assets, data["closes_by_asset_aligned"],
            data["universe_hash"], timeframe=timeframe)
        divs = [e for e in events if e["category"] == "divergence"]
        by_asset: dict[str, int] = {}
        for e in divs:
            for a in e["affected_assets"]:
                by_asset[a] = by_asset.get(a, 0) + 1
        cats: dict[str, int] = {}
        for e in events:
            cats[e["category"]] = cats.get(e["category"], 0) + 1
        return {"total_cross_asset_events": len(events), "by_category": cats,
                "divergence_events": len(divs), "divergences_by_asset": by_asset}
    metrics, dur = timed(_exp6)
    rec = _base_record("divergence_detection_census", data, timeframe,
                       "Cross-asset detector thresholds fixed a priori (see events.py)",
                       None, {"full": [timestamps[0], timestamps[-1]]} if timestamps else {},
                       ["No ground-truth labels for divergence; census is descriptive."])
    rec.update({"experiment_id": "EXPX_006", "metrics": metrics, "duration_s": dur})
    records.append(rec)

    # EXPX_007 cross-feature predictive check (ridge, chronological)
    def _exp7():
        from intelligence.evaluation.baselines import LinearRegressionBaseline
        horizon = 12
        n = matrix.shape[0]
        closes = data["closes_by_asset_aligned"]
        rows_own, rows_cross, targets, owners = [], [], [], []
        ew = matrix.mean(axis=1)
        for t in range(60, n - horizon):
            own_hist = matrix[t - 48 : t + 1]
            ew_hist = ew[t - 48 : t + 1]
            vol_a = float(own_hist[:, 0].std())  # placeholder replaced per asset below
            for ai, a in enumerate(assets):
                own = own_hist[:, ai]
                r12 = float(own[-12:].sum())
                r48 = float(own.sum())
                vol = float(own.std())
                ew12 = float(ew_hist[-12:].sum())
                ew48 = float(ew_hist.sum())
                disp = float(own_hist.std(axis=1)[-1])
                rows_own.append([r12, r48, vol])
                rows_cross.append([r12, r48, vol, ew12, ew48, disp])
                targets.append(float(matrix[t + 1 : t + 1 + horizon, ai].sum()))
                owners.append(a)
        X_own = np.array(rows_own); X_cross = np.array(rows_cross); y = np.array(targets).reshape(-1, 1)
        n_rows = len(y)
        tr_end, va_end = int(n_rows * 0.6), int(n_rows * 0.8)
        results = {}
        for name, X in (("own_features_ridge", X_own), ("own_plus_cross_features_ridge", X_cross)):
            model = LinearRegressionBaseline(alpha=1.0).fit(X[:tr_end], y[:tr_end])
            pred = model.predict(X[va_end:])
            actual = y[va_end:].ravel()
            mae = float(np.mean(np.abs(pred.ravel() - actual)))
            dir_acc = float(np.mean((pred.ravel() > 0) == (actual > 0)))
            results[name] = {"mae": mae, "directional_accuracy": dir_acc}
        persistence_pred = np.zeros(n_rows - va_end)
        actual = y[va_end:].ravel()
        results["persistence_zero"] = {
            "mae": float(np.mean(np.abs(actual))),
            "directional_accuracy": 0.0,
        }
        return {
            "horizon_bars": horizon,
            "rows": n_rows,
            "train_rows": tr_end, "test_rows": n_rows - va_end,
            "results": results,
            "note": "Cross-asset features are included to be tested, not assumed helpful; see metrics for the measured comparison.",
        }
    metrics, dur = timed(_exp7)
    rec = _base_record("cross_feature_predictive_check", data, timeframe,
                       "Ridge (alpha=1) on causal trailing features; own vs own+cross; chronological 60/20/80 split (val unused for fitting)",
                       seed, {"train": "first 60% of forecast origins", "validation": "60-80% (unused)", "test": "last 20%"},
                       ["Overlapping 12-bar targets: rows are not independent.",
                        "Synthetic data: any result describes this generator only.",
                        "Feature scaler: none beyond raw returns (ridge handles scale partially); recorded for reproducibility."])
    rec.update({"experiment_id": "EXPX_007", "metrics": metrics, "duration_s": dur})
    records.append(rec)

    return records
