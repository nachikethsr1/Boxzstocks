"""Shared Cross-Asset backend facade for REST (dashboard) and MCP (agents).

Loads candles from the canonical CandleStore, aligns them strictly by
timestamp, and serves correlation/similarity/clustering/market/regime/
event/experiment results with dataset provenance. Expensive results are
cached in SQLite keyed by (universe hash, timeframe, config, algorithm
version) so changed data invalidates automatically.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

import numpy as np

from asset_intelligence.profile_manager.manager import ProfileManager
from cross_asset_intelligence import ALGORITHM_VERSION
from cross_asset_intelligence.alignment import align_returns, pairwise_series
from cross_asset_intelligence.clustering import cluster_report
from cross_asset_intelligence.correlation import (
    correlation_matrix,
    correlate,
    rolling_correlation,
)
from cross_asset_intelligence.events import detect_cross_asset_events
from cross_asset_intelligence.experiments import run_experiments
from cross_asset_intelligence.market import compute_market_series, market_summary
from cross_asset_intelligence.regime import detect_market_regimes, evaluate_regimes, majority_vote_reference
from cross_asset_intelligence.similarity import asset_feature_vector, neighbours, similarity_report
from cross_asset_intelligence.store import CrossAssetStore, cache_key, universe_hash
from data.store import CandleStore
from data_generation.assets import load_catalog
from data_generation.generator import read_manifest


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class CrossAssetService:
    def __init__(
        self,
        db_path: str = "data/store/market.db",
        synthetic_root: str = "data/synthetic",
        profiles_root: str = "asset_intelligence/profiles",
        catalog_path: str | None = None,
    ) -> None:
        self.db_path = db_path
        self.synthetic_root = synthetic_root
        self.store = CrossAssetStore(db_path)
        self.profiles = ProfileManager(profiles_root=profiles_root, synthetic_root=synthetic_root,
                                       db_path=db_path, catalog_path=catalog_path)
        self._candles: CandleStore | None = None
        self._data_cache: dict = {}

    # -- universe loading ----------------------------------------------------

    def _candle_store(self) -> CandleStore:
        if self._candles is None:
            readonly = os.path.isfile(self.db_path)
            self._candles = CandleStore(self.db_path, readonly=readonly)
        return self._candles

    def universe_assets(self) -> list[str]:
        catalog_ids = [a["asset_id"] for a in load_catalog()["assets"]]
        present = set(self._candle_store().symbols())
        return [a for a in catalog_ids if a in present]

    def load_universe(self, timeframe: str = "5m", start_ts: int | None = None,
                      end_ts: int | None = None) -> dict:
        key = (timeframe, start_ts, end_ts)
        if key in self._data_cache:
            return self._data_cache[key]
        assets = self.universe_assets()
        if len(assets) < 2:
            raise ValueError(
                f"cross-asset universe needs >= 2 assets in the store; found {assets}. "
                "Run scripts/generate_v13_data.py first."
            )
        store = self._candle_store()
        candles_by_asset = {
            a: store.query_candles(a, timeframe, start_ts=start_ts, end_ts=end_ts, limit=1000000)
            for a in assets
        }
        aligned = align_returns(candles_by_asset, timeframe=timeframe, start_ts=start_ts, end_ts=end_ts)
        # Matrix columns follow aligned["assets"] (sorted) — use that order
        # everywhere so labels always match data columns.
        assets = aligned["assets"]
        # Aligned closes (row per aligned timestamp) per asset.
        closes_by_asset: dict[str, np.ndarray] = {}
        for a in assets:
            close_map = {int(c["ts"]): float(c["close"]) for c in candles_by_asset[a]}
            closes_by_asset[a] = np.array([close_map[ts] for ts in aligned["timestamps"]], dtype=np.float64)
        hashes = {}
        for a in assets:
            manifest = read_manifest(a, root=self.synthetic_root)
            hashes[a] = manifest["dataset_hash"] if manifest else f"store-only:{a}"
        data = {
            "assets": assets,
            "candles_by_asset": candles_by_asset,
            "aligned": aligned,
            "closes_by_asset_aligned": closes_by_asset,
            "per_asset_hashes": hashes,
            "universe_hash": universe_hash(hashes),
            "timeframe": timeframe,
        }
        self._data_cache[key] = data
        return data

    def _feature_map(self, data: dict) -> dict:
        out = {}
        for a in data["assets"]:
            # Ensure profile exists (cached); fall back to direct computation.
            try:
                self.profiles.ensure_profile(a)
                stats = self.profiles.load_document(a, "statistics") or {}
                stats_5m = stats.get("timeframes", {}).get("5m", {})
            except Exception:
                stats_5m = {}
            if not stats_5m:
                from asset_intelligence.historical_analyzer.analyzer import timeframe_statistics
                stats_5m = timeframe_statistics(data["candles_by_asset"][a], advances_regime=True)
            out[a] = asset_feature_vector(stats_5m)
        return out

    def _check_asset(self, asset_id: str, data: dict) -> None:
        if asset_id not in data["assets"]:
            raise ValueError(f"unknown asset {asset_id!r}; universe: {data['assets']}")

    # -- correlation -----------------------------------------------------------

    def get_correlation_matrix(self, method: str = "pearson", timeframe: str = "5m",
                               start_ts: int | None = None, end_ts: int | None = None) -> dict:
        data = self.load_universe(timeframe, start_ts, end_ts)
        key = cache_key(data["universe_hash"], "correlation_matrix",
                        {"method": method, "timeframe": timeframe, "start": start_ts, "end": end_ts},
                        ALGORITHM_VERSION)
        cached = self.store.cache_get(key)
        if cached is not None:
            return cached
        result = correlation_matrix(data["aligned"]["matrix"], data["assets"], method)
        result.update({
            "timeframe": timeframe,
            "dataset_hash": data["universe_hash"],
            "per_asset_hashes": data["per_asset_hashes"],
            "alignment": data["aligned"]["diagnostics"],
            "algorithm_version": ALGORITHM_VERSION,
            "data_origin": "synthetic",
            "quality": "simulated",
            "cached": False,
        })
        self.store.cache_put(key, "correlation_matrix", result, data["universe_hash"], _utc_now())
        return result

    def get_pairwise_correlation(self, asset_a: str, asset_b: str, method: str = "pearson",
                                 timeframe: str = "5m") -> dict:
        data = self.load_universe(timeframe)
        self._check_asset(asset_a, data)
        self._check_asset(asset_b, data)
        if asset_a == asset_b:
            raise ValueError("asset_a and asset_b must differ")
        series = pairwise_series(data["candles_by_asset"], asset_a, asset_b, timeframe)
        res = correlate(series["x"], series["y"], method)
        return {
            "asset_a": asset_a, "asset_b": asset_b, "method": method, "timeframe": timeframe,
            **res,
            "count_a_total": series["count_a_total"],
            "count_b_total": series["count_b_total"],
            "dataset_hash": data["universe_hash"],
            "data_origin": "synthetic",
            "quality": "simulated",
        }

    def get_rolling_correlation(self, asset_a: str, asset_b: str, window: int = 50,
                                method: str = "pearson", timeframe: str = "5m") -> dict:
        data = self.load_universe(timeframe)
        self._check_asset(asset_a, data)
        self._check_asset(asset_b, data)
        series = pairwise_series(data["candles_by_asset"], asset_a, asset_b, timeframe)
        result = rolling_correlation(series["timestamps"], series["x"], series["y"],
                                     window=int(window), method=method, step=6)
        result.update({
            "asset_a": asset_a, "asset_b": asset_b, "timeframe": timeframe,
            "paired_observations": len(series["timestamps"]),
            "dataset_hash": data["universe_hash"],
            "data_origin": "synthetic",
        })
        return result

    # -- similarity / clustering -------------------------------------------------

    def get_asset_similarity(self, asset_id: str | None = None, timeframe: str = "5m") -> dict:
        data = self.load_universe(timeframe)
        if asset_id:
            self._check_asset(asset_id, data)
        report = similarity_report(self._feature_map(data))
        report.update({
            "dataset_hash": data["universe_hash"],
            "per_asset_hashes": data["per_asset_hashes"],
            "data_origin": "synthetic",
            "quality": "simulated",
            "algorithm_version": ALGORITHM_VERSION,
        })
        if asset_id:
            report["selected_asset"] = neighbours(self._feature_map(data), asset_id, k=10)
        return report

    def get_asset_neighbours(self, asset_id: str, k: int = 3, timeframe: str = "5m") -> dict:
        data = self.load_universe(timeframe)
        self._check_asset(asset_id, data)
        result = neighbours(self._feature_map(data), asset_id, k=int(k))
        result.update({"dataset_hash": data["universe_hash"], "data_origin": "synthetic"})
        return result

    def get_asset_clusters(self, k: int = 2, timeframe: str = "5m") -> dict:
        data = self.load_universe(timeframe)
        report = cluster_report(self._feature_map(data), k=int(k))
        report.update({
            "dataset_hash": data["universe_hash"],
            "data_origin": "synthetic",
            "algorithm_version": ALGORITHM_VERSION,
        })
        if report.get("status") == "ok":
            run_key = cache_key(data["universe_hash"], "clusters", {"k": int(k), "tf": timeframe}, ALGORITHM_VERSION)
            self.store.save_clusters(run_key, int(k), data["universe_hash"],
                                     {c["cluster_id"]: c["members"] for c in report["clusters"]},
                                     report.get("quality"), _utc_now())
            report["run_key"] = run_key
        return report

    def get_cluster_details(self, cluster_id: str, k: int = 2, timeframe: str = "5m") -> dict:
        report = self.get_asset_clusters(k=k, timeframe=timeframe)
        for cluster in report.get("clusters", []):
            if cluster["cluster_id"] == cluster_id:
                return {**cluster, "k": k, "quality": report.get("quality"),
                        "features_used": report.get("features_used"),
                        "dataset_hash": report.get("dataset_hash"),
                        "data_origin": "synthetic",
                        "note": "Statistical grouping of synthetic assets; not a real-world sector."}
        raise ValueError(f"unknown cluster_id {cluster_id!r}; available: {[c['cluster_id'] for c in report.get('clusters', [])]}")

    # -- market --------------------------------------------------------------------

    def get_market_overview(self, timeframe: str = "5m") -> dict:
        data = self.load_universe(timeframe)
        key = cache_key(data["universe_hash"], "market_overview", {"tf": timeframe}, ALGORITHM_VERSION)
        cached = self.store.cache_get(key)
        if cached is not None:
            return cached
        series = compute_market_series(
            data["aligned"]["timestamps"], data["aligned"]["matrix"], data["assets"],
            data["closes_by_asset_aligned"])
        summary = market_summary(series, data["aligned"]["matrix"])
        result = {
            "summary": summary,
            "series": series,
            "alignment": data["aligned"]["diagnostics"],
            "dataset_hash": data["universe_hash"],
            "algorithm_version": ALGORITHM_VERSION,
            "data_origin": "synthetic",
            "quality": "simulated",
            "cached": False,
        }
        self.store.cache_put(key, "market_overview", result, data["universe_hash"], _utc_now())
        return result

    def get_market_regime(self, timeframe: str = "5m") -> dict:
        data = self.load_universe(timeframe)
        key = cache_key(data["universe_hash"], "market_regime", {"tf": timeframe}, ALGORITHM_VERSION)
        cached = self.store.cache_get(key)
        if cached is not None:
            return cached
        timeline = detect_market_regimes(
            data["aligned"]["timestamps"], data["aligned"]["matrix"], data["assets"],
            data["closes_by_asset_aligned"])
        half = len(timeline) // 2
        test_timeline = timeline[half:]
        reference = majority_vote_reference(
            data["aligned"]["matrix"].shape[0], data["assets"],
            data["closes_by_asset_aligned"], [r["bar_index"] for r in test_timeline])
        evaluation = evaluate_regimes(test_timeline, reference)
        distribution: dict[str, int] = {}
        for rec in timeline:
            distribution[rec["regime"]] = distribution.get(rec["regime"], 0) + 1
        result = {
            "current_regime": timeline[-1]["regime"] if timeline else None,
            "current_context": timeline[-1] if timeline else None,
            "timeline": timeline[::6] if len(timeline) > 600 else timeline,
            "timeline_points_total": len(timeline),
            "distribution_full_history": distribution,
            "evaluation_second_half": evaluation,
            "definitions": {
                "high_volatility": "median asset vol >= trailing 80th percentile",
                "low_volatility": "median vol <= trailing 20th percentile and breadth in [0.35, 0.65]",
                "broad_trending_up": "breadth48 >= 0.65 and EW return48 > 0",
                "broad_trending_down": "breadth48 <= 0.35 and EW return48 < 0",
                "mixed_divergent": "none of the above",
            },
            "dataset_hash": data["universe_hash"],
            "data_origin": "synthetic",
            "quality": "simulated",
            "cached": False,
        }
        self.store.cache_put(key, "market_regime", result, data["universe_hash"], _utc_now())
        return result

    # -- events / experiments ---------------------------------------------------------

    def detect_and_store_events(self, timeframe: str = "5m") -> dict:
        data = self.load_universe(timeframe)
        events = detect_cross_asset_events(
            data["aligned"]["timestamps"], data["aligned"]["matrix"], data["assets"],
            data["closes_by_asset_aligned"], data["universe_hash"],
            timeframe=timeframe, now_iso=_utc_now())
        created = 0
        for event in events:
            if not self.store.event_exists(event["event_id"]):
                self.store.create_event(event)
                created += 1
        return {"detected": len(events), "created": created, "dataset_hash": data["universe_hash"]}

    def get_cross_asset_events(self, category: str | None = None, limit: int = 100) -> dict:
        events = self.store.list_events(category=category, limit=int(limit))
        return {"events": events, "count": len(events), "total": self.store.count_events(category),
                "data_origin": "synthetic"}

    def get_cross_asset_event_details(self, event_id: str) -> dict:
        event = self.store.get_event(event_id)
        if event is None:
            raise ValueError(f"unknown cross-asset event_id {event_id!r}")
        return event

    def get_cross_asset_experiment_results(self, kind: str | None = None, limit: int = 100) -> dict:
        experiments = self.store.list_experiments(kind=kind, limit=int(limit))
        return {"experiments": experiments, "count": len(experiments), "data_origin": "synthetic"}

    def run_and_store_experiments(self, timeframe: str = "5m", seed: int = 42) -> dict:
        data = self.load_universe(timeframe)
        records = run_experiments(data, timeframe=timeframe, seed=seed)
        # Unique ids per run while keeping kind-level traceability.
        stamp = _utc_now()
        for rec in records:
            rec["experiment_id"] = f"{rec['experiment_id']}-{stamp[:10]}-{data['universe_hash'][:8]}"
            rec["created_at"] = stamp
            self.store.record_experiment(rec, float(rec.get("duration_s", 0.0)), stamp)
        return {"experiments_recorded": len(records), "dataset_hash": data["universe_hash"]}
