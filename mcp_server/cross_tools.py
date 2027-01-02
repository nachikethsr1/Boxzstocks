"""V1.4 MCP tools: cross-asset intelligence (read-only).

Twelve tools over the shared CrossAssetService backend (same service the
dashboard REST API uses). Expected failures return ``{"error": ...}``;
every payload carries dataset provenance and synthetic labels.
"""

from __future__ import annotations

from cross_asset_intelligence.service import CrossAssetService


class CrossAssetTools:
    def __init__(self, service: CrossAssetService) -> None:
        self.service = service

    def _guard(self, fn):
        try:
            return fn()
        except (ValueError, FileNotFoundError, KeyError) as exc:
            return {"error": str(exc)}

    def get_correlation_matrix(self, method: str = "pearson", timeframe: str = "5m") -> dict:
        """Pearson/Spearman correlation matrix with paired counts + provenance."""
        return self._guard(lambda: self.service.get_correlation_matrix(method=method, timeframe=timeframe))

    def get_pairwise_correlation(self, asset_a: str, asset_b: str, method: str = "pearson",
                                 timeframe: str = "5m") -> dict:
        """Single-pair correlation with paired observation count."""
        return self._guard(lambda: self.service.get_pairwise_correlation(
            asset_a, asset_b, method=method, timeframe=timeframe))

    def get_rolling_correlation(self, asset_a: str, asset_b: str, window: int = 50,
                                method: str = "pearson", timeframe: str = "5m") -> dict:
        """Rolling pairwise correlation (windows end at each sampled bar)."""
        return self._guard(lambda: self.service.get_rolling_correlation(
            asset_a, asset_b, window=int(window), method=method, timeframe=timeframe))

    def get_asset_similarity(self, asset_id: str | None = None, timeframe: str = "5m") -> dict:
        """Feature-standardized similarity report for the asset universe."""
        return self._guard(lambda: self.service.get_asset_similarity(asset_id=asset_id, timeframe=timeframe))

    def get_asset_neighbours(self, asset_id: str, k: int = 3, timeframe: str = "5m") -> dict:
        """Ranked nearest neighbours of one asset with feature contributions."""
        return self._guard(lambda: self.service.get_asset_neighbours(asset_id, k=int(k), timeframe=timeframe))

    def get_asset_clusters(self, k: int = 2, timeframe: str = "5m") -> dict:
        """Ward clusters with membership, characteristics and silhouette quality."""
        return self._guard(lambda: self.service.get_asset_clusters(k=int(k), timeframe=timeframe))

    def get_cluster_details(self, cluster_id: str, k: int = 2, timeframe: str = "5m") -> dict:
        """One cluster's membership and feature characteristics."""
        return self._guard(lambda: self.service.get_cluster_details(cluster_id, k=int(k), timeframe=timeframe))

    def get_market_overview(self, timeframe: str = "5m") -> dict:
        """Market-wide aggregates: EW returns, dispersion, breadth, volatility, correlations."""
        return self._guard(lambda: self.service.get_market_overview(timeframe=timeframe))

    def get_market_regime(self, timeframe: str = "5m") -> dict:
        """Current rule-defined market regime, timeline, distribution and evaluation."""
        return self._guard(lambda: self.service.get_market_regime(timeframe=timeframe))

    def get_cross_asset_events(self, category: str | None = None, limit: int = 100) -> dict:
        """Descriptive cross-asset event detections (no probabilities)."""
        return self._guard(lambda: self.service.get_cross_asset_events(category=category, limit=int(limit)))

    def get_cross_asset_event_details(self, event_id: str) -> dict:
        """One stored cross-asset event with evidence and limitations."""
        return self._guard(lambda: self.service.get_cross_asset_event_details(event_id))

    def get_cross_asset_experiment_results(self, kind: str | None = None, limit: int = 100) -> dict:
        """Recorded cross-asset research experiments with hashes and metrics."""
        return self._guard(lambda: self.service.get_cross_asset_experiment_results(
            kind=kind, limit=int(limit)))
