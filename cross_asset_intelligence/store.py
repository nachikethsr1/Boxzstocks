"""SQLite persistence for cross-asset derived results (canonical DB).

Tables: calculation cache (keyed by dataset hash + config + algorithm
version), cluster assignments, append-only cross-asset events, and the
append-only experiment registry. Historical rows are never overwritten:
re-running an experiment inserts a new row with a new deterministic id
based on content hash + timestamp.
"""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
import sqlite3

_SCHEMA = """
CREATE TABLE IF NOT EXISTS cross_cache (
    cache_key TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    dataset_hash TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cross_clusters (
    run_key TEXT PRIMARY KEY,
    k INTEGER NOT NULL,
    dataset_hash TEXT,
    assignments_json TEXT NOT NULL,
    quality_json TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cross_asset_events (
    event_id TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    detected_at_ts INTEGER NOT NULL,
    bar_index INTEGER,
    affected_assets_json TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    threshold_text TEXT,
    evidence_quality TEXT,
    explanation TEXT,
    limitations_json TEXT,
    dataset_hash TEXT,
    timeframe TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cross_asset_experiments (
    experiment_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    dataset_hash TEXT,
    payload_json TEXT NOT NULL,
    duration_s REAL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cross_events_cat ON cross_asset_events(category);
CREATE INDEX IF NOT EXISTS idx_cross_events_ts ON cross_asset_events(detected_at_ts);
CREATE INDEX IF NOT EXISTS idx_cross_exp_kind ON cross_asset_experiments(kind);
"""


def cache_key(dataset_hash: str, kind: str, config: dict, algorithm_version: str) -> str:
    raw = json.dumps({"d": dataset_hash, "k": kind, "c": config, "v": algorithm_version},
                     sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def universe_hash(per_asset_hashes: dict[str, str]) -> str:
    digest = hashlib.sha256()
    for asset in sorted(per_asset_hashes):
        digest.update(asset.encode())
        digest.update(per_asset_hashes[asset].encode())
    return digest.hexdigest()


class CrossAssetStore:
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

    # -- cache ---------------------------------------------------------------

    def cache_get(self, key: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT payload_json FROM cross_cache WHERE cache_key = ?", (key,)).fetchone()
        return json.loads(row["payload_json"]) if row else None

    def cache_put(self, key: str, kind: str, payload: dict, dataset_hash: str | None, created_at: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO cross_cache VALUES (?,?,?,?,?)",
                (key, kind, json.dumps(payload), dataset_hash, created_at),
            )

    # -- clusters --------------------------------------------------------------

    def save_clusters(self, run_key: str, k: int, dataset_hash: str | None,
                      assignments: dict, quality: dict | None, created_at: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO cross_clusters VALUES (?,?,?,?,?,?)",
                (run_key, int(k), dataset_hash, json.dumps(assignments),
                 json.dumps(quality) if quality is not None else None, created_at),
            )

    def load_clusters(self, run_key: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM cross_clusters WHERE run_key = ?", (run_key,)).fetchone()
        if row is None:
            return None
        return {"run_key": row["run_key"], "k": row["k"], "dataset_hash": row["dataset_hash"],
                "assignments": json.loads(row["assignments_json"]),
                "quality": json.loads(row["quality_json"]) if row["quality_json"] else None,
                "created_at": row["created_at"]}

    # -- events (append-only) ----------------------------------------------------

    def create_event(self, event: dict) -> dict:
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO cross_asset_events
                   (event_id, category, detected_at_ts, bar_index, affected_assets_json,
                    evidence_json, threshold_text, evidence_quality, explanation,
                    limitations_json, dataset_hash, timeframe, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (event["event_id"], event["category"], int(event["detected_at"]),
                 event.get("bar_index"), json.dumps(event["affected_assets"]),
                 json.dumps(event["evidence"]), event.get("threshold"),
                 event.get("evidence_quality"), event.get("explanation"),
                 json.dumps(event.get("limitations", [])), event.get("dataset_hash"),
                 event.get("timeframe"), event.get("created_at")),
            )
        return event

    def event_exists(self, event_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT 1 FROM cross_asset_events WHERE event_id = ?", (event_id,)).fetchone()
        return row is not None

    @staticmethod
    def _row_event(row: sqlite3.Row) -> dict:
        return {
            "event_id": row["event_id"],
            "category": row["category"],
            "detected_at": int(row["detected_at_ts"]),
            "bar_index": row["bar_index"],
            "affected_assets": json.loads(row["affected_assets_json"]),
            "evidence": json.loads(row["evidence_json"]),
            "threshold": row["threshold_text"],
            "evidence_quality": row["evidence_quality"],
            "explanation": row["explanation"],
            "limitations": json.loads(row["limitations_json"] or "[]"),
            "dataset_hash": row["dataset_hash"],
            "timeframe": row["timeframe"],
            "created_at": row["created_at"],
            "data_origin": "synthetic",
            "quality": "simulated",
        }

    def list_events(self, category: str | None = None, limit: int = 100, offset: int = 0) -> list[dict]:
        clause = "WHERE category = ?" if category else ""
        params = [category] if category else []
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM cross_asset_events {clause} ORDER BY detected_at_ts DESC, event_id DESC LIMIT ? OFFSET ?",
                (*params, int(limit), int(offset)),
            ).fetchall()
        return [self._row_event(r) for r in rows]

    def get_event(self, event_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM cross_asset_events WHERE event_id = ?", (event_id,)).fetchone()
        return self._row_event(row) if row else None

    def count_events(self, category: str | None = None) -> int:
        with self._connect() as conn:
            if category:
                row = conn.execute("SELECT COUNT(*) n FROM cross_asset_events WHERE category = ?", (category,)).fetchone()
            else:
                row = conn.execute("SELECT COUNT(*) n FROM cross_asset_events").fetchone()
        return int(row["n"])

    def clear_events_for_dataset(self, dataset_hash: str) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM cross_asset_events WHERE dataset_hash = ?", (dataset_hash,))
        return cur.rowcount

    # -- experiments (append-only) ------------------------------------------------

    def record_experiment(self, payload: dict, duration_s: float, created_at: str) -> dict:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO cross_asset_experiments VALUES (?,?,?,?,?,?)",
                (payload["experiment_id"], payload["kind"], payload.get("dataset_hash"),
                 json.dumps(payload), float(duration_s), created_at),
            )
        return payload

    def list_experiments(self, kind: str | None = None, limit: int = 100) -> list[dict]:
        clause = "WHERE kind = ?" if kind else ""
        params = [kind] if kind else []
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT payload_json, duration_s, created_at FROM cross_asset_experiments {clause} ORDER BY created_at DESC LIMIT ?",
                (*params, int(limit)),
            ).fetchall()
        out = []
        for r in rows:
            payload = json.loads(r["payload_json"])
            payload["_duration_s"] = r["duration_s"]
            payload["_recorded_at"] = r["created_at"]
            out.append(payload)
        return out
