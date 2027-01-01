"""Profile manager: build-once, cache, invalidate on dataset/analysis change.

Cache rule: a stored profile is reused only when BOTH the dataset hash and
the analysis version match the current dataset/analyzer. Otherwise the
profile is rebuilt, its version increments, and the previous profile.json
is archived under ``versions/v{old_version}.json`` for comparison.
"""

from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timezone

from asset_intelligence.profile_builder.builder import ANALYSIS_VERSION, build_profile_documents
from asset_intelligence.profile_manager.store import AssetIntelligenceStore
from data_generation.assets import SYNTHETIC_ROOT, catalog_asset, load_catalog
from data_generation.generator import read_dataset_csv, read_manifest

DOC_NAMES = ("profile", "statistics", "patterns", "research", "limitations")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ProfileManager:
    def __init__(
        self,
        profiles_root: str = "asset_intelligence/profiles",
        synthetic_root: str = SYNTHETIC_ROOT,
        db_path: str = "data/store/market.db",
        catalog_path: str | None = None,
    ) -> None:
        self.profiles_root = profiles_root
        self.synthetic_root = synthetic_root
        self.db_path = db_path
        self.catalog_path = catalog_path
        self._store = AssetIntelligenceStore(db_path) if db_path else None

    # -- paths -------------------------------------------------------------

    def profile_dir(self, asset_id: str) -> str:
        return os.path.join(self.profiles_root, asset_id)

    def catalog(self) -> dict:
        return load_catalog(**({"path": self.catalog_path} if self.catalog_path else {}))

    def asset_entry(self, asset_id: str) -> dict:
        return catalog_asset(self.catalog(), asset_id)

    # -- reads ---------------------------------------------------------------

    def load_document(self, asset_id: str, doc: str) -> dict | None:
        if doc not in DOC_NAMES:
            raise ValueError(f"unknown profile document {doc!r}; expected one of {DOC_NAMES}")
        path = os.path.join(self.profile_dir(asset_id), f"{doc}.json")
        if not os.path.isfile(path):
            return None
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def profile_status(self, asset_id: str) -> dict:
        entry = self.asset_entry(asset_id)
        manifest = read_manifest(asset_id, root=self.synthetic_root)
        profile = self.load_document(asset_id, "profile")
        status: dict = {
            "asset_id": asset_id,
            "display_name": entry.get("display_name"),
            "profile_exists": profile is not None,
            "dataset_exists": manifest is not None,
            "cached": False,
        }
        if manifest:
            status["dataset_hash"] = manifest.get("dataset_hash")
            status["candle_count"] = manifest.get("candle_count")
            status["dataset_generated_at"] = manifest.get("generated_at")
            status["available_timeframes"] = ["5m", "15m", "1h"] + (["1d", "1w"] if manifest.get("candle_count", 0) >= 390 else [])
        if profile:
            meta = profile.get("profile_metadata", {})
            status["profile_version"] = meta.get("profile_version")
            status["analysis_version"] = meta.get("analysis_version")
            status["profile_status"] = meta.get("status")
            status["last_analysis_at"] = meta.get("updated_at")
            status["profile_dataset_hash"] = profile.get("provenance", {}).get("dataset_hash")
            status["cached"] = (
                status.get("dataset_hash") is not None
                and status["profile_dataset_hash"] == status.get("dataset_hash")
                and meta.get("analysis_version") == ANALYSIS_VERSION
                and meta.get("status") == "complete"
            )
            status["stale"] = not status["cached"]
        return status

    def list_assets(self) -> list[dict]:
        out = []
        for entry in self.catalog()["assets"]:
            row = self.profile_status(entry["asset_id"])
            row.update({
                "symbol": entry.get("symbol"),
                "asset_type": entry.get("asset_type"),
                "exchange": entry.get("exchange"),
                "country": entry.get("country"),
                "currency": entry.get("currency"),
                "data_origin": entry.get("data_origin"),
            })
            out.append(row)
        return out

    # -- build / refresh -------------------------------------------------------

    def ensure_profile(self, asset_id: str, force: bool = False) -> dict:
        """Return the profile docs, rebuilding only if stale/missing/forced."""
        entry = self.asset_entry(asset_id)
        manifest = read_manifest(asset_id, root=self.synthetic_root)
        if manifest is None:
            raise FileNotFoundError(
                f"no synthetic dataset for {asset_id}; run scripts/generate_v13_data.py first"
            )
        status = self.profile_status(asset_id)
        if not force and status.get("cached"):
            return {
                "cached": True,
                "profile": self.load_document(asset_id, "profile"),
                "status": status,
            }
        started = _utc_now()
        candles = read_dataset_csv(asset_id, root=self.synthetic_root)
        current_hash = manifest.get("dataset_hash")
        previous = self.load_document(asset_id, "profile")
        previous_version = 0
        asset_dir = self.profile_dir(asset_id)
        if previous:
            previous_version = int(previous.get("profile_metadata", {}).get("profile_version", 0))
            versions_dir = os.path.join(asset_dir, "versions")
            os.makedirs(versions_dir, exist_ok=True)
            archive = os.path.join(versions_dir, f"v{previous_version}.json")
            if not os.path.isfile(archive):
                shutil.copyfile(os.path.join(asset_dir, "profile.json"), archive)
        bars_per_session = int(manifest.get("bars_per_session", 78))
        docs = build_profile_documents(entry, candles, manifest, previous_version=previous_version,
                                       bars_per_session=bars_per_session)
        os.makedirs(asset_dir, exist_ok=True)
        for name in DOC_NAMES:
            with open(os.path.join(asset_dir, f"{name}.json"), "w", encoding="utf-8") as fh:
                json.dump(docs[name], fh, indent=2)
        finished = _utc_now()
        if self._store is not None:
            self._store.record_profile_version(
                asset_id, docs["profile"], os.path.join(asset_dir, "profile.json"))
            self._store.record_analysis_run(
                asset_id, current_hash, ANALYSIS_VERSION, started, finished,
                "complete", {"force": force, "profile_version": docs["profile"]["profile_metadata"]["profile_version"]})
            self._store.index_patterns(asset_id, docs["patterns"]["patterns"])
            self._store.index_experiments(asset_id, docs["research"]["experiments"])
        return {
            "cached": False,
            "profile": docs["profile"],
            "status": self.profile_status(asset_id),
        }

    def ensure_all_profiles(self, force: bool = False) -> list[dict]:
        results = []
        for entry in self.catalog()["assets"]:
            asset_id = entry["asset_id"]
            if read_manifest(asset_id, root=self.synthetic_root) is None:
                results.append({"asset_id": asset_id, "skipped": "no dataset generated yet"})
                continue
            res = self.ensure_profile(asset_id, force=force)
            results.append({
                "asset_id": asset_id,
                "cached": res["cached"],
                "profile_version": res["status"].get("profile_version"),
            })
        return results
