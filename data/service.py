"""MarketDataService — the single backend behind dashboard REST API and MCP.

Both frontends construct this service over the same SQLite database, so
they always read identical candles/ticks/indicators/quality. Replay state
is kept in-process for the REST server and mirrored to a JSON sidecar file
so the read-only MCP server (separate process) can report the same status.
"""

from __future__ import annotations

import json
import os
import threading
import time

from data import indicators as indicator_module
from data.replay import ReplaySession
from data.store import CandleStore
from data.timeframes import timeframe_seconds

DEFAULT_TIMEFRAME = "1m"


class MarketDataService:
    def __init__(
        self,
        db_path: str,
        replay_state_path: str | None = None,
        readonly: bool = False,
    ) -> None:
        self.db_path = db_path
        self.store = CandleStore(db_path, readonly=readonly)
        self.readonly = readonly
        self.replay_state_path = replay_state_path or (db_path + ".replay.json")
        self._replay: ReplaySession | None = None
        self._lock = threading.Lock()

    # -- snapshot / candles / range ----------------------------------------

    def snapshot(self, symbol: str | None = None, timeframe: str = DEFAULT_TIMEFRAME) -> dict:
        timeframe_seconds(timeframe)
        symbols = [symbol] if symbol else self.store.symbols()
        rows = []
        for sym in symbols:
            last = self.store.latest_candle(sym, timeframe)
            if last is None:
                rows.append({"symbol": sym, "timeframe": timeframe, "candle": None})
                continue
            prev = self.store.query_candles(
                sym, timeframe, end_ts=last["ts"] - 1, limit=1, order="desc"
            )
            change_pct = None
            if prev and prev[0]["close"] > 0:
                change_pct = (last["close"] / prev[0]["close"] - 1.0) * 100.0
            rows.append(
                {
                    "symbol": sym,
                    "timeframe": timeframe,
                    "candle": last,
                    "previous_close": prev[0]["close"] if prev else None,
                    "change_pct_vs_previous_bar": change_pct,
                }
            )
        return {"timeframe": timeframe, "snapshots": rows}

    def candles(
        self,
        symbol: str,
        timeframe: str = DEFAULT_TIMEFRAME,
        limit: int = 500,
        start_ts: int | None = None,
        end_ts: int | None = None,
    ) -> dict:
        timeframe_seconds(timeframe)
        if limit is not None and limit <= 0:
            raise ValueError("limit must be > 0")
        # Fetch newest `limit` in range, return chronologically ordered.
        rows = self.store.query_candles(
            symbol, timeframe, start_ts=start_ts, end_ts=end_ts, limit=limit, order="desc"
        )
        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "count": len(rows),
            "candles": rows,
        }

    def historical_range(
        self, symbol: str, timeframe: str, start_ts: int, end_ts: int
    ) -> dict:
        timeframe_seconds(timeframe)
        if end_ts < start_ts:
            raise ValueError("end_ts must be >= start_ts")
        rows = self.store.query_candles(symbol, timeframe, start_ts=start_ts, end_ts=end_ts)
        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "start_ts": int(start_ts),
            "end_ts": int(end_ts),
            "count": len(rows),
            "candles": rows,
        }

    # -- indicators ----------------------------------------------------------

    def indicator_values(
        self,
        symbol: str,
        timeframe: str = DEFAULT_TIMEFRAME,
        names: list[str] | None = None,
        at_ts: int | None = None,
        series_tail: int = 200,
    ) -> dict:
        timeframe_seconds(timeframe)
        names = names or list(indicator_module.SUPPORTED_INDICATORS)
        unknown = [n for n in names if n not in indicator_module.SUPPORTED_INDICATORS]
        if unknown:
            raise ValueError(
                f"unsupported indicators {unknown}; supported: {list(indicator_module.SUPPORTED_INDICATORS)}"
            )
        candles = self.store.query_candles(symbol, timeframe, end_ts=at_ts)
        closes = [float(c["close"]) for c in candles]
        series_all = indicator_module.compute_indicators(closes)
        values = {name: (series_all[name][-1] if closes else None) for name in names}
        series = {
            name: series_all[name][-series_tail:] if series_tail else series_all[name]
            for name in names
        }
        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "at_ts": candles[-1]["ts"] if candles else at_ts,
            "bar_count": len(candles),
            "values": values,
            "series": series,
            "definitions": {
                "SMA10": "trailing 10-bar mean of closes (prefix mean while warming up)",
                "SMA30": "trailing 30-bar mean of closes (prefix mean while warming up)",
                "EMA12": "exponential moving average, alpha=2/13, seeded at first close",
                "EMA26": "exponential moving average, alpha=2/27, seeded at first close",
                "RSI14": "Wilder-smoothed relative strength index over 14 bars (50 while unseeded/flat)",
            },
        }

    # -- quality -------------------------------------------------------------

    def quality_report(
        self, symbol: str | None = None, timeframe: str = DEFAULT_TIMEFRAME
    ) -> dict:
        timeframe_seconds(timeframe)
        symbols = [symbol] if symbol else self.store.symbols()
        reports = [self.store.quality_report(sym, timeframe) for sym in symbols]
        return {"timeframe": timeframe, "reports": reports}

    # -- replay ----------------------------------------------------------------

    @property
    def replay_session(self) -> ReplaySession | None:
        return self._replay

    def replay_configure(self, symbol: str, timeframe: str = DEFAULT_TIMEFRAME) -> dict:
        with self._lock:
            if timeframe == "ticks":
                items = self.store.query_ticks(symbol)
                session = ReplaySession(items, symbol=symbol, timeframe="ticks", mode="ticks")
            else:
                timeframe_seconds(timeframe)
                items = self.store.query_candles(symbol, timeframe)
                session = ReplaySession(items, symbol=symbol, timeframe=timeframe, mode="candles")
            self._replay = session
            status = session.status()
        self._persist_replay_status()
        return status

    def replay_status(self) -> dict:
        with self._lock:
            if self._replay is not None:
                return self._replay.status()
        # Cross-process fallback (MCP): read the sidecar written by the REST service.
        persisted = self._read_replay_status_file()
        if persisted is not None:
            return persisted
        return {
            "initialized": False,
            "message": "no replay session configured; call replay configure first",
        }

    def replay_control(
        self,
        action: str,
        value: float | int | None = None,
        symbol: str | None = None,
        timeframe: str | None = None,
    ) -> dict:
        if action == "configure":
            if not symbol:
                raise ValueError("configure requires symbol")
            return self.replay_configure(symbol, timeframe or DEFAULT_TIMEFRAME)
        with self._lock:
            session = self._replay
            if session is None:
                raise ValueError("no replay session configured; configure one first")
            if action == "play":
                session.play()
            elif action == "pause":
                session.pause()
            elif action == "reset":
                session.reset()
            elif action == "speed":
                if value is None:
                    raise ValueError("speed action requires a numeric value (items/second)")
                session.set_speed(float(value))
            elif action == "step":
                session.step(int(value) if value is not None else 1)
            elif action == "seek":
                if value is None:
                    raise ValueError("seek action requires a numeric value (index)")
                session.seek(int(value))
            elif action == "advance":
                if value is None:
                    raise ValueError("advance action requires elapsed seconds")
                session.advance(float(value))
            else:
                raise ValueError(
                    f"unsupported replay action {action!r}; expected play|pause|reset|speed|step|seek|advance|configure"
                )
            status = session.status()
        self._persist_replay_status()
        return status

    def replay_advance(self, elapsed_seconds: float) -> list[dict]:
        """Advance wall-clock-driven replay (used by the REST ticker thread)."""
        with self._lock:
            if self._replay is None:
                return []
            emitted = self._replay.advance(elapsed_seconds)
            status = self._replay.status()
        self._persist_replay_status(status)
        return emitted

    def _persist_replay_status(self, status: dict | None = None) -> None:
        if self.readonly:
            return
        with self._lock:
            if status is None:
                if self._replay is None:
                    return
                status = self._replay.status()
        payload = {**status, "updated_at": int(time.time())}
        try:
            parent = os.path.dirname(os.path.abspath(self.replay_state_path))
            os.makedirs(parent, exist_ok=True)
            tmp = self.replay_state_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
            os.replace(tmp, self.replay_state_path)
        except OSError:
            # Status mirroring is best-effort for cross-process readers; the
            # in-process session remains authoritative.
            pass

    def _read_replay_status_file(self) -> dict | None:
        try:
            with open(self.replay_state_path, encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, json.JSONDecodeError):
            return None
