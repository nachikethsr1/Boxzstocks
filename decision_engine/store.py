"""DecisionHistoryStore (V1.6 §7/§8, Stage 5).

Append-only decision records in the canonical SQLite DB (``decision_*``
tables). Historical decisions are never overwritten: deterministic IDs make
replays idempotent (insert-or-ignore), and outcome evaluations live in a
separate append-only table linked by decision ID. The single mutable table
is ``decision_state`` (current simulated state per instrument) — history
itself is immutable.
"""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timezone

_SCHEMA = """
CREATE TABLE IF NOT EXISTS decision_observations (
    observation_id TEXT PRIMARY KEY, instrument TEXT NOT NULL, source TEXT,
    kind TEXT, event_ts INTEGER NOT NULL, receive_ts INTEGER,
    classification TEXT, price REAL, quality TEXT, payload_json TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_dobs_inst ON decision_observations(instrument, event_ts);
CREATE TABLE IF NOT EXISTS decision_snapshots (
    snapshot_id TEXT PRIMARY KEY, instrument TEXT NOT NULL, ts INTEGER NOT NULL,
    bar_index INTEGER, timeframe TEXT, warmup_complete INTEGER,
    values_json TEXT NOT NULL, cross_json TEXT, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_dsnap_inst ON decision_snapshots(instrument, ts);
CREATE TABLE IF NOT EXISTS decision_records (
    decision_id TEXT PRIMARY KEY, instrument TEXT NOT NULL, ts INTEGER NOT NULL,
    observation_id TEXT, snapshot_id TEXT, decision TEXT NOT NULL,
    state_before TEXT NOT NULL, state_after TEXT NOT NULL,
    score REAL, confidence REAL, uncertainty REAL, condition TEXT,
    scenarios_json TEXT, votes_json TEXT, explanation_json TEXT,
    model_version TEXT, policy_version TEXT, policy_json TEXT,
    source TEXT, quality TEXT, experiment_id TEXT,
    evaluation_status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_drec_inst ON decision_records(instrument, ts);
CREATE INDEX IF NOT EXISTS idx_drec_dec ON decision_records(decision, ts);
CREATE TABLE IF NOT EXISTS decision_evaluations (
    eval_id TEXT PRIMARY KEY, decision_id TEXT NOT NULL, horizon INTEGER NOT NULL,
    realized_bucket TEXT, realized_log_return REAL, directional_correct INTEGER,
    scenario_brier REAL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_deval_dec ON decision_evaluations(decision_id);
CREATE TABLE IF NOT EXISTS decision_state (
    instrument TEXT PRIMARY KEY, state TEXT NOT NULL,
    last_decision_id TEXT, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS decision_replays (
    replay_id TEXT PRIMARY KEY, symbol TEXT NOT NULL, timeframe TEXT NOT NULL,
    horizon INTEGER, dataset_hash TEXT, policy_json TEXT,
    counts_json TEXT, metrics_json TEXT, status TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS decision_policies (
    policy_key TEXT PRIMARY KEY, policy_version TEXT, config_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def decision_id(instrument: str, ts: int, snapshot_id: str, state_before: str,
                policy_version: str, model_version: str) -> str:
    key = f"{instrument}|{ts}|{snapshot_id}|{state_before}|{policy_version}|{model_version}"
    return "DEC_" + hashlib.sha256(key.encode()).hexdigest()[:16].upper()


class DecisionStore:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._lock = threading.Lock()
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            conn.commit()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # --- state ---
    def get_state(self, instrument: str, default: str = "NO_POSITION") -> str:
        with self._connect() as conn:
            row = conn.execute("SELECT state FROM decision_state WHERE instrument=?",
                               (instrument,)).fetchone()
        return row["state"] if row else default

    def set_state(self, instrument: str, state: str, last_decision_id: str | None) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO decision_state VALUES (?,?,?,?) "
                "ON CONFLICT(instrument) DO UPDATE SET state=excluded.state, "
                "last_decision_id=excluded.last_decision_id, updated_at=excluded.updated_at",
                (instrument, state, last_decision_id, _now()))
            conn.commit()

    # --- observations / snapshots ---
    def record_observation(self, obs: dict) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO decision_observations VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (obs["observation_id"], obs["instrument"], obs.get("source"), obs.get("kind"),
                 int(obs["event_ts"]), int(obs.get("receive_ts", obs["event_ts"])),
                 obs.get("classification", "new"), obs.get("price"), obs.get("quality"),
                 json.dumps(obs, default=str), _now()))
            conn.commit()
            return cur.rowcount == 1

    def latest_observation(self, instrument: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM decision_observations WHERE instrument=? "
                "ORDER BY event_ts DESC LIMIT 1", (instrument,)).fetchone()
        return json.loads(row["payload_json"]) if row else None

    def record_snapshot(self, snap: dict) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO decision_snapshots VALUES (?,?,?,?,?,?,?,?,?)",
                (snap["snapshot_id"], snap["instrument"], int(snap["ts"]),
                 int(snap.get("bar_index", -1)), snap.get("timeframe"),
                 1 if snap.get("warmup_complete") else 0,
                 json.dumps(snap.get("values") or {}, default=str),
                 json.dumps(snap.get("cross_context"), default=str), _now()))
            conn.commit()
            return cur.rowcount == 1

    def get_snapshot(self, snapshot_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM decision_snapshots WHERE snapshot_id=?",
                               (snapshot_id,)).fetchone()
        if row is None:
            return None
        out = dict(row)
        out["values"] = json.loads(out.pop("values_json") or "{}")
        out["cross_context"] = json.loads(out.pop("cross_json") or "null")
        out["warmup_complete"] = bool(out["warmup_complete"])
        return out

    # --- decisions ---
    def record_decision(self, rec: dict) -> bool:
        """Insert-or-ignore by deterministic ID. True if newly created."""
        with self._lock, self._connect() as conn:
            columns = ("decision_id, instrument, ts, observation_id, snapshot_id, decision, "
                       "state_before, state_after, score, confidence, uncertainty, condition, "
                       "scenarios_json, votes_json, explanation_json, model_version, "
                       "policy_version, policy_json, source, quality, experiment_id, "
                       "evaluation_status, created_at")
            n_cols = len(columns.split(","))
            cur = conn.execute(
                f"INSERT OR IGNORE INTO decision_records ({columns}) VALUES ({', '.join(['?'] * n_cols)})",
                (rec["decision_id"], rec["instrument"], int(rec["ts"]),
                 rec.get("observation_id"), rec.get("snapshot_id"), rec["decision"],
                 rec["state_before"], rec["state_after"], rec.get("score"),
                 rec.get("confidence"), rec.get("uncertainty"), rec.get("condition"),
                 json.dumps(rec.get("scenarios"), default=str),
                 json.dumps(rec.get("votes"), default=str),
                 json.dumps(rec.get("explanation"), default=str),
                 rec.get("model_version"), rec.get("policy_version"),
                 json.dumps(rec.get("policy") or {}, default=str),
                 rec.get("source"), rec.get("quality"), rec.get("experiment_id"),
                 rec.get("evaluation_status", "pending"), _now()))
            conn.commit()
            return cur.rowcount == 1

    def get_decision(self, decision_id_: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM decision_records WHERE decision_id=?",
                               (decision_id_,)).fetchone()
        if row is None:
            return None
        return self._hydrate(dict(row))

    @staticmethod
    def _hydrate(out: dict) -> dict:
        for key, json_key in (("scenarios", "scenarios_json"), ("votes", "votes_json"),
                              ("explanation", "explanation_json"), ("policy", "policy_json")):
            raw = out.pop(json_key, None)
            try:
                out[key] = json.loads(raw) if raw else None
            except Exception:  # noqa: BLE001
                out[key] = None
        return out

    def list_decisions(self, instrument: str | None = None, decision: str | None = None,
                       limit: int = 100) -> list[dict]:
        q = "SELECT * FROM decision_records"
        clauses, params = [], []
        if instrument:
            clauses.append("instrument=?")
            params.append(instrument)
        if decision:
            clauses.append("decision=?")
            params.append(decision)
        if clauses:
            q += " WHERE " + " AND ".join(clauses)
        q += " ORDER BY ts DESC, created_at DESC LIMIT ?"
        params.append(int(limit))
        with self._connect() as conn:
            rows = conn.execute(q, params).fetchall()
        return [self._hydrate(dict(r)) for r in rows]

    def latest_decision(self, instrument: str | None = None) -> dict | None:
        rows = self.list_decisions(instrument=instrument, limit=1)
        return rows[0] if rows else None

    # --- evaluations ---
    def record_evaluation(self, decision_id_: str, horizon: int, bucket: str | None,
                          realized: float | None, directional_correct: bool | None,
                          brier: float | None) -> bool:
        eval_id = "DEVAL_" + hashlib.sha256(
            f"{decision_id_}|{horizon}".encode()).hexdigest()[:16].upper()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO decision_evaluations VALUES (?,?,?,?,?,?,?,?)",
                (eval_id, decision_id_, int(horizon), bucket, realized,
                 None if directional_correct is None else (1 if directional_correct else 0),
                 brier, _now()))
            conn.commit()
            return cur.rowcount == 1

    def evaluations_for(self, decision_id_: str) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM decision_evaluations WHERE decision_id=?",
                                (decision_id_,)).fetchall()
        return [dict(r) for r in rows]

    # --- replays & policies ---
    def record_replay(self, replay: dict) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO decision_replays VALUES (?,?,?,?,?,?,?,?,?,?)",
                (replay["replay_id"], replay["symbol"], replay["timeframe"],
                 replay.get("horizon"), replay.get("dataset_hash"),
                 json.dumps(replay.get("policy") or {}, default=str),
                 json.dumps(replay.get("counts") or {}, default=str),
                 json.dumps(replay.get("metrics") or {}, default=str),
                 replay.get("status", "ok"), _now()))
            conn.commit()
            return cur.rowcount == 1

    def latest_replay(self, symbol: str | None = None) -> dict | None:
        q = "SELECT * FROM decision_replays"
        params: list = []
        if symbol:
            q += " WHERE symbol=?"
            params.append(symbol)
        q += " ORDER BY created_at DESC LIMIT 1"
        with self._connect() as conn:
            row = conn.execute(q, params).fetchall()
        if not row:
            return None
        out = dict(row[0])
        for key, jk in (("policy", "policy_json"), ("counts", "counts_json"), ("metrics", "metrics_json")):
            raw = out.pop(jk, None)
            try:
                out[key] = json.loads(raw) if raw else None
            except Exception:  # noqa: BLE001
                out[key] = None
        return out

    def register_policy(self, policy: dict) -> str:
        key = hashlib.sha256(
            json.dumps(policy, sort_keys=True, default=str).encode()).hexdigest()[:16].upper()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO decision_policies VALUES (?,?,?,?)",
                (key, policy.get("policy_version"), json.dumps(policy, default=str), _now()))
            conn.commit()
        return key

    def list_policies(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM decision_policies ORDER BY created_at DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["config"] = json.loads(d.pop("config_json") or "{}")
            out.append(d)
        return out

    def counts(self) -> dict:
        with self._connect() as conn:
            out = {}
            for t in ("decision_observations", "decision_snapshots", "decision_records",
                      "decision_evaluations", "decision_replays"):
                try:
                    out[t] = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                except Exception:  # noqa: BLE001
                    out[t] = None
            return out
