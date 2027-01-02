"""SQLite research store (V1.5 §16/§17).

Tables live in the *same* canonical database file as CandleStore — one
source of truth — under ``research_`` prefixes. Backtest records are
deterministic (same config + dataset hash ⇒ same ID, re-runs are idempotent
no-ops, never silent overwrites). Experiment runs are append-only with
unique run IDs. Raw imported CSVs are not copied into the DB; the import
job records the file SHA-256 + parse report as the provenance record.
"""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timezone

_SCHEMA = """
CREATE TABLE IF NOT EXISTS research_import_jobs (
    job_id TEXT PRIMARY KEY, provider_id TEXT NOT NULL, symbol TEXT,
    timeframe TEXT NOT NULL, file_sha256 TEXT NOT NULL, path TEXT,
    accepted INTEGER NOT NULL, duplicates_ignored INTEGER NOT NULL DEFAULT 0,
    rejected_count INTEGER NOT NULL DEFAULT 0, quality_status TEXT,
    report_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS research_quality_reports (
    report_id TEXT PRIMARY KEY, symbol TEXT, timeframe TEXT NOT NULL,
    bar_count INTEGER NOT NULL, overall_status TEXT NOT NULL,
    dataset_hash TEXT, report_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rq_symbol ON research_quality_reports(symbol, timeframe);
CREATE TABLE IF NOT EXISTS research_backtests (
    backtest_id TEXT PRIMARY KEY, strategy_id TEXT NOT NULL, symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL, dataset_hash TEXT NOT NULL,
    params_json TEXT NOT NULL, config_json TEXT NOT NULL,
    result_json TEXT NOT NULL, metrics_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rb_strategy ON research_backtests(strategy_id, symbol, timeframe);
CREATE TABLE IF NOT EXISTS research_experiments (
    experiment_id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT,
    strategy_id TEXT, symbol TEXT, timeframe TEXT, dataset_hash TEXT,
    config_json TEXT NOT NULL, metrics_json TEXT, warnings_json TEXT,
    status TEXT NOT NULL, duration_s REAL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_re_kind ON research_experiments(kind, created_at);
CREATE TABLE IF NOT EXISTS research_model_evaluations (
    eval_id TEXT PRIMARY KEY, symbol TEXT NOT NULL, horizon INTEGER NOT NULL,
    dataset_hash TEXT NOT NULL, results_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS research_reports (
    report_id TEXT PRIMARY KEY, question TEXT NOT NULL,
    answer_json TEXT NOT NULL, created_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def dataset_hash(candles: list[dict], symbol: str, timeframe: str) -> str:
    h = hashlib.sha256()
    h.update(f"{symbol}|{timeframe}|{len(candles)}\n".encode())
    for c in candles:
        h.update(f"{int(c['ts'])}:{float(c['close']):.10f}:{float(c['volume']):.6f}\n".encode())
    return h.hexdigest()


def backtest_id(strategy_id: str, symbol: str, timeframe: str, dhash: str,
                params: dict, config: dict) -> str:
    key = json.dumps({"s": strategy_id, "sym": symbol, "tf": timeframe, "dh": dhash,
                      "p": params, "c": config}, sort_keys=True)
    return "BT_" + hashlib.sha256(key.encode()).hexdigest()[:16].upper()


class ResearchStore:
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

    # --- import jobs & quality ---
    def record_import_job(self, job: dict) -> dict:
        job_id = "IMP_" + hashlib.sha256(
            f"{job['file_sha256']}|{job.get('symbol')}|{job['timeframe']}|{_now()}".encode()
        ).hexdigest()[:12].upper()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO research_import_jobs VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (job_id, job["provider_id"], job.get("symbol"), job["timeframe"],
                 job["file_sha256"], job.get("path"), int(job.get("accepted", 0)),
                 int(job.get("duplicates_ignored", 0)), int(job.get("rejected_count", 0)),
                 job.get("quality_status"), json.dumps(job.get("report", {}), default=str), _now()),
            )
            conn.commit()
        return {"job_id": job_id, **job}

    def record_quality_report(self, symbol: str | None, timeframe: str, report: dict) -> str:
        rid = "DQ_" + hashlib.sha256(
            f"{symbol}|{timeframe}|{report.get('bar_count')}|{_now()}".encode()).hexdigest()[:12].upper()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO research_quality_reports VALUES (?,?,?,?,?,?,?,?)",
                (rid, symbol, timeframe, int(report.get("bar_count", 0)),
                 report.get("overall_status", "unknown"), report.get("dataset_hash"),
                 json.dumps(report, default=str), _now()),
            )
            conn.commit()
        return rid

    def latest_quality_reports(self, limit: int = 20) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT report_id, symbol, timeframe, bar_count, overall_status, created_at "
                "FROM research_quality_reports ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    # --- backtests (deterministic, idempotent) ---
    def record_backtest(self, bt_id: str, strategy_id: str, symbol: str, timeframe: str,
                        dhash: str, params: dict, config: dict, result: dict, metrics: dict) -> bool:
        """Insert; returns True if created, False if it already existed
        (identical config+data ⇒ identical record, never overwritten)."""
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO research_backtests VALUES (?,?,?,?,?,?,?,?,?,?)",
                (bt_id, strategy_id, symbol, timeframe, dhash,
                 json.dumps(params, sort_keys=True), json.dumps(config, sort_keys=True),
                 json.dumps(result, default=str), json.dumps(metrics, default=str), _now()),
            )
            conn.commit()
            return cur.rowcount == 1

    def get_backtest(self, bt_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM research_backtests WHERE backtest_id=?", (bt_id,)).fetchone()
        if row is None:
            return None
        out = dict(row)
        out["params"] = json.loads(out.pop("params_json"))
        out["config"] = json.loads(out.pop("config_json"))
        out["result"] = json.loads(out.pop("result_json"))
        out["metrics"] = json.loads(out.pop("metrics_json"))
        return out

    def list_backtests(self, strategy_id: str | None = None, symbol: str | None = None, limit: int = 50) -> list[dict]:
        q = ("SELECT backtest_id, strategy_id, symbol, timeframe, dataset_hash, created_at, "
             "metrics_json, result_json FROM research_backtests")
        clauses, params = [], []
        if strategy_id:
            clauses.append("strategy_id=?")
            params.append(strategy_id)
        if symbol:
            clauses.append("symbol=?")
            params.append(symbol)
        if clauses:
            q += " WHERE " + " AND ".join(clauses)
        q += " ORDER BY created_at DESC LIMIT ?"
        params.append(int(limit))
        with self._connect() as conn:
            rows = conn.execute(q, params).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            metrics = json.loads(d.pop("metrics_json") or "{}")
            result = json.loads(d.pop("result_json") or "{}")
            d["total_return"] = result.get("total_return")
            d["final_equity"] = result.get("final_equity")
            d["trade_count"] = result.get("trade_count")
            d["excess_vs_buy_and_hold"] = result.get("excess_vs_buy_and_hold")
            d["max_drawdown"] = (metrics.get("risk") or {}).get("max_drawdown")
            d["sharpe"] = (metrics.get("risk") or {}).get("sharpe")
            out.append(d)
        return out

    # --- experiments (append-only runs) ---
    def record_experiment(self, kind: str, name: str | None, strategy_id: str | None,
                          symbol: str | None, timeframe: str | None, dhash: str | None,
                          config: dict, metrics: dict | None, warnings: list | None,
                          status: str, duration_s: float | None) -> dict:
        exp_id = "EXPR_" + hashlib.sha256(
            f"{kind}|{strategy_id}|{symbol}|{timeframe}|{dhash}|{_now()}".encode()
        ).hexdigest()[:12].upper()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO research_experiments "
                "(experiment_id, kind, name, strategy_id, symbol, timeframe, dataset_hash, "
                "config_json, metrics_json, warnings_json, status, duration_s, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (exp_id, kind, name, strategy_id, symbol, timeframe, dhash,
                 json.dumps(config, sort_keys=True, default=str),
                 json.dumps(metrics, default=str) if metrics is not None else None,
                 json.dumps(warnings or [], default=str), status, duration_s, _now()),
            )
            conn.commit()
        return {"experiment_id": exp_id, "kind": kind}

    def list_experiments(self, limit: int = 50) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM research_experiments ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["config"] = json.loads(d.pop("config_json") or "{}")
            d["metrics"] = json.loads(d.pop("metrics_json") or "null")
            d["warnings"] = json.loads(d.pop("warnings_json") or "[]")
            out.append(d)
        return out

    def get_experiment(self, experiment_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM research_experiments WHERE experiment_id=?",
                               (experiment_id,)).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["config"] = json.loads(d.pop("config_json") or "{}")
        d["metrics"] = json.loads(d.pop("metrics_json") or "null")
        d["warnings"] = json.loads(d.pop("warnings_json") or "[]")
        return d

    # --- model evaluations & reports ---
    def record_model_evaluation(self, symbol: str, horizon: int, dhash: str, results: dict) -> str:
        eid = "MLE_" + hashlib.sha256(
            f"{symbol}|{horizon}|{dhash}|{_now()}".encode()).hexdigest()[:12].upper()
        with self._lock, self._connect() as conn:
            conn.execute("INSERT INTO research_model_evaluations VALUES (?,?,?,?,?,?)",
                         (eid, symbol, horizon, dhash, json.dumps(results, default=str), _now()))
            conn.commit()
        return eid

    def list_model_evaluations(self, limit: int = 10) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM research_model_evaluations ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["results"] = json.loads(d.pop("results_json") or "{}")
            out.append(d)
        return out

    def record_report(self, question: str, answer: dict) -> str:
        rid = "RPT_" + hashlib.sha256(f"{question}|{_now()}".encode()).hexdigest()[:12].upper()
        with self._lock, self._connect() as conn:
            conn.execute("INSERT INTO research_reports VALUES (?,?,?,?)",
                         (rid, question, json.dumps(answer, default=str), _now()))
            conn.commit()
        return rid

    def get_report(self, report_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM research_reports WHERE report_id=?", (report_id,)).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["answer"] = json.loads(d.pop("answer_json") or "{}")
        return d
