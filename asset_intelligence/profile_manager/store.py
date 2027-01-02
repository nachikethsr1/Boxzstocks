"""SQLite indexing for asset-intelligence metadata in the canonical DB.

The JSON profile files remain the portable profile store; these tables
index catalog/manifest/profile-version metadata for fast queries and audit.
Same database file as the candle store (data/store/market.db) — one system.
"""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
import sqlite3

_SCHEMA = """
CREATE TABLE IF NOT EXISTS asset_catalog (
    asset_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    symbol TEXT,
    asset_type TEXT,
    exchange TEXT,
    country TEXT,
    currency TEXT,
    data_origin TEXT
);
CREATE TABLE IF NOT EXISTS dataset_manifests (
    asset_id TEXT PRIMARY KEY,
    dataset_hash TEXT,
    candle_count INTEGER,
    seed INTEGER,
    generator_version TEXT,
    generated_at TEXT,
    manifest_json TEXT
);
CREATE TABLE IF NOT EXISTS profile_versions (
    asset_id TEXT NOT NULL,
    profile_version INTEGER NOT NULL,
    analysis_version TEXT,
    dataset_hash TEXT,
    status TEXT,
    created_at TEXT,
    profile_path TEXT,
    PRIMARY KEY (asset_id, profile_version)
);
CREATE TABLE IF NOT EXISTS analysis_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id TEXT NOT NULL,
    dataset_hash TEXT,
    analysis_version TEXT,
    started_at TEXT,
    finished_at TEXT,
    status TEXT,
    detail_json TEXT
);
CREATE TABLE IF NOT EXISTS pattern_index (
    asset_id TEXT NOT NULL,
    pattern_id TEXT NOT NULL,
    name TEXT,
    category TEXT,
    status TEXT,
    holdout_mean_forward_return REAL,
    PRIMARY KEY (asset_id, pattern_id)
);
CREATE TABLE IF NOT EXISTS research_experiments_index (
    asset_id TEXT NOT NULL,
    experiment_id TEXT NOT NULL,
    strategy_name TEXT,
    status TEXT,
    mean_mae REAL,
    PRIMARY KEY (asset_id, experiment_id)
);
CREATE INDEX IF NOT EXISTS idx_profile_versions_asset ON profile_versions(asset_id);
CREATE INDEX IF NOT EXISTS idx_analysis_runs_asset ON analysis_runs(asset_id);
"""


class AssetIntelligenceStore:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        parent = os.path.dirname(os.path.abspath(db_path))
        os.makedirs(parent, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def upsert_catalog(self, assets: list[dict]) -> None:
        with self._connect() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO asset_catalog VALUES (?,?,?,?,?,?,?,?)",
                [
                    (a["asset_id"], a.get("display_name"), a.get("symbol"), a.get("asset_type"),
                     a.get("exchange"), a.get("country"), a.get("currency"), a.get("data_origin"))
                    for a in assets
                ],
            )

    def upsert_manifest(self, asset_id: str, manifest: dict) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO dataset_manifests VALUES (?,?,?,?,?,?,?)",
                (asset_id, manifest.get("dataset_hash"), manifest.get("candle_count"),
                 manifest.get("seed"), manifest.get("generator_version"),
                 manifest.get("generated_at"), json.dumps(manifest)),
            )

    def record_profile_version(self, asset_id: str, profile_doc: dict, profile_path: str) -> None:
        meta = profile_doc.get("profile_metadata", {})
        prov = profile_doc.get("provenance", {})
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO profile_versions VALUES (?,?,?,?,?,?,?)",
                (asset_id, int(meta.get("profile_version", 1)), meta.get("analysis_version"),
                 prov.get("dataset_hash"), meta.get("status"), meta.get("created_at"), profile_path),
            )

    def record_analysis_run(self, asset_id: str, dataset_hash: str | None, analysis_version: str,
                            started_at: str, finished_at: str, status: str, detail: dict) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO analysis_runs (asset_id, dataset_hash, analysis_version, started_at, finished_at, status, detail_json) VALUES (?,?,?,?,?,?,?)",
                (asset_id, dataset_hash, analysis_version, started_at, finished_at, status, json.dumps(detail)),
            )

    def index_patterns(self, asset_id: str, patterns: list[dict]) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM pattern_index WHERE asset_id = ?", (asset_id,))
            conn.executemany(
                "INSERT OR REPLACE INTO pattern_index VALUES (?,?,?,?,?,?)",
                [
                    (asset_id, p["pattern_id"], p.get("name"), p.get("category"), p.get("status"),
                     p.get("evaluation", {}).get("holdout_forward_return_mean"))
                    for p in patterns
                ],
            )

    def index_experiments(self, asset_id: str, experiments: list[dict]) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM research_experiments_index WHERE asset_id = ?", (asset_id,))
            conn.executemany(
                "INSERT OR REPLACE INTO research_experiments_index VALUES (?,?,?,?,?)",
                [
                    (asset_id, e["experiment_id"], e.get("strategy_name"), e.get("status"),
                     (e.get("results") or {}).get("mean_mae"))
                    for e in experiments
                ],
            )

    def profile_status(self, asset_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM profile_versions WHERE asset_id = ? ORDER BY profile_version DESC LIMIT 1",
                (asset_id,),
            ).fetchone()
            manifest_row = conn.execute(
                "SELECT dataset_hash, candle_count, generated_at FROM dataset_manifests WHERE asset_id = ?",
                (asset_id,),
            ).fetchone()
        if row is None and manifest_row is None:
            return None
        return {
            "profile_version": row["profile_version"] if row else None,
            "analysis_version": row["analysis_version"] if row else None,
            "dataset_hash": row["dataset_hash"] if row else (manifest_row["dataset_hash"] if manifest_row else None),
            "status": row["status"] if row else "dataset_only",
            "profile_created_at": row["created_at"] if row else None,
            "candle_count": manifest_row["candle_count"] if manifest_row else None,
            "dataset_generated_at": manifest_row["generated_at"] if manifest_row else None,
        }
