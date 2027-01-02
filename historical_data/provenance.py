"""Provenance store and licensing gates (V1.8 §8).

Every ingested record retains: provider, original provider instrument ID,
source reference, retrieval timestamp, original timestamp (raw + normalized),
timezone/convention, adjustment status, dataset classification (A/B/C/…),
licensing status, and a content hash used for duplicate/conflict detection.

Gate semantics (conservative, documented):
- ``training`` purpose: allowed only when the provider's licensing status is
  ``EXPLICITLY_ALLOWED`` or a recorded approval covers ``training``.
- Ingest/replay purposes: denied for ``not_configured`` providers and for
  ``EXPLICITLY_PROHIBITED`` providers (unless an approval covers the
  purpose); ``UNCLEAR``/``NOT_DOCUMENTED`` providers may ingest for
  replay/research with the unverified status recorded — the training gate
  stays closed for them regardless.
Every decision is persisted in ``gate_decisions``.
"""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import sqlite3
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

from historical_data.adapters import AdapterRegistry, LicensingStatus

_SCHEMA = """
CREATE TABLE IF NOT EXISTS record_provenance (
    provider_id TEXT NOT NULL,
    instrument_id TEXT NOT NULL,
    engine_symbol TEXT NOT NULL,
    provider_symbol TEXT NOT NULL,
    exchange_code TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    ts INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    source_ref TEXT NOT NULL DEFAULT '',
    retrieved_at INTEGER NOT NULL,
    original_ts_raw TEXT NOT NULL DEFAULT '',
    timezone TEXT NOT NULL DEFAULT 'UTC',
    adjustment_status TEXT NOT NULL DEFAULT 'unknown',
    dataset_classification TEXT NOT NULL DEFAULT 'unknown',
    licensing_status TEXT NOT NULL DEFAULT 'NOT_DOCUMENTED',
    batch_id TEXT NOT NULL DEFAULT '',
    ingestion_run_id TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (provider_id, instrument_id, timeframe, ts)
);
CREATE TABLE IF NOT EXISTS quarantine (
    qid INTEGER PRIMARY KEY AUTOINCREMENT,
    ingestion_run_id TEXT NOT NULL DEFAULT '',
    batch_id TEXT NOT NULL DEFAULT '',
    stage TEXT NOT NULL,
    reason TEXT NOT NULL,
    record_json TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS ingestion_runs (
    run_id TEXT PRIMARY KEY,
    provider_id TEXT NOT NULL,
    instrument_id TEXT NOT NULL DEFAULT '',
    timeframe TEXT NOT NULL DEFAULT '',
    purpose TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,  -- running | completed | failed | rejected_gate | interrupted
    started_at INTEGER NOT NULL,
    finished_at INTEGER,
    request_json TEXT NOT NULL DEFAULT '{}',
    stats_json TEXT NOT NULL DEFAULT '{}',
    cursor_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS engine_symbols (
    instrument_id TEXT PRIMARY KEY,
    engine_symbol TEXT NOT NULL UNIQUE,
    provider_symbol TEXT NOT NULL DEFAULT '',
    exchange_code TEXT NOT NULL DEFAULT '',
    minted_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS licensing_approvals (
    provider_id TEXT NOT NULL,
    scope TEXT NOT NULL,
    approved_by TEXT NOT NULL DEFAULT '',
    approved_at INTEGER NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (provider_id, scope)
);
CREATE TABLE IF NOT EXISTS gate_decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    provider_id TEXT NOT NULL,
    purpose TEXT NOT NULL,
    allowed INTEGER NOT NULL,
    licensing_status TEXT NOT NULL,
    reason TEXT NOT NULL,
    run_id TEXT NOT NULL DEFAULT '',
    decided_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS adjusted_candles (
    engine_symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    ts INTEGER NOT NULL,
    open REAL NOT NULL,
    high REAL NOT NULL,
    low REAL NOT NULL,
    close REAL NOT NULL,
    volume REAL NOT NULL,
    cumulative_factor REAL NOT NULL,
    PRIMARY KEY (engine_symbol, timeframe, ts)
);
CREATE TABLE IF NOT EXISTS adjustment_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL,
    instrument_id TEXT NOT NULL DEFAULT '',
    engine_symbol TEXT NOT NULL DEFAULT '',
    event_type TEXT NOT NULL,
    ex_ts INTEGER,
    factor_before REAL NOT NULL,
    factor_after REAL NOT NULL,
    method TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS conflict_resolutions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    instrument_id TEXT NOT NULL,
    engine_symbol TEXT NOT NULL DEFAULT '',
    timeframe TEXT NOT NULL,
    ts INTEGER NOT NULL,
    winner_provider TEXT NOT NULL,
    loser_providers TEXT NOT NULL DEFAULT '',
    policy TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    ingestion_run_id TEXT NOT NULL DEFAULT '',
    decided_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS validation_runs (
    run_id TEXT PRIMARY KEY,
    started_at INTEGER NOT NULL,
    finished_at INTEGER,
    status TEXT NOT NULL,
    summary_json TEXT NOT NULL DEFAULT '{}',
    results_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_provenance_inst_tf ON record_provenance(instrument_id, timeframe);
CREATE INDEX IF NOT EXISTS idx_provenance_inst_tf_ts ON record_provenance(instrument_id, timeframe, ts);
"""


def content_hash(provider_id, instrument_id, timeframe, ts, o, h, l, c, v) -> str:
    canonical = "|".join([
        str(provider_id), str(instrument_id), str(timeframe), str(int(ts)),
        repr(float(o)), repr(float(h)), repr(float(l)), repr(float(c)), repr(float(v)),
    ])
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _now(now_ts: int | None) -> int:
    return int(time.time()) if now_ts is None else int(now_ts)


class ProvenanceStore:
    """SQLite sidecar store: record provenance, quarantine, ingestion runs
    (resume cursors), engine-symbol registry, licensing approvals/decisions,
    and the separate adjusted-candle series + audit trail."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._lock = threading.Lock()
        parent = Path(db_path).expanduser().resolve().parent
        parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            conn.commit()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=30)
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

    # -- record provenance ---------------------------------------------------

    def get_existing(self, provider_id, instrument_id, timeframe, ts) -> dict | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM record_provenance WHERE provider_id=? AND instrument_id=? "
                "AND timeframe=? AND ts=?",
                (provider_id, instrument_id, timeframe, int(ts)),
            ).fetchone()
        return dict(row) if row else None

    def insert_provenance(self, rows: list[dict]) -> int:
        if not rows:
            return 0
        sql = (
            "INSERT INTO record_provenance (provider_id, instrument_id, engine_symbol, "
            "provider_symbol, exchange_code, timeframe, ts, content_hash, source_ref, "
            "retrieved_at, original_ts_raw, timezone, adjustment_status, "
            "dataset_classification, licensing_status, batch_id, ingestion_run_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
        )
        params = [
            (
                r["provider_id"], r["instrument_id"], r["engine_symbol"],
                r["provider_symbol"], r["exchange_code"], r["timeframe"], int(r["ts"]),
                r["content_hash"], r.get("source_ref", ""), int(r["retrieved_at"]),
                str(r.get("original_ts_raw", "")), r.get("timezone", "UTC"),
                r.get("adjustment_status", "unknown"),
                r.get("dataset_classification", "unknown"),
                r.get("licensing_status", "NOT_DOCUMENTED"),
                r.get("batch_id", ""), r.get("ingestion_run_id", ""),
            )
            for r in rows
        ]
        with self._lock, self._connect() as conn:
            conn.executemany(sql, params)
            conn.commit()
        return len(rows)

    def provenance_for(self, instrument_id: str, timeframe: str, limit: int = 5) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM record_provenance WHERE instrument_id=? AND timeframe=? "
                "ORDER BY ts LIMIT ?",
                (instrument_id, timeframe, int(limit)),
            ).fetchall()
        return [dict(r) for r in rows]

    # -- V1.9 D5/D6 helpers ----------------------------------------------------

    def adjustment_statuses(self, instrument_id: str, timeframe: str) -> set[str]:
        """Distinct *known* adjustment bases already stored for one
        instrument/timeframe ('unknown' excluded — it asserts nothing)."""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT adjustment_status FROM record_provenance "
                "WHERE instrument_id=? AND timeframe=? AND adjustment_status != 'unknown' "
                "AND adjustment_status != ''",
                (instrument_id, timeframe),
            ).fetchall()
        return {r[0] for r in rows}

    def provenance_at(self, instrument_id: str, timeframe: str, ts: int) -> list[dict]:
        """All providers' provenance rows for one bar (any provider). Used to
        identify the stored bar's author(s) during conflict resolution."""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM record_provenance WHERE instrument_id=? AND timeframe=? AND ts=?",
                (instrument_id, timeframe, int(ts)),
            ).fetchall()
        return [dict(r) for r in rows]

    # -- conflict resolutions (V1.9 D6) -----------------------------------------

    def add_conflict_resolution(self, instrument_id: str, engine_symbol: str,
                                timeframe: str, ts: int, winner_provider: str,
                                loser_providers: str, policy: str, detail: str = "",
                                ingestion_run_id: str = "", now_ts: int | None = None) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO conflict_resolutions (instrument_id, engine_symbol, timeframe, "
                "ts, winner_provider, loser_providers, policy, detail, ingestion_run_id, "
                "decided_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (instrument_id, engine_symbol, timeframe, int(ts), winner_provider,
                 loser_providers, policy, detail, ingestion_run_id, _now(now_ts)),
            )
            conn.commit()
            return int(cur.lastrowid)

    def conflict_resolutions(self, limit: int = 50) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM conflict_resolutions ORDER BY id DESC LIMIT ?", (int(limit),)
            ).fetchall()
        return [dict(r) for r in rows]

    # -- validation runs (V1.9 Stage 9 persistence) ------------------------------

    def start_validation_run(self, now_ts: int | None = None) -> str:
        run_id = "VAL_" + uuid.uuid4().hex[:16].upper()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO validation_runs (run_id, started_at, status) VALUES (?,?,?)",
                (run_id, _now(now_ts), "running"),
            )
            conn.commit()
        return run_id

    def finish_validation_run(self, run_id: str, status: str, summary: dict,
                              results: dict, now_ts: int | None = None) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE validation_runs SET finished_at=?, status=?, summary_json=?, "
                "results_json=? WHERE run_id=?",
                (_now(now_ts), status, json.dumps(summary, sort_keys=True, default=str),
                 json.dumps(results, sort_keys=True, default=str), run_id),
            )
            conn.commit()

    def latest_validation_run(self) -> dict | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM validation_runs WHERE status != 'running' "
                "ORDER BY started_at DESC LIMIT 1"
            ).fetchone()
        if row is None:
            return None
        out = dict(row)
        for key in ("summary_json", "results_json"):
            try:
                out[key[:-5]] = json.loads(out.pop(key) or "{}")
            except (TypeError, json.JSONDecodeError):
                out[key[:-5]] = {}
        return out

    # -- quarantine ------------------------------------------------------------

    def add_quarantine(self, stage: str, reason: str, record: dict,
                       ingestion_run_id: str = "", batch_id: str = "",
                       now_ts: int | None = None) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO quarantine (ingestion_run_id, batch_id, stage, reason, "
                "record_json, created_at) VALUES (?,?,?,?,?,?)",
                (ingestion_run_id, batch_id, stage, reason,
                 json.dumps(record, sort_keys=True, default=str), _now(now_ts)),
            )
            conn.commit()
            return int(cur.lastrowid)

    def quarantine_summary(self) -> dict:
        with self._lock, self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM quarantine").fetchone()[0]
            by_reason = conn.execute(
                "SELECT reason, COUNT(*) AS n FROM quarantine GROUP BY reason ORDER BY n DESC"
            ).fetchall()
        return {
            "total": int(total),
            "by_reason": {r["reason"]: int(r["n"]) for r in by_reason},
        }

    # -- ingestion runs / resume ----------------------------------------------

    def start_run(self, provider_id: str, instrument_id: str, timeframe: str,
                  purpose: str, request: dict, now_ts: int | None = None) -> str:
        run_id = "RUN_" + uuid.uuid4().hex[:16].upper()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO ingestion_runs (run_id, provider_id, instrument_id, "
                "timeframe, purpose, status, started_at, request_json) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (run_id, provider_id, instrument_id, timeframe, purpose,
                 "running", _now(now_ts), json.dumps(request, sort_keys=True, default=str)),
            )
            conn.commit()
        return run_id

    def update_run(self, run_id: str, status: str | None = None,
                   stats: dict | None = None, cursor: dict | None = None,
                   finished: bool = False, now_ts: int | None = None) -> None:
        assignments, params = [], []
        if status is not None:
            assignments.append("status=?")
            params.append(status)
        if stats is not None:
            assignments.append("stats_json=?")
            params.append(json.dumps(stats, sort_keys=True, default=str))
        if cursor is not None:
            assignments.append("cursor_json=?")
            params.append(json.dumps(cursor, sort_keys=True, default=str))
        if finished:
            assignments.append("finished_at=?")
            params.append(_now(now_ts))
        if not assignments:
            return
        params.append(run_id)
        with self._lock, self._connect() as conn:
            conn.execute(
                f"UPDATE ingestion_runs SET {', '.join(assignments)} WHERE run_id=?", params
            )
            conn.commit()

    def get_run(self, run_id: str) -> dict | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM ingestion_runs WHERE run_id=?", (run_id,)
            ).fetchone()
        if row is None:
            return None
        out = dict(row)
        for key in ("request_json", "stats_json", "cursor_json"):
            try:
                out[key[:-5]] = json.loads(out.pop(key) or "{}")
            except (TypeError, json.JSONDecodeError):
                out[key[:-5]] = {}
        return out

    def list_runs(self, limit: int = 20) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT run_id, provider_id, instrument_id, timeframe, purpose, status, "
                "started_at, finished_at, stats_json FROM ingestion_runs "
                "ORDER BY started_at DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            try:
                item["stats"] = json.loads(item.pop("stats_json") or "{}")
            except (TypeError, json.JSONDecodeError):
                item["stats"] = {}
            out.append(item)
        return out

    def latest_incomplete_run(self, provider_id: str, instrument_id: str,
                              timeframe: str) -> dict | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT run_id FROM ingestion_runs WHERE provider_id=? AND instrument_id=? "
                "AND timeframe=? AND status='running' ORDER BY started_at DESC LIMIT 1",
                (provider_id, instrument_id, timeframe),
            ).fetchone()
        return self.get_run(row["run_id"]) if row else None

    # -- engine symbol registry (mapping-store back-end) -----------------------

    def get_engine_symbol(self, instrument_id: str) -> str | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT engine_symbol FROM engine_symbols WHERE instrument_id=?",
                (instrument_id,),
            ).fetchone()
        return row["engine_symbol"] if row else None

    def engine_symbol_owner(self, engine_symbol: str) -> str | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT instrument_id FROM engine_symbols WHERE engine_symbol=?",
                (engine_symbol,),
            ).fetchone()
        return row["instrument_id"] if row else None

    def put_engine_symbol(self, instrument_id: str, engine_symbol: str,
                          provider_symbol: str = "", exchange_code: str = "",
                          now_ts: int | None = None) -> None:
        existing = self.get_engine_symbol(instrument_id)
        if existing == engine_symbol:
            return
        if existing is not None:
            raise ValueError(f"{instrument_id!r} already minted as {existing!r}")
        owner = self.engine_symbol_owner(engine_symbol)
        if owner is not None and owner != instrument_id:
            raise ValueError(f"engine symbol {engine_symbol!r} already owned by {owner!r}")
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO engine_symbols (instrument_id, engine_symbol, provider_symbol, "
                "exchange_code, minted_at) VALUES (?,?,?,?,?)",
                (instrument_id, engine_symbol, provider_symbol, exchange_code, _now(now_ts)),
            )
            conn.commit()

    def list_engine_symbols(self) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM engine_symbols ORDER BY instrument_id").fetchall()
        return [dict(r) for r in rows]

    # -- licensing --------------------------------------------------------------

    def record_approval(self, provider_id: str, scope: str, approved_by: str = "",
                        note: str = "", now_ts: int | None = None) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO licensing_approvals "
                "(provider_id, scope, approved_by, approved_at, note) VALUES (?,?,?,?,?)",
                (provider_id, scope, approved_by, _now(now_ts), note),
            )
            conn.commit()

    def has_approval(self, provider_id: str, scope: str) -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM licensing_approvals WHERE provider_id=? AND scope=?",
                (provider_id, scope),
            ).fetchone()
        return row is not None

    def record_gate_decision(self, provider_id: str, purpose: str, allowed: bool,
                             licensing_status: str, reason: str, run_id: str = "",
                             now_ts: int | None = None) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO gate_decisions (provider_id, purpose, allowed, "
                "licensing_status, reason, run_id, decided_at) VALUES (?,?,?,?,?,?,?)",
                (provider_id, purpose, 1 if allowed else 0, licensing_status,
                 reason, run_id, _now(now_ts)),
            )
            conn.commit()
            return int(cur.lastrowid)

    def recent_gate_decisions(self, limit: int = 20) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM gate_decisions ORDER BY id DESC LIMIT ?", (int(limit),)
            ).fetchall()
        return [dict(r) for r in rows]

    # -- adjusted series ---------------------------------------------------------

    def upsert_adjusted(self, rows: list[dict]) -> int:
        if not rows:
            return 0
        with self._lock, self._connect() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO adjusted_candles (engine_symbol, timeframe, ts, "
                "open, high, low, close, volume, cumulative_factor) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                [
                    (r["engine_symbol"], r["timeframe"], int(r["ts"]),
                     float(r["open"]), float(r["high"]), float(r["low"]),
                     float(r["close"]), float(r["volume"]), float(r["cumulative_factor"]))
                    for r in rows
                ],
            )
            conn.commit()
        return len(rows)

    def query_adjusted(self, engine_symbol: str, timeframe: str) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT engine_symbol, timeframe, ts, open, high, low, close, volume, "
                "cumulative_factor FROM adjusted_candles WHERE engine_symbol=? AND "
                "timeframe=? ORDER BY ts",
                (engine_symbol, timeframe),
            ).fetchall()
        return [dict(r) for r in rows]

    def add_adjustment_audit(self, entries: list[dict]) -> int:
        if not entries:
            return 0
        with self._lock, self._connect() as conn:
            conn.executemany(
                "INSERT INTO adjustment_audit (event_id, instrument_id, engine_symbol, "
                "event_type, ex_ts, factor_before, factor_after, method, detail) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                [
                    (e["event_id"], e.get("instrument_id", ""), e.get("engine_symbol", ""),
                     e["event_type"], e.get("ex_ts"), float(e["factor_before"]),
                     float(e["factor_after"]), e["method"], e.get("detail", ""))
                    for e in entries
                ],
            )
            conn.commit()
        return len(entries)

    def adjustment_audit(self, instrument_id: str | None = None, limit: int = 100) -> list[dict]:
        sql = "SELECT * FROM adjustment_audit"
        params: list = []
        if instrument_id:
            sql += " WHERE instrument_id=?"
            params.append(instrument_id)
        sql += " ORDER BY id LIMIT ?"
        params.append(int(limit))
        with self._lock, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    # -- summary -------------------------------------------------------------------

    def summary(self) -> dict:
        with self._lock, self._connect() as conn:
            prov = conn.execute("SELECT COUNT(*) FROM record_provenance").fetchone()[0]
            runs = conn.execute(
                "SELECT status, COUNT(*) AS n FROM ingestion_runs GROUP BY status"
            ).fetchall()
            adjusted = conn.execute("SELECT COUNT(*) FROM adjusted_candles").fetchone()[0]
            approvals = conn.execute("SELECT COUNT(*) FROM licensing_approvals").fetchone()[0]
            by_provider = conn.execute(
                "SELECT provider_id, COUNT(*) AS n FROM record_provenance GROUP BY provider_id"
            ).fetchall()
            resolutions = conn.execute(
                "SELECT COUNT(*) FROM conflict_resolutions"
            ).fetchone()[0]
        return {
            "provenance_records": int(prov),
            "runs_by_status": {r["status"]: int(r["n"]) for r in runs},
            "adjusted_candles": int(adjusted),
            "licensing_approvals": int(approvals),
            "records_by_provider": {r["provider_id"]: int(r["n"]) for r in by_provider},
            "conflict_resolutions": int(resolutions),
            "quarantine": self.quarantine_summary(),
        }


@dataclass(frozen=True)
class GateDecision:
    provider_id: str
    purpose: str
    allowed: bool
    licensing_status: str
    reason: str

    def to_dict(self) -> dict:
        return asdict(self)


_TRAINING_PURPOSE = "training"
_INGEST_PURPOSES = {"ingest", "ingest_replay", "replay", "research", "display"}


class LicensingGate:
    """Explicit licensing policy gate (see module docstring for semantics)."""

    def __init__(self, store: ProvenanceStore, registry: AdapterRegistry) -> None:
        self.store = store
        self.registry = registry

    def _status_of(self, provider_id: str) -> tuple[str, str, str]:
        adapter = self.registry.get(provider_id)
        if adapter is not None:
            cap = adapter.capability()
            return cap.licensing_status.value, cap.status, cap.dataset_classification
        for record in self.registry.capabilities():
            if record.get("provider_id") == provider_id:
                return (
                    str(record.get("licensing_status", "NOT_DOCUMENTED")),
                    str(record.get("status", "unknown")),
                    str(record.get("dataset_classification", "unknown")),
                )
        return LicensingStatus.NOT_DOCUMENTED.value, "unknown", "unknown"

    def evaluate(self, provider_id: str, purpose: str, run_id: str = "",
                 now_ts: int | None = None) -> GateDecision:
        normalized = purpose.strip().lower()
        if normalized != _TRAINING_PURPOSE and normalized not in _INGEST_PURPOSES:
            raise ValueError(f"unknown gate purpose {purpose!r}")
        status, provider_status, _classification = self._status_of(provider_id)
        allowed, reason = False, ""
        approval_training = self.store.has_approval(provider_id, "training")
        approval_ingest = self.store.has_approval(provider_id, normalized) or \
            self.store.has_approval(provider_id, "ingest")
        if provider_status == "not_configured":
            reason = ("provider is not configured (no licence agreement, no credentials); "
                      "no data may enter the pipeline")
        elif normalized == _TRAINING_PURPOSE:
            if status == LicensingStatus.EXPLICITLY_ALLOWED.value:
                allowed, reason = True, "licensing status EXPLICITLY_ALLOWED for training-class use"
            elif approval_training:
                allowed, reason = True, "recorded approval covers training"
            else:
                reason = (f"licensing status {status}: model training requires "
                          "EXPLICITLY_ALLOWED terms or a recorded training approval")
        else:
            if status == LicensingStatus.EXPLICITLY_PROHIBITED.value and not approval_ingest:
                reason = (f"licensing status {status}: ingest denied without a recorded "
                          "approval for this purpose")
            elif approval_ingest:
                allowed, reason = True, "recorded approval covers this ingest purpose"
            elif status == LicensingStatus.EXPLICITLY_ALLOWED.value:
                allowed, reason = True, "licensing status EXPLICITLY_ALLOWED"
            else:
                allowed = True
                reason = (f"licensing status {status} is unverified: ingest permitted for "
                          "replay/research only; training gate remains closed; rights NOT "
                          "established by this decision")
        decision = GateDecision(provider_id, normalized, allowed, status, reason)
        self.store.record_gate_decision(
            provider_id, normalized, allowed, status, reason, run_id, now_ts=now_ts
        )
        return decision

    def can_train(self, provider_id: str, now_ts: int | None = None) -> bool:
        return self.evaluate(provider_id, _TRAINING_PURPOSE, now_ts=now_ts).allowed
