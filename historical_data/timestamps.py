"""Timestamp and market-session engine (V1.8 §5).

Responsibilities: UTC-normalized epoch handling (originals preserved by the
pipeline/provenance layer), explicit timezone metadata, Dataset C trading
calendars, session validation, out-of-order and stale detection, future
timestamp rejection, and missing-bar enumeration. Missing candles are only
ever *reported* — never fabricated.

Calendar honesty: Dataset C's calendar covers 2027 only. Dates without a
calendar row are ``UNKNOWN`` — the engine never assumes a market was open.
Standard exchange hours are used as documented defaults only when a calendar
row exists (or, for weekday-fallback synthetic mode, when the caller
explicitly opts in for synthetic data).
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from data.timeframes import floor_to_grid, is_aligned, timeframe_seconds

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATASET_C_ROOT = REPO_ROOT / "STOCKMIND_DATA_PREPARATION" / "prepared_dataset_c"

# Standard published session hours (exchange-local). Used only as defaults
# when a Dataset C calendar row lacks explicit times, and for weekday-fallback
# synthetic mode. Dataset C calendar rows always win when present.
EXCHANGE_DEFAULT_SESSIONS: dict[str, tuple[str, str, str]] = {
    "XNSE": ("09:15", "15:30", "Asia/Kolkata"),
    "XBOM": ("09:15", "15:30", "Asia/Kolkata"),
    "XNAS": ("09:30", "16:00", "America/New_York"),
    "XNYS": ("09:30", "16:00", "America/New_York"),
}

_TRADING_HINTS = {"TRADING_DAY", "TRADING", "OPEN", "REGULAR", "SCHEDULED_OPEN"}
_CLOSED_HINTS = {"HOLIDAY", "WEEKEND", "CLOSED"}
# V1.9 (D1): an early-close day IS a trading day with shorter hours; it must
# never be classified as a closure (Dataset C: XNYS 2027-11-26 09:30-13:00).
_EARLY_CLOSE_HINT = "EARLY_CLOSE"


def _normalize_session_status(status_raw: str) -> str:
    """Map a raw calendar ``session_status`` to TRADING | EARLY_CLOSE |
    HOLIDAY | WEEKEND | CLOSED | UNKNOWN.

    V1.9 D1: Dataset C writes trading days as ``SCHEDULED_OPEN``; the V1.8
    exact-match hint set missed it, so all 1,002 real sessions loaded as
    UNKNOWN. Matching is now explicit-table plus documented suffix rules;
    anything unrecognised (e.g. HOLIDAY_SPECIAL_SESSION_TBA) stays UNKNOWN
    — never assumed open."""
    text = (status_raw or "").strip().upper()
    if _EARLY_CLOSE_HINT in text:
        return "EARLY_CLOSE"
    if text in _TRADING_HINTS or text.endswith("_OPEN"):
        return "TRADING"
    if text in _CLOSED_HINTS:
        return text
    return "UNKNOWN"


@dataclass(frozen=True)
class SessionInfo:
    exchange_code: str
    session_date: date | None
    status: str  # TRADING | EARLY_CLOSE | HOLIDAY | WEEKEND | CLOSED | UNKNOWN
    open_local: str | None = None  # "HH:MM"
    close_local: str | None = None
    timezone: str = "UTC"
    source: str = "unavailable"  # dataset_c_calendar | exchange_default | unavailable


@dataclass(frozen=True)
class TimestampIssue:
    code: str
    severity: str  # error | warning | info
    message: str


@dataclass
class ExpectedBars:
    starts: list[int]
    unknown_days: list[date]
    basis: str  # dataset_c_calendar | weekday_fallback_no_calendar | mixed


def _parse_hhmm(text: str | None) -> str | None:
    if not text:
        return None
    text = text.strip()
    return text[:5] if len(text) >= 5 else None


def _local_epoch(day: date, hhmm: str, tz: str) -> int:
    hh, mm = (int(p) for p in hhmm.split(":"))
    return int(datetime.combine(day, time(hh, mm), tzinfo=ZoneInfo(tz)).timestamp())


class CalendarStore:
    """Dataset C trading calendars + exchange defaults."""

    def __init__(self, rows: dict[tuple[str, date], SessionInfo] | None = None,
                 exchange_tz: dict[str, str] | None = None) -> None:
        self._rows = dict(rows or {})
        self._exchange_tz = dict(exchange_tz or {})

    @classmethod
    def load_dataset_c(cls, root: str | Path = DEFAULT_DATASET_C_ROOT) -> "CalendarStore":
        root = Path(root)
        rows: dict[tuple[str, date], SessionInfo] = {}
        path = root / "trading_calendars.csv"
        if path.is_file():
            with open(path, newline="", encoding="utf-8") as fh:
                for row in csv.DictReader(fh):
                    status = _normalize_session_status(row.get("session_status") or "")
                    exchange = (row.get("exchange_code") or "").strip().upper()
                    day = date.fromisoformat(row["session_date"].strip())
                    tz = (row.get("timezone") or "").strip() or cls._default_tz(exchange)
                    open_local = _parse_hhmm(row.get("market_open_local")) or cls._default_hours(exchange)[0]
                    close_local = _parse_hhmm(row.get("market_close_local")) or cls._default_hours(exchange)[1]
                    rows[(exchange, day)] = SessionInfo(
                        exchange_code=exchange,
                        session_date=day,
                        status=status,
                        # V1.9 D1: EARLY_CLOSE keeps its (shorter) session hours.
                        open_local=open_local if status in ("TRADING", "EARLY_CLOSE") else None,
                        close_local=close_local if status in ("TRADING", "EARLY_CLOSE") else None,
                        timezone=tz,
                        source="dataset_c_calendar",
                    )
        exchange_tz: dict[str, str] = {}
        ex_path = root / "exchanges.csv"
        if ex_path.is_file():
            with open(ex_path, newline="", encoding="utf-8") as fh:
                for row in csv.DictReader(fh):
                    code = (row.get("exchange_code") or "").strip().upper()
                    tz = (row.get("IANA_timezone") or "").strip()
                    if code and tz:
                        exchange_tz[code] = tz
        return cls(rows, exchange_tz)

    @staticmethod
    def _default_hours(exchange: str) -> tuple[str | None, str | None]:
        spec = EXCHANGE_DEFAULT_SESSIONS.get(exchange)
        return (spec[0], spec[1]) if spec else (None, None)

    @staticmethod
    def _default_tz(exchange: str) -> str:
        spec = EXCHANGE_DEFAULT_SESSIONS.get(exchange)
        return spec[2] if spec else "UTC"

    def timezone_of(self, exchange_code: str) -> str:
        if exchange_code in self._exchange_tz:
            return self._exchange_tz[exchange_code]
        return self._default_tz(exchange_code)

    def has_calendar(self, exchange_code: str) -> bool:
        return any(code == exchange_code for code, _ in self._rows)

    def session_for(self, exchange_code: str, day: date) -> SessionInfo:
        exchange = exchange_code.upper()
        row = self._rows.get((exchange, day))
        if row is not None:
            return row
        open_local, close_local = self._default_hours(exchange)
        return SessionInfo(
            exchange_code=exchange,
            session_date=day,
            status="UNKNOWN",
            open_local=open_local,
            close_local=close_local,
            timezone=self.timezone_of(exchange),
            source="exchange_default" if open_local else "unavailable",
        )

    def is_trading_day(self, exchange_code: str, day: date) -> bool | None:
        """True/False when the calendar knows; None when UNKNOWN.
        V1.9 D1: EARLY_CLOSE is a trading day (shorter session)."""
        status = self.session_for(exchange_code, day).status
        if status in ("TRADING", "EARLY_CLOSE"):
            return True
        if status in _CLOSED_HINTS:
            return False
        return None


class TimestampEngine:
    """Structural + session validation of normalized bar timestamps."""

    def __init__(
        self,
        calendar: CalendarStore | None = None,
        now_ts: int | None = None,
        future_tolerance_s: int = 0,
        session_mode: str = "warn",  # strict | warn | off
    ) -> None:
        if session_mode not in ("strict", "warn", "off"):
            raise ValueError(f"session_mode must be strict|warn|off, got {session_mode!r}")
        self.calendar = calendar
        self._now_ts = now_ts  # injectable clock for deterministic tests
        self.future_tolerance_s = int(future_tolerance_s)
        self.session_mode = session_mode

    def now(self) -> int:
        if self._now_ts is not None:
            return self._now_ts
        return int(datetime.now(timezone.utc).timestamp())

    # -- per-bar validation -------------------------------------------------

    def validate_bar(
        self,
        ts: int,
        timeframe: str,
        exchange_code: str | None = None,
    ) -> list[TimestampIssue]:
        issues: list[TimestampIssue] = []
        if ts < 0:
            issues.append(TimestampIssue("NEGATIVE_TS", "error", f"negative timestamp {ts}"))
            return issues
        if not is_aligned(ts, timeframe):
            issues.append(TimestampIssue(
                "GRID_MISALIGNED", "error",
                f"ts {ts} is not aligned to the {timeframe} epoch grid",
            ))
        if ts > self.now() + self.future_tolerance_s:
            issues.append(TimestampIssue(
                "FUTURE_TIMESTAMP", "error",
                f"ts {ts} is in the future (now={self.now()})",
            ))
        if self.session_mode == "off" or not exchange_code or self.calendar is None:
            if exchange_code and self.calendar is None and self.session_mode != "off":
                issues.append(TimestampIssue(
                    "SESSION_UNCHECKED", "info",
                    "no calendar configured; session checks skipped",
                ))
            return issues
        tz_name = self.calendar.timezone_of(exchange_code)
        # V1.9 D2: daily bars anchor at 00:00 UTC; in western-hemisphere
        # zones that instant is still the *previous* local evening, which
        # mis-dated the session (Mon 00:00 UTC -> Sunday local ->
        # NON_TRADING_DAY) and disagreed with expected_bar_starts (which
        # emits 00:00 UTC of the session date). For 1d bars the session date
        # is therefore taken at midday UTC (12:00 UTC is the same local date
        # as the trading day in both hemispheres for our exchanges).
        probe_ts = ts + 43200 if timeframe == "1d" else ts
        local_dt = datetime.fromtimestamp(probe_ts, tz=ZoneInfo(tz_name))
        session = self.calendar.session_for(exchange_code, local_dt.date())
        severity = "error" if self.session_mode == "strict" else "warning"
        if session.status == "UNKNOWN":
            issues.append(TimestampIssue(
                "CALENDAR_UNKNOWN", "warning",
                f"no calendar evidence for {exchange_code} on {local_dt.date()}",
            ))
        elif session.status in _CLOSED_HINTS:
            issues.append(TimestampIssue(
                "NON_TRADING_DAY", severity,
                f"{exchange_code} session {local_dt.date()} is {session.status}",
            ))
            return issues
        if timeframe != "1d" and session.open_local and session.close_local:
            open_epoch = _local_epoch(local_dt.date(), session.open_local, tz_name)
            close_epoch = _local_epoch(local_dt.date(), session.close_local, tz_name)
            if ts < open_epoch or ts >= close_epoch:
                issues.append(TimestampIssue(
                    "OUTSIDE_SESSION", severity,
                    f"bar start {ts} outside {exchange_code} session "
                    f"{session.open_local}-{session.close_local} {tz_name} on {local_dt.date()}",
                ))
        elif timeframe != "1d" and not session.open_local:
            issues.append(TimestampIssue(
                "SESSION_UNCHECKED", "info",
                f"no session hours known for {exchange_code}",
            ))
        return issues

    # -- stream-level checks -------------------------------------------------

    @staticmethod
    def order_violations(ts_list: list[int]) -> dict:
        bad = [i for i in range(1, len(ts_list)) if ts_list[i] < ts_list[i - 1]]
        return {"count": len(bad), "indices": bad[:50]}

    def is_stale(
        self,
        last_ts: int,
        timeframe: str,
        now_ts: int | None = None,
        threshold_bars: int = 2,
    ) -> bool:
        now = self.now() if now_ts is None else int(now_ts)
        return (now - int(last_ts)) > int(threshold_bars) * timeframe_seconds(timeframe)

    # -- expected bars / missing enumeration --------------------------------

    def expected_bar_starts(
        self,
        exchange_code: str,
        timeframe: str,
        start_date: date,
        end_date: date,
        *,
        weekday_fallback: bool = False,
    ) -> ExpectedBars:
        """Enumerate expected bar starts. UNKNOWN-calendar days are listed
        in ``unknown_days`` (never assumed trading). With
        ``weekday_fallback=True`` (synthetic data only), Mon–Fri days with no
        calendar coverage are treated as trading days at exchange-default
        hours — basis is reported honestly."""
        starts: list[int] = []
        unknown: list[date] = []
        saw_calendar = False
        saw_fallback = False
        seconds = timeframe_seconds(timeframe)
        day = start_date
        while day <= end_date:
            session = self.calendar.session_for(exchange_code, day) if self.calendar else SessionInfo(exchange_code.upper(), day, "UNKNOWN")
            status = session.status
            if status == "UNKNOWN" and weekday_fallback and day.weekday() >= 5:
                status = "WEEKEND"  # fallback treats Sat/Sun as known closures, not unknowns
                saw_fallback = True
            if status == "UNKNOWN" and weekday_fallback and day.weekday() < 5:
                status = "TRADING"
                saw_fallback = True
                if not session.open_local:
                    open_local, close_local = CalendarStore._default_hours(exchange_code)
                    session = SessionInfo(session.exchange_code, day, "TRADING", open_local, close_local, session.timezone, "weekday_fallback")
            if status in ("TRADING", "EARLY_CLOSE"):
                saw_calendar = saw_calendar or session.source == "dataset_c_calendar"
                if timeframe == "1d":
                    starts.append(int(datetime(day.year, day.month, day.day, tzinfo=timezone.utc).timestamp()))
                elif session.open_local and session.close_local:
                    tz_name = session.timezone
                    cursor = floor_to_grid(_local_epoch(day, session.open_local, tz_name), timeframe)
                    close_epoch = _local_epoch(day, session.close_local, tz_name)
                    open_epoch = _local_epoch(day, session.open_local, tz_name)
                    while cursor < close_epoch:
                        if cursor >= open_epoch:
                            starts.append(cursor)
                        cursor += seconds
                else:
                    unknown.append(day)
            elif status in _CLOSED_HINTS:
                saw_calendar = saw_calendar or session.source == "dataset_c_calendar"
                pass  # known closure: not expected, not missing
            else:
                unknown.append(day)
            day += timedelta(days=1)
        basis = "mixed" if (saw_calendar and saw_fallback) else (
            "weekday_fallback_no_calendar" if saw_fallback else "dataset_c_calendar"
        )
        return ExpectedBars(sorted(set(starts)), unknown, basis)

    @staticmethod
    def missing_bars(present_ts: set[int], expected: list[int]) -> list[int]:
        """Expected starts absent from the store. Reported, never filled."""
        return [ts for ts in expected if ts not in present_ts]
