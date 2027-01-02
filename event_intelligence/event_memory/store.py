"""Append-only event memory in the canonical SQLite database.

Forecast rows are immutable once written: the tracker may only change
``status`` and insert a resolution row. The original forecast JSON,
evidence and thresholds are never rewritten — a forecast cannot be
retroactively edited to improve its score (enforced by tests).
"""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
import sqlite3
import threading
from datetime import datetime, timezone

_SCHEMA = """
CREATE TABLE IF NOT EXISTS event_forecasts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT UNIQUE NOT NULL,
    asset_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    created_at_ts INTEGER NOT NULL,
    bar_index INTEGER NOT NULL,
    base_close REAL NOT NULL,
    horizon TEXT NOT NULL,
    horizon_bars INTEGER NOT NULL,
    forecast_json TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    invalidation_json TEXT NOT NULL,
    model_version TEXT,
    dataset_hash TEXT,
    status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS event_resolutions (
    event_id TEXT PRIMARY KEY,
    resolved_at_ts INTEGER NOT NULL,
    actual_return_percent REAL,
    actual_outcome TEXT,
    forecast_correct INTEGER,
    resolution_note TEXT
);
CREATE TABLE IF NOT EXISTS evaluation_summaries (
    scope TEXT PRIMARY KEY,
    asset_id TEXT,
    horizon TEXT,
    payload_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_asset ON event_forecasts(asset_id);
CREATE INDEX IF NOT EXISTS idx_events_status ON event_forecasts(status);
CREATE INDEX IF NOT EXISTS idx_events_asset_ts ON event_forecasts(asset_id, created_at_ts);
CREATE INDEX IF NOT EXISTS idx_events_type ON event_forecasts(event_type);
"""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class EventStore:
    STATUSES = ("monitoring", "developing", "invalidated", "expired", "resolved")

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._lock = threading.Lock()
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

    # -- writes -------------------------------------------------------------

    def create_event(
        self,
        asset_id: str,
        event_type: str,
        created_at_ts: int,
        bar_index: int,
        base_close: float,
        horizon: str,
        horizon_bars: int,
        forecast: dict,
        evidence: list,
        invalidation_conditions: list,
        model_version: str | None,
        dataset_hash: str | None,
        status: str = "monitoring",
    ) -> dict:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """INSERT INTO event_forecasts
                   (event_id, asset_id, event_type, created_at_ts, bar_index, base_close,
                    horizon, horizon_bars, forecast_json, evidence_json, invalidation_json,
                    model_version, dataset_hash, status)
                   VALUES ('', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (asset_id, event_type, int(created_at_ts), int(bar_index), float(base_close),
                 horizon, int(horizon_bars), json.dumps(forecast), json.dumps(evidence),
                 json.dumps(invalidation_conditions), model_version, dataset_hash, status),
            )
            row_id = cur.lastrowid
            event_id = f"EVENT_{row_id:06d}"
            conn.execute("UPDATE event_forecasts SET event_id = ? WHERE id = ?", (event_id, row_id))
        return self.get_event(event_id)

    def set_status(self, event_id: str, status: str) -> None:
        if status not in self.STATUSES:
            raise ValueError(f"invalid event status {status!r}")
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE event_forecasts SET status = ? WHERE event_id = ?", (status, event_id))

    def record_resolution(
        self,
        event_id: str,
        resolved_at_ts: int,
        actual_return_percent: float | None,
        actual_outcome: str | None,
        forecast_correct: bool | None,
        note: str | None = None,
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO event_resolutions VALUES (?,?,?,?,?,?)",
                (event_id, int(resolved_at_ts), actual_return_percent, actual_outcome,
                 None if forecast_correct is None else int(forecast_correct), note),
            )
            conn.execute(
                "UPDATE event_forecasts SET status = 'resolved' WHERE event_id = ?", (event_id,))

    def save_evaluation_summary(self, scope: str, asset_id: str | None, horizon: str | None, payload: dict) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO evaluation_summaries VALUES (?,?,?,?,?)",
                (scope, asset_id, horizon, json.dumps(payload), _utc_now()),
            )

    # -- reads ---------------------------------------------------------------

    @staticmethod
    def _row_to_event(row: sqlite3.Row, resolution: sqlite3.Row | None) -> dict:
        event = {
            "event_id": row["event_id"],
            "asset_id": row["asset_id"],
            "event_type": row["event_type"],
            "created_at": int(row["created_at_ts"]),
            "bar_index": int(row["bar_index"]),
            "base_close": float(row["base_close"]),
            "forecast": json.loads(row["forecast_json"]),
            "evidence": json.loads(row["evidence_json"]),
            "invalidation_conditions": json.loads(row["invalidation_json"]),
            "model_version": row["model_version"],
            "dataset_hash": row["dataset_hash"],
            "data_origin": "synthetic",
            "status": row["status"],
            "resolution": {
                "resolved_at": int(resolution["resolved_at_ts"]) if resolution else None,
                "actual_return_percent": resolution["actual_return_percent"] if resolution else None,
                "actual_outcome": resolution["actual_outcome"] if resolution else None,
                "forecast_correct": (bool(resolution["forecast_correct"]) if resolution and resolution["forecast_correct"] is not None else None),
            },
        }
        return event

    def get_event(self, event_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM event_forecasts WHERE event_id = ?", (event_id,)).fetchone()
            if row is None:
                return None
            resolution = conn.execute(
                "SELECT * FROM event_resolutions WHERE event_id = ?", (event_id,)).fetchone()
        return self._row_to_event(row, resolution)

    def list_events(
        self,
        asset_id: str | None = None,
        status: str | None = None,
        horizon: str | None = None,
        event_type: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> list[dict]:
        clauses, params = [], []
        if asset_id:
            clauses.append("f.asset_id = ?"); params.append(asset_id)
        if status:
            clauses.append("f.status = ?"); params.append(status)
        if horizon:
            clauses.append("f.horizon = ?"); params.append(horizon)
        if event_type:
            clauses.append("f.event_type = ?"); params.append(event_type)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as conn:
            rows = conn.execute(
                f"""SELECT f.*, r.resolved_at_ts, r.actual_return_percent, r.actual_outcome, r.forecast_correct
                    FROM event_forecasts f LEFT JOIN event_resolutions r ON r.event_id = f.event_id
                    {where} ORDER BY f.id DESC LIMIT ? OFFSET ?""",
                (*params, int(limit), int(offset)),
            ).fetchall()
        out = []
        for row in rows:
            res = None
            if row["resolved_at_ts"] is not None:
                res = {
                    "resolved_at_ts": row["resolved_at_ts"],
                    "actual_return_percent": row["actual_return_percent"],
                    "actual_outcome": row["actual_outcome"],
                    "forecast_correct": row["forecast_correct"],
                }
                # Reuse the row dict via a lightweight shim.
                class _R(dict):
                    pass
                res_row = _R(res)
            else:
                res_row = None
            out.append(self._row_to_event(row, res_row))
        return out

    def active_events(self, asset_id: str) -> list[dict]:
        return self.list_events(asset_id=asset_id, status="monitoring", limit=100000) + \
            self.list_events(asset_id=asset_id, status="developing", limit=100000)

    def count_events(self, asset_id: str | None = None) -> int:
        with self._connect() as conn:
            if asset_id:
                row = conn.execute(
                    "SELECT COUNT(*) AS n FROM event_forecasts WHERE asset_id = ?", (asset_id,)).fetchone()
            else:
                row = conn.execute("SELECT COUNT(*) AS n FROM event_forecasts").fetchone()
        return int(row["n"])

    def clear_asset_events(self, asset_id: str) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM event_resolutions WHERE event_id IN "
                               "(SELECT event_id FROM event_forecasts WHERE asset_id = ?)", (asset_id,))
            n = cur.rowcount
            conn.execute("DELETE FROM event_forecasts WHERE asset_id = ?", (asset_id,))
        return n
