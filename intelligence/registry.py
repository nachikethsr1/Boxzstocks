"""Model registry: append-only JSON index of trained model versions.

Every registered model records: model version, parameter count, dataset
identifier + fingerprint hash, full training configuration, random seed,
training duration, validation and test metrics, feature schema version,
creation timestamp, and checkpoint path. Entries are resolved relative to
the repository root (the registry file lives at
``intelligence/registry/registry.json``) so checkpoint paths stay portable
across checkouts on the same layout.

The registry never copies checkpoint weights — it indexes them. If an
artifact has been pruned, loading that version fails with a clear error
while its metadata remains available for comparison.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

REQUIRED_FIELDS = (
    "parameters",
    "dataset_id",
    "dataset_hash",
    "training_config",
    "seed",
    "training_duration_s",
    "validation_metrics",
    "test_metrics",
    "feature_schema_version",
    "checkpoint_path",
)

DEFAULT_REGISTRY_PATH = str(Path(__file__).resolve().parent / "registry" / "registry.json")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _overall_metrics(metrics: dict) -> dict:
    """Extract a flat overall-metrics view from varied metric payloads."""
    if not isinstance(metrics, dict):
        return {}
    if isinstance(metrics.get("overall"), dict):
        return dict(metrics["overall"])
    keys = ("directional_accuracy", "mae", "rmse", "bias", "accuracy", "macro_f1", "val_total", "calibration_error")
    return {k: metrics[k] for k in keys if k in metrics}


class ModelRegistry:
    def __init__(self, path: str = DEFAULT_REGISTRY_PATH) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._data = self._load()

    # -- persistence -----------------------------------------------------

    def _load(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict) and isinstance(data.get("models"), list):
                return data
        except (OSError, json.JSONDecodeError):
            pass
        return {"models": []}

    def _save(self) -> None:
        parent = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(parent, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self._data, fh, indent=2)
        os.replace(tmp, self.path)

    @property
    def repo_root(self) -> Path:
        # intelligence/registry/registry.json -> repo root is two levels up
        # from the registry directory... registry dir is intelligence/registry,
        # so parents: [0]=registry, [1]=intelligence, [2]=repo root.
        return Path(self.path).resolve().parents[2]

    def resolve_checkpoint(self, entry: dict) -> str:
        raw = entry.get("checkpoint_path", "")
        if os.path.isabs(raw):
            return raw
        return str(self.repo_root / raw)

    # -- writes ------------------------------------------------------------

    def register(self, entry: dict, created_at: str | None = None) -> dict:
        missing = [f for f in REQUIRED_FIELDS if f not in entry]
        if missing:
            raise ValueError(f"registry entry missing required fields: {missing}")
        with self._lock:
            data = self._load()
            self._data = data
            existing = data["models"]
            minor = len(existing)
            version = f"1.{minor}.0"
            family = entry.get("model_family", "stockmind-transformer")
            record = {
                "model_id": f"{family}-v{version}",
                "model_version": version,
                "model_family": family,
                "created_at": created_at or _utc_now_iso(),
                **entry,
            }
            existing.append(record)
            self._save()
            return record

    # -- reads -------------------------------------------------------------

    def list_models(self) -> list[dict]:
        return list(self._load()["models"])

    def get(self, model_id: str) -> dict | None:
        for entry in self._load()["models"]:
            if entry.get("model_id") == model_id or entry.get("model_version") == model_id:
                return entry
        return None

    def latest(self) -> dict | None:
        models = self.list_models()
        return models[-1] if models else None

    def slim(self, entry: dict) -> dict:
        return {
            "model_id": entry.get("model_id"),
            "model_version": entry.get("model_version"),
            "model_family": entry.get("model_family"),
            "parameters": entry.get("parameters"),
            "dataset_id": entry.get("dataset_id"),
            "dataset_hash": entry.get("dataset_hash"),
            "seed": entry.get("seed"),
            "training_duration_s": entry.get("training_duration_s"),
            "feature_schema_version": entry.get("feature_schema_version"),
            "created_at": entry.get("created_at"),
            "checkpoint_path": entry.get("checkpoint_path"),
            "status": entry.get("status", "registered"),
            "validation_overall": _overall_metrics(entry.get("validation_metrics", {})),
            "test_overall": _overall_metrics(entry.get("test_metrics", {})),
            "training_config": entry.get("training_config", {}),
        }

    def compare(self, model_ids: list[str] | None = None) -> dict:
        entries = self.list_models()
        if model_ids:
            by_id = {e.get("model_id"): e for e in entries}
            by_version = {e.get("model_version"): e for e in entries}
            selected = []
            for mid in model_ids:
                entry = by_id.get(mid) or by_version.get(mid)
                if entry is None:
                    raise ValueError(f"unknown model id {mid!r}")
                selected.append(entry)
        else:
            selected = entries
        return {
            "count": len(selected),
            "models": [self.slim(e) for e in selected],
            "comparison_fields": [
                "parameters", "seed", "dataset_id", "training_duration_s",
                "validation_overall", "test_overall",
            ],
        }
