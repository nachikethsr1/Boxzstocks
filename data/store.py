"""SQLite candle store — the single backend data source for dashboard + MCP.

One database file serves the REST API (dashboard), the MCP server and the
seed/test tooling, guaranteeing both frontends read identical data.
Missing bars are simply absent rows; ``quality_report`` enumerates the
expected grid so gaps are visible, never filled.
"""

from __future__ import annotations

from contextlib import contextmanager
import os
import sqlite3
import threading
from collections import Counter

from data.ingestion.candles import resample_candles, validate_candle
from data.timeframes import NEXT_FINER, expected_bar_starts, timeframe_seconds

_SCHEMA = """
CREATE TABLE IF NOT EXISTS candles (
    symbol    TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    ts        INTEGER NOT NULL,
    open      REAL NOT NULL,
    high      REAL NOT NULL,
    low       REAL NOT NULL,
    close     REAL NOT NULL,
    volume    REAL NOT NULL,
    source    TEXT NOT NULL,
    quality   TEXT NOT NULL,
    PRIMARY KEY (symbol, timeframe, ts)
);
"""

_COLUMNS = "symbol, timeframe, ts, open, high, low, close, volume, source, quality"

_TICKS_SCHEMA = """
CREATE TABLE IF NOT EXISTS ticks (
    seq    INTEGER NOT NULL,
    symbol TEXT NOT NULL,
    ts     INTEGER NOT NULL,
    bid    REAL NOT NULL,
    ask    REAL NOT NULL,
    last   REAL NOT NULL,
    volume REAL NOT NULL,
    PRIMARY KEY (symbol, seq)
);
"""


class CandleStore:
    def __init__(self, db_path: str, readonly: bool = False) -> None:
        self.db_path = db_path
        self.readonly = readonly
        self._lock = threading.Lock()
        if not readonly:
            parent = os.path.dirname(os.path.abspath(db_path))
            os.makedirs(parent, exist_ok=True)
            with self._connect() as conn:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute(_SCHEMA)
                conn.execute(_TICKS_SCHEMA)

    @contextmanager
    def _connect(self):
        if self.readonly:
            if not os.path.isfile(self.db_path):
                raise FileNotFoundError(f"market database not found: {self.db_path}")
            uri = f"file:{os.path.abspath(self.db_path)}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, timeout=30)
        else:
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

    # -- writes ----------------------------------------------------------

    def add_candles(self, candles: list[dict]) -> dict:
        """Validate + insert candles. Duplicates (same symbol/tf/ts) are
        ignored and counted — the first written row wins, deterministically
        by input order."""
        accepted = 0
        duplicates = 0
        rejected: list[dict] = []
        with self._lock, self._connect() as conn:
            conn.execute(_SCHEMA)
            for index, candle in enumerate(candles):
                error = validate_candle(candle)
                if error is not None:
                    if len(rejected) < 50:
                        rejected.append({"index": index, "error": error})
                    continue
                cur = conn.execute(
                    f"INSERT OR IGNORE INTO candles ({_COLUMNS}) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (
                        candle["symbol"], candle["timeframe"], int(candle["ts"]),
                        float(candle["open"]), float(candle["high"]), float(candle["low"]),
                        float(candle["close"]), float(candle["volume"]),
                        candle["source"], candle["quality"],
                    ),
                )
                if cur.rowcount == 1:
                    accepted += 1
                else:
                    duplicates += 1
            conn.commit()
        return {"accepted": accepted, "duplicates_ignored": duplicates, "rejected": rejected}

    def replace_candle(self, candle: dict) -> bool:
        """Insert or replace ONE candle (V1.9 provider-priority resolution).

        ``add_candles`` is deliberately first-wins; this exists solely so an
        explicit, logged conflict-resolution policy can supersede a stored
        bar. Callers must preserve the displaced record (provenance +
        resolution log) — the pipeline does. Returns False if invalid."""
        if validate_candle(candle) is not None:
            return False
        with self._lock, self._connect() as conn:
            conn.execute(_SCHEMA)
            conn.execute(
                f"INSERT OR REPLACE INTO candles ({_COLUMNS}) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    candle["symbol"], candle["timeframe"], int(candle["ts"]),
                    float(candle["open"]), float(candle["high"]), float(candle["low"]),
                    float(candle["close"]), float(candle["volume"]),
                    candle["source"], candle["quality"],
                ),
            )
            conn.commit()
        return True

    def resample_to(self, symbol: str, coarser_tf: str) -> dict:
        """Build ``coarser_tf`` bars for one symbol from the next finer timeframe."""
        finer_tf = NEXT_FINER.get(coarser_tf)
        if finer_tf is None:
            raise ValueError(f"{coarser_tf} is a base timeframe; nothing finer to resample from")
        finer = self.query_candles(symbol, finer_tf)
        candles, report = resample_candles(finer, finer_tf, coarser_tf)
        inserted = self.add_candles(candles) if candles else {"accepted": 0, "duplicates_ignored": 0, "rejected": []}
        return {
            "symbol": symbol,
            "from": finer_tf,
            "to": coarser_tf,
            **report,
            "inserted": inserted["accepted"],
            "duplicates_ignored": inserted["duplicates_ignored"],
        }

    def build_timeframe_ladder(self, symbol: str) -> list[dict]:
        """Resample 1m -> 5m -> 15m -> 1h -> 1d (each from the previous level)."""
        reports = []
        for coarser in ("5m", "15m", "1h", "1d"):
            try:
                reports.append(self.resample_to(symbol, coarser))
            except ValueError as exc:
                reports.append({"symbol": symbol, "to": coarser, "error": str(exc)})
        return reports

    def clear(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM candles")
            conn.execute("DELETE FROM ticks")
            conn.commit()

    # -- ticks -------------------------------------------------------------

    def add_ticks(self, ticks: list[dict]) -> dict:
        """Validate + insert Tick v1 rows (duplicates by (symbol, seq) ignored)."""
        import math as _math

        accepted = 0
        duplicates = 0
        rejected = 0
        with self._lock, self._connect() as conn:
            conn.execute(_TICKS_SCHEMA)
            for tick in ticks:
                try:
                    seq = int(tick["seq"])
                    symbol = str(tick["symbol"])
                    ts = int(tick["ts"])
                    bid, ask, last, volume = (float(tick[k]) for k in ("bid", "ask", "last", "volume"))
                except (KeyError, TypeError, ValueError):
                    rejected += 1
                    continue
                if (
                    not all(_math.isfinite(v) for v in (bid, ask, last, volume))
                    or bid <= 0 or ask <= 0 or last <= 0 or bid > ask or volume < 0
                ):
                    rejected += 1
                    continue
                cur = conn.execute(
                    "INSERT OR IGNORE INTO ticks (seq, symbol, ts, bid, ask, last, volume) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (seq, symbol, ts, bid, ask, last, volume),
                )
                if cur.rowcount == 1:
                    accepted += 1
                else:
                    duplicates += 1
            conn.commit()
        return {"accepted": accepted, "duplicates_ignored": duplicates, "rejected": rejected}

    def query_ticks(
        self,
        symbol: str,
        start_ts: int | None = None,
        end_ts: int | None = None,
        limit: int | None = None,
    ) -> list[dict]:
        clauses = ["symbol = ?"]
        params: list = [symbol]
        if start_ts is not None:
            clauses.append("ts >= ?")
            params.append(int(start_ts))
        if end_ts is not None:
            clauses.append("ts <= ?")
            params.append(int(end_ts))
        sql = (
            "SELECT seq, symbol, ts, bid, ask, last, volume FROM ticks "
            f"WHERE {' AND '.join(clauses)} ORDER BY seq ASC"
        )
        if limit is not None:
            sql += " LIMIT ?"
            params.append(int(limit))
        with self._lock, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            {
                "seq": int(r["seq"]), "symbol": r["symbol"], "ts": int(r["ts"]),
                "bid": float(r["bid"]), "ask": float(r["ask"]),
                "last": float(r["last"]), "volume": float(r["volume"]),
            }
            for r in rows
        ]

    # -- reads -----------------------------------------------------------

    def query_candles(
        self,
        symbol: str,
        timeframe: str,
        start_ts: int | None = None,
        end_ts: int | None = None,
        limit: int | None = None,
        order: str = "asc",
    ) -> list[dict]:
        timeframe_seconds(timeframe)
        clauses = ["symbol = ?", "timeframe = ?"]
        params: list = [symbol, timeframe]
        if start_ts is not None:
            clauses.append("ts >= ?")
            params.append(int(start_ts))
        if end_ts is not None:
            clauses.append("ts <= ?")
            params.append(int(end_ts))
        direction = "DESC" if order == "desc" else "ASC"
        sql = (
            f"SELECT {_COLUMNS} FROM candles WHERE {' AND '.join(clauses)} "
            f"ORDER BY ts {direction}"
        )
        if limit is not None:
            sql += " LIMIT ?"
            params.append(int(limit))
        with self._lock, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        candles = [_row_to_candle(r) for r in rows]
        if order == "desc":
            candles.reverse()
        return candles

    def latest_candle(self, symbol: str, timeframe: str) -> dict | None:
        rows = self.query_candles(symbol, timeframe, limit=1, order="desc")
        return rows[0] if rows else None

    def symbols(self) -> list[str]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT DISTINCT symbol FROM candles ORDER BY symbol").fetchall()
        return [r[0] for r in rows]

    def timeframes_for(self, symbol: str) -> list[str]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT timeframe FROM candles WHERE symbol = ? ORDER BY timeframe",
                (symbol,),
            ).fetchall()
        return [r[0] for r in rows]

    def bounds(self, symbol: str, timeframe: str) -> tuple[int | None, int | None, int]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT MIN(ts), MAX(ts), COUNT(*) FROM candles WHERE symbol = ? AND timeframe = ?",
                (symbol, timeframe),
            ).fetchone()
        return row[0], row[1], int(row[2])

    # -- quality ---------------------------------------------------------

    def quality_report(
        self, symbol: str, timeframe: str, max_missing_listed: int = 200
    ) -> dict:
        timeframe_seconds(timeframe)
        first, last, count = self.bounds(symbol, timeframe)
        base = {
            "symbol": symbol,
            "timeframe": timeframe,
            "bar_count": count,
            "first_ts": first,
            "last_ts": last,
        }
        if count == 0:
            return {**base, "expected_bars": 0, "missing_count": 0,
                    "missing_ts": [], "coverage": 0.0,
                    "by_quality": {}, "by_source": {}}
        candles = self.query_candles(symbol, timeframe)
        present = {int(c["ts"]) for c in candles}
        expected = expected_bar_starts(first, last, timeframe)
        missing = [ts for ts in expected if ts not in present]
        return {
            **base,
            "expected_bars": len(expected),
            "missing_count": len(missing),
            "missing_ts": missing[:max_missing_listed],
            "missing_truncated": len(missing) > max_missing_listed,
            "coverage": (count / len(expected)) if expected else 0.0,
            "by_quality": dict(Counter(c["quality"] for c in candles)),
            "by_source": dict(Counter(c["source"] for c in candles)),
            "note": "Missing bars are reported, never fabricated or forward-filled.",
        }


def _row_to_candle(row: sqlite3.Row) -> dict:
    return {
        "symbol": row["symbol"],
        "timeframe": row["timeframe"],
        "ts": int(row["ts"]),
        "open": float(row["open"]),
        "high": float(row["high"]),
        "low": float(row["low"]),
        "close": float(row["close"]),
        "volume": float(row["volume"]),
        "source": row["source"],
        "quality": row["quality"],
    }
