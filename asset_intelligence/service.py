"""Shared V1.3 backend facade for REST (dashboard) and MCP (agents).

Both frontends read through this one class, mirroring the V1.1/V1.2
pattern of a single backend. All methods are read-only except profile
[re]builds triggered by cache invalidation (documented in responses).
"""

from __future__ import annotations

import os

from asset_intelligence.profile_manager.manager import ProfileManager
from asset_intelligence.profile_manager.store import AssetIntelligenceStore
from data.store import CandleStore
from data_generation.assets import SYNTHETIC_ROOT
from data_generation.generator import read_manifest
from event_intelligence.evaluation.evaluate import evaluate_events
from event_intelligence.event_memory.store import EventStore

ASSET_ID_RE = r"^[A-Z][A-Z0-9_]{1,11}$"


class AssetIntelligenceService:
    def __init__(
        self,
        db_path: str = "data/store/market.db",
        profiles_root: str = "asset_intelligence/profiles",
        synthetic_root: str = SYNTHETIC_ROOT,
        catalog_path: str | None = None,
    ) -> None:
        self.db_path = db_path
        self.synthetic_root = synthetic_root
        self.profiles = ProfileManager(
            profiles_root=profiles_root, synthetic_root=synthetic_root,
            db_path=db_path, catalog_path=catalog_path,
        )
        self.events = EventStore(db_path)
        self._candle_store: CandleStore | None = None

    # -- helpers -----------------------------------------------------------

    def validate_asset_id(self, asset_id: str) -> dict:
        return self.profiles.asset_entry(asset_id)  # raises ValueError if unknown

    def _store(self) -> CandleStore:
        if self._candle_store is None:
            readonly = os.path.isfile(self.db_path)
            self._candle_store = CandleStore(self.db_path, readonly=readonly)
        return self._candle_store

    # -- asset endpoints ---------------------------------------------------

    def list_assets(self) -> dict:
        assets = self.profiles.list_assets()
        for a in assets:
            a["data_origin"] = a.get("data_origin", "synthetic")
            a["notice"] = "SYNTHETIC EDUCATIONAL DATA — NOT REAL MARKET PRICES"
        return {"assets": assets, "count": len(assets), "data_origin": "synthetic"}

    def get_profile(self, asset_id: str, ensure: bool = True) -> dict:
        self.validate_asset_id(asset_id)
        if ensure:
            res = self.profiles.ensure_profile(asset_id)
            profile = res["profile"]
            cached = res["cached"]
        else:
            profile = self.profiles.load_document(asset_id, "profile")
            cached = None
        if profile is None:
            raise FileNotFoundError(f"no profile built yet for {asset_id}")
        return {
            "asset_id": asset_id,
            "cached": cached,
            "profile": profile,
            "status": self.profiles.profile_status(asset_id),
            "data_origin": "synthetic",
            "quality": "simulated",
        }

    def get_statistics(self, asset_id: str, ensure: bool = True) -> dict:
        self.validate_asset_id(asset_id)
        if ensure:
            self.profiles.ensure_profile(asset_id)
        doc = self.profiles.load_document(asset_id, "statistics")
        if doc is None:
            raise FileNotFoundError(f"no statistics built yet for {asset_id}")
        return {**doc, "data_origin": "synthetic", "quality": "simulated"}

    def get_patterns(self, asset_id: str, ensure: bool = True) -> dict:
        self.validate_asset_id(asset_id)
        if ensure:
            self.profiles.ensure_profile(asset_id)
        doc = self.profiles.load_document(asset_id, "patterns")
        if doc is None:
            raise FileNotFoundError(f"no patterns built yet for {asset_id}")
        return {**doc, "data_origin": "synthetic", "quality": "simulated"}

    def get_research(self, asset_id: str, ensure: bool = True) -> dict:
        self.validate_asset_id(asset_id)
        if ensure:
            self.profiles.ensure_profile(asset_id)
        doc = self.profiles.load_document(asset_id, "research")
        if doc is None:
            raise FileNotFoundError(f"no research built yet for {asset_id}")
        return {**doc, "data_origin": "synthetic", "quality": "simulated"}

    def get_limitations(self, asset_id: str, ensure: bool = True) -> dict:
        self.validate_asset_id(asset_id)
        if ensure:
            self.profiles.ensure_profile(asset_id)
        doc = self.profiles.load_document(asset_id, "limitations")
        if doc is None:
            raise FileNotFoundError(f"no limitations built yet for {asset_id}")
        return {**doc, "data_origin": "synthetic", "quality": "simulated"}

    def get_dataset_info(self, asset_id: str) -> dict:
        entry = self.validate_asset_id(asset_id)
        manifest = read_manifest(asset_id, root=self.synthetic_root)
        if manifest is None:
            raise FileNotFoundError(f"no synthetic dataset generated yet for {asset_id}")
        info = {
            "asset_id": asset_id,
            "display_name": entry.get("display_name"),
            "symbol": entry.get("symbol"),
            "asset_type": entry.get("asset_type"),
            "data_origin": "synthetic",
            "source": "simulated",
            "quality": "simulated",
            "manifest": manifest,
            "validation": manifest.get("validation"),
        }
        try:
            store = self._store()
            if asset_id in store.symbols():
                info["store_timeframes"] = store.timeframes_for(asset_id)
                info["store_quality"] = store.quality_report(asset_id, "5m")
        except Exception as exc:  # noqa: BLE001 - dataset info must not fail on store issues
            info["store_error"] = str(exc)
        return info

    # -- event endpoints ---------------------------------------------------

    def get_active_events(self, asset_id: str | None = None, limit: int = 100) -> dict:
        if asset_id:
            self.validate_asset_id(asset_id)
        events = self.events.list_events(asset_id=asset_id, status="monitoring", limit=limit) + \
            self.events.list_events(asset_id=asset_id, status="developing", limit=limit)
        return {"events": events[:limit], "count": len(events[:limit]), "data_origin": "synthetic"}

    def get_event_details(self, event_id: str) -> dict:
        event = self.events.get_event(event_id)
        if event is None:
            raise ValueError(f"unknown event_id {event_id!r}")
        return {**event, "data_origin": "synthetic", "quality": "simulated"}

    def get_forecast_history(
        self, asset_id: str | None = None, horizon: str | None = None,
        status: str | None = None, limit: int = 100,
    ) -> dict:
        if asset_id:
            self.validate_asset_id(asset_id)
        if horizon is not None and horizon not in ("1h", "4h", "24h", "1w"):
            raise ValueError("horizon must be one of 1h, 4h, 24h, 1w")
        events = self.events.list_events(asset_id=asset_id, horizon=horizon, status=status, limit=limit)
        return {"events": events, "count": len(events), "data_origin": "synthetic"}

    def get_event_evaluation(self, asset_id: str | None = None, horizon: str | None = None) -> dict:
        if asset_id:
            self.validate_asset_id(asset_id)
        return evaluate_events(self.events, asset_id=asset_id, horizon=horizon)
