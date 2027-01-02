"""V1.3 MCP tools: asset intelligence + predictive events (read-only).

All ten tools share the AssetIntelligenceService backend with the
dashboard REST API. Expected failures (unknown asset/event, missing
dataset/profile) return ``{"error": ...}`` payloads. Every payload
carries data_origin/quality so synthetic provenance can never be dropped.
"""

from __future__ import annotations

from asset_intelligence.service import AssetIntelligenceService


class AssetIntelligenceTools:
    def __init__(self, service: AssetIntelligenceService) -> None:
        self.service = service

    def _guard(self, fn):
        try:
            return fn()
        except (ValueError, FileNotFoundError, KeyError) as exc:
            return {"error": str(exc)}

    def list_supported_assets(self) -> dict:
        """Catalog of supported (synthetic demo) assets with profile status."""
        return self._guard(lambda: self.service.list_assets())

    def get_asset_profile(self, asset_id: str) -> dict:
        """Full Asset Intelligence Profile (cached; rebuilt if dataset changed)."""
        return self._guard(lambda: self.service.get_profile(asset_id))

    def get_asset_statistics(self, asset_id: str, timeframe: str | None = None) -> dict:
        def _run():
            doc = self.service.get_statistics(asset_id)
            if timeframe is not None:
                if timeframe not in doc.get("timeframes", {}):
                    raise ValueError(
                        f"timeframe {timeframe!r} not available for {asset_id}; "
                        f"available: {sorted(doc.get('timeframes', {}).keys())}"
                    )
                doc = {**doc, "timeframes": {timeframe: doc["timeframes"][timeframe]}}
            return doc
        return self._guard(_run)

    def get_asset_patterns(self, asset_id: str) -> dict:
        """Discovered patterns with chronological holdout evaluation."""
        return self._guard(lambda: self.service.get_patterns(asset_id))

    def get_asset_research(self, asset_id: str) -> dict:
        """Historical baseline experiments recorded in the profile."""
        return self._guard(lambda: self.service.get_research(asset_id))

    def get_active_events(self, asset_id: str | None = None, limit: int = 100) -> dict:
        """Currently monitoring/developing forecasts."""
        return self._guard(lambda: self.service.get_active_events(asset_id=asset_id, limit=int(limit)))

    def get_event_details(self, event_id: str) -> dict:
        """One immutable forecast record incl. evidence and resolution."""
        return self._guard(lambda: self.service.get_event_details(event_id))

    def get_forecast_history(
        self, asset_id: str | None = None, horizon: str | None = None,
        status: str | None = None, limit: int = 100,
    ) -> dict:
        """Historical forecasts with resolved outcomes."""
        return self._guard(lambda: self.service.get_forecast_history(
            asset_id=asset_id, horizon=horizon, status=status, limit=int(limit)))

    def get_event_evaluation(self, asset_id: str | None = None, horizon: str | None = None) -> dict:
        """Accuracy/Brier/calibration over resolved forecasts."""
        return self._guard(lambda: self.service.get_event_evaluation(asset_id=asset_id, horizon=horizon))

    def get_synthetic_dataset_info(self, asset_id: str) -> dict:
        """Dataset manifest, hash, validation report and store quality."""
        return self._guard(lambda: self.service.get_dataset_info(asset_id))
