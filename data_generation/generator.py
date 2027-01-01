"""Top-level synthetic dataset generator: config -> candles -> validated
files (asset.json, candles_5m.csv, manifest.json) under data/synthetic/.

Deterministic: the same asset config + seed + session counts always produce
byte-identical CSVs and identical dataset hashes.
"""

from __future__ import annotations

import csv
import json
import os
from datetime import datetime, timezone

from data_generation.assets import (
    GENERATOR_VERSION,
    SYNTHETIC_ROOT,
    catalog_asset,
    load_catalog,
    simulation_config,
)
from data_generation.candle_generator import BARS_PER_SESSION, DEFAULT_START_DATE, generate_candles
from data_generation.manifest import build_manifest
from data_generation.validation import strip_private, validate_dataset

CSV_FIELDS = ["ts", "open", "high", "low", "close", "volume"]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_dataset_files(asset_entry: dict, config, candles: list[dict], manifest: dict, root: str = SYNTHETIC_ROOT) -> dict:
    asset_dir = os.path.join(root, asset_entry["asset_id"])
    os.makedirs(asset_dir, exist_ok=True)
    asset_doc = {
        "schema_version": "1.0",
        **{k: asset_entry.get(k) for k in ("asset_id", "display_name", "symbol", "asset_type", "exchange", "country", "currency")},
        "data_origin": "synthetic",
        "source": "simulated",
        "quality": "simulated",
        "generator_version": GENERATOR_VERSION,
        "simulation_config": manifest["simulation_config"],
        "notice": manifest["notice"],
    }
    with open(os.path.join(asset_dir, "asset.json"), "w", encoding="utf-8") as fh:
        json.dump(asset_doc, fh, indent=2)
    csv_path = os.path.join(asset_dir, "candles_5m.csv")
    with open(csv_path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for c in strip_private(candles):
            writer.writerow({k: c[k] for k in CSV_FIELDS})
    with open(os.path.join(asset_dir, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
    return {"asset_dir": asset_dir, "csv_path": csv_path}


def read_dataset_csv(asset_id: str, root: str = SYNTHETIC_ROOT) -> list[dict]:
    """Read candles_5m.csv back into canonical candle dicts (simulated labels)."""
    path = os.path.join(root, asset_id, "candles_5m.csv")
    if not os.path.isfile(path):
        raise FileNotFoundError(f"synthetic dataset not generated: {path}")
    candles = []
    with open(path, encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            candles.append({
                "symbol": asset_id,
                "timeframe": "5m",
                "ts": int(row["ts"]),
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
                "volume": float(row["volume"]),
                "source": "simulated",
                "quality": "simulated",
            })
    return candles


def read_manifest(asset_id: str, root: str = SYNTHETIC_ROOT) -> dict | None:
    path = os.path.join(root, asset_id, "manifest.json")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def generate_asset_dataset(
    asset_id: str,
    n_sessions: int = 252,
    bars_per_session: int = BARS_PER_SESSION,
    start_date: str = DEFAULT_START_DATE,
    seed_override: int | None = None,
    root: str = SYNTHETIC_ROOT,
    catalog_path: str | None = None,
    write_files: bool = True,
) -> dict:
    """Generate + validate one asset dataset; optionally write files.

    Returns {candles, manifest, validation, paths?}."""
    catalog = load_catalog(**({"path": catalog_path} if catalog_path else {}))
    entry = catalog_asset(catalog, asset_id)
    config = simulation_config(asset_id)
    candles = generate_candles(
        config, n_sessions=n_sessions, bars_per_session=bars_per_session,
        start_date=start_date, seed=seed_override,
    )
    validation = validate_dataset(strip_private(candles))
    if not validation["valid"]:
        raise RuntimeError(f"generated dataset for {asset_id} failed validation: {validation}")
    config_dict = {**config.__dict__}
    if seed_override is not None:
        config_dict["seed"] = seed_override
    manifest = build_manifest(entry, config_dict, candles, validation, _utc_now(), n_sessions, bars_per_session)
    paths = {}
    if write_files:
        paths = write_dataset_files(entry, config, candles, manifest, root=root)
    return {"candles": strip_private(candles), "manifest": manifest, "validation": validation, "paths": paths}


def generate_all_datasets(
    asset_ids: list[str] | None = None,
    n_sessions: int = 252,
    bars_per_session: int = BARS_PER_SESSION,
    root: str = SYNTHETIC_ROOT,
    catalog_path: str | None = None,
) -> dict:
    catalog = load_catalog(**({"path": catalog_path} if catalog_path else {}))
    ids = asset_ids or [a["asset_id"] for a in catalog["assets"]]
    results = {}
    for asset_id in ids:
        res = generate_asset_dataset(
            asset_id, n_sessions=n_sessions, bars_per_session=bars_per_session,
            root=root, catalog_path=catalog_path,
        )
        results[asset_id] = res["manifest"]
        print(f"[synthetic] {asset_id}: {res['manifest']['candle_count']} candles "
              f"hash={res['manifest']['dataset_hash'][:16]}… valid={res['validation']['valid']}", flush=True)
    return results
