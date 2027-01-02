"""Asset catalog + per-asset synthetic simulation configurations.

The catalog (``data/assets/catalog.json``) is the extensible registry of
demo assets; simulation parameters live here so new assets can be added by
configuration, not core-code changes. Parameters are fictional simulation
settings chosen for distinguishable educational datasets — they do NOT
represent the real risk, volatility, or performance of the named companies.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass

GENERATOR_VERSION = "1.3"
CATALOG_PATH = os.path.join("data", "assets", "catalog.json")
SYNTHETIC_ROOT = os.path.join("data", "synthetic")


@dataclass(frozen=True)
class AssetSimulationConfig:
    asset_id: str
    seed: int
    start_price: float  # arbitrary synthetic anchor level (not a real price)
    base_volatility: float  # per-bar log-return std in calm regimes
    trend_drift: float  # per-bar drift magnitude in trending regimes
    shock_probability: float  # per-bar chance of a bounded shock return
    volume_base: float  # typical per-bar volume units (synthetic)
    regime_persistence: float  # Markov self-transition probability


ASSET_CONFIGS: dict[str, AssetSimulationConfig] = {
    "SYNTH_NVDA": AssetSimulationConfig(
        asset_id="SYNTH_NVDA", seed=101, start_price=137.5,
        base_volatility=0.0042, trend_drift=0.0016,
        shock_probability=0.004, volume_base=2_400_000.0, regime_persistence=0.985,
    ),
    "SYNTH_AMD": AssetSimulationConfig(
        asset_id="SYNTH_AMD", seed=202, start_price=92.25,
        base_volatility=0.0038, trend_drift=0.0012,
        shock_probability=0.005, volume_base=1_650_000.0, regime_persistence=0.982,
    ),
    "SYNTH_AAPL": AssetSimulationConfig(
        asset_id="SYNTH_AAPL", seed=303, start_price=214.0,
        base_volatility=0.0026, trend_drift=0.0008,
        shock_probability=0.0025, volume_base=3_100_000.0, regime_persistence=0.988,
    ),
    "SYNTH_MSFT": AssetSimulationConfig(
        asset_id="SYNTH_MSFT", seed=404, start_price=331.5,
        base_volatility=0.0021, trend_drift=0.0006,
        shock_probability=0.002, volume_base=2_800_000.0, regime_persistence=0.990,
    ),
    "SYNTH_SENSEX": AssetSimulationConfig(
        asset_id="SYNTH_SENSEX", seed=505, start_price=61_500.0,
        base_volatility=0.0018, trend_drift=0.0004,
        shock_probability=0.0015, volume_base=38_000_000.0, regime_persistence=0.990,
    ),
}


def load_catalog(path: str = CATALOG_PATH) -> dict:
    """Load the asset catalog JSON (schema_version 1.0)."""
    if not os.path.isfile(path):
        raise FileNotFoundError(f"asset catalog not found: {path}")
    with open(path, encoding="utf-8") as fh:
        catalog = json.load(fh)
    assets = catalog.get("assets")
    if not isinstance(assets, list) or not assets:
        raise ValueError("catalog must contain a non-empty 'assets' list")
    seen = set()
    for entry in assets:
        asset_id = entry.get("asset_id")
        if not asset_id or asset_id in seen:
            raise ValueError(f"duplicate or missing asset_id in catalog: {asset_id!r}")
        seen.add(asset_id)
        for field in ("display_name", "symbol", "asset_type", "data_origin"):
            if not entry.get(field):
                raise ValueError(f"catalog asset {asset_id} missing {field!r}")
        if entry["asset_type"] not in ("equity", "market_index"):
            raise ValueError(f"catalog asset {asset_id}: unsupported asset_type {entry['asset_type']!r}")
    return catalog


def catalog_asset(catalog: dict, asset_id: str) -> dict:
    for entry in catalog["assets"]:
        if entry["asset_id"] == asset_id:
            return entry
    raise ValueError(f"unknown asset_id {asset_id!r}; known: {[a['asset_id'] for a in catalog['assets']]}")


def simulation_config(asset_id: str, overrides: dict | None = None) -> AssetSimulationConfig:
    try:
        cfg = ASSET_CONFIGS[asset_id]
    except KeyError:
        raise ValueError(f"no simulation config for asset {asset_id!r}") from None
    if overrides:
        data = asdict(cfg)
        data.update(overrides)
        cfg = AssetSimulationConfig(**data)
    return cfg
