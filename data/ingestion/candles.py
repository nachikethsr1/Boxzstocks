"""Candle validation, tick->candle aggregation, resampling, historical ingest.

Core invariant: **missing observations are never fabricated.** Aggregations
only ever combine bars/ticks that actually exist; incomplete resample
buckets are omitted (and counted), gaps stay absent and are reported by
the quality layer.
"""

from __future__ import annotations

import csv
import math
import re
from datetime import datetime, timezone

from data.timeframes import (
    NEXT_FINER,
    bars_per_bucket,
    floor_to_grid,
    is_aligned,
    timeframe_seconds,
)

# V1.3: underscore allowed so synthetic asset ids (e.g. SYNTH_NVDA) can be
# stored as candle symbols without breaking the existing schema shape.
_SYMBOL_RE = re.compile(r"^[A-Z][A-Z0-9._\-]{0,11}$")
SOURCES = ("fictional", "historical", "simulated")
QUALITIES = ("observed", "resampled", "partial", "simulated")


def validate_candle(candle: dict) -> str | None:
    """Return an error string, or None if the candle is valid (schema v1)."""
    symbol = candle.get("symbol")
    if not isinstance(symbol, str) or not _SYMBOL_RE.match(symbol):
        return f"invalid symbol {symbol!r}"
    timeframe = candle.get("timeframe")
    try:
        timeframe_seconds(timeframe)
    except (ValueError, TypeError):
        return f"unsupported timeframe {timeframe!r}"
    ts = candle.get("ts")
    if not isinstance(ts, int) or isinstance(ts, bool) or ts < 0:
        return f"ts must be a non-negative integer, got {ts!r}"
    if not is_aligned(ts, timeframe):
        return f"ts {ts} not aligned to {timeframe} grid"
    for field in ("open", "high", "low", "close", "volume"):
        value = candle.get(field)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(float(value)):
            return f"{field} must be a finite number, got {value!r}"
    o, h, l, c = (float(candle[k]) for k in ("open", "high", "low", "close"))
    if min(o, h, l, c) <= 0:
        return "OHLC prices must be > 0"
    if h < l:
        return "high < low"
    if h < max(o, c, l):
        return "high below open/close/low"
    if l > min(o, c, h):
        return "low above open/close/high"
    if float(candle["volume"]) < 0:
        return "volume must be >= 0"
    if candle.get("source") not in SOURCES:
        return f"source must be one of {SOURCES}, got {candle.get('source')!r}"
    if candle.get("quality") not in QUALITIES:
        return f"quality must be one of {QUALITIES}, got {candle.get('quality')!r}"
    return None


def candles_from_ticks(
    ticks: list[dict],
    timeframe: str = "1m",
    source: str = "fictional",
    expected_per_bar: int | None = None,
) -> tuple[list[dict], dict]:
    """Aggregate ticks into candles. Deterministic given the tick list.

    Ticks need symbol/ts/last/volume (seq used as tie-breaker when present).
    Buckets with fewer than ``expected_per_bar`` ticks (when given) are
    marked quality="partial"; otherwise native aggregation quality is
    "observed" (relative to the feed). Returns (candles, ingest_report).
    """
    timeframe_seconds(timeframe)  # validate timeframe early
    buckets: dict[tuple[str, int], list[dict]] = {}
    rejected = 0
    for tick in ticks:
        try:
            symbol = tick["symbol"]
            ts = int(tick["ts"])
            last = float(tick["last"])
            volume = float(tick["volume"])
        except (KeyError, TypeError, ValueError):
            rejected += 1
            continue
        if not _SYMBOL_RE.match(str(symbol)) or not math.isfinite(last) or last <= 0 or volume < 0:
            rejected += 1
            continue
        bucket = floor_to_grid(ts, timeframe)
        buckets.setdefault((symbol, bucket), []).append(tick)

    candles: list[dict] = []
    partial = 0
    for (symbol, bucket_ts) in sorted(buckets):
        members = sorted(
            buckets[(symbol, bucket_ts)],
            key=lambda t: (int(t["ts"]), int(t.get("seq", 0))),
        )
        lasts = [float(t["last"]) for t in members]
        is_partial = expected_per_bar is not None and len(members) < expected_per_bar
        if is_partial:
            partial += 1
        candles.append(
            {
                "symbol": symbol,
                "ts": bucket_ts,
                "timeframe": timeframe,
                "open": lasts[0],
                "high": max(lasts),
                "low": min(lasts),
                "close": lasts[-1],
                "volume": sum(float(t["volume"]) for t in members),
                "source": source,
                "quality": "partial" if is_partial else "observed",
            }
        )
    report = {
        "accepted": len(candles),
        "rejected_ticks": rejected,
        "partial_bars": partial,
        "timeframe": timeframe,
        "source": source,
    }
    return candles, report


def resample_candles(
    finer: list[dict], finer_tf: str, coarser_tf: str
) -> tuple[list[dict], dict]:
    """Aggregate fine candles into coarser ones — complete buckets only.

    A coarser bucket is emitted only when it contains exactly
    ``bars_per_bucket`` fine bars on consecutive grid points. Incomplete
    buckets are omitted and counted, never filled.
    """
    expected = bars_per_bucket(finer_tf, coarser_tf)
    fine_seconds = timeframe_seconds(finer_tf)
    buckets: dict[tuple[str, int], list[dict]] = {}
    for candle in finer:
        bucket = floor_to_grid(int(candle["ts"]), coarser_tf)
        buckets.setdefault((candle["symbol"], bucket), []).append(candle)

    out: list[dict] = []
    dropped_incomplete = 0
    for (symbol, bucket_ts) in sorted(buckets):
        members = sorted(buckets[(symbol, bucket_ts)], key=lambda c: int(c["ts"]))
        starts = [int(c["ts"]) for c in members]
        contiguous = starts == [bucket_ts + i * fine_seconds for i in range(len(starts))]
        sources = {c["source"] for c in members}
        if len(members) != expected or not contiguous or len(sources) != 1:
            dropped_incomplete += 1
            continue
        out.append(
            {
                "symbol": symbol,
                "ts": bucket_ts,
                "timeframe": coarser_tf,
                "open": float(members[0]["open"]),
                "high": max(float(c["high"]) for c in members),
                "low": min(float(c["low"]) for c in members),
                "close": float(members[-1]["close"]),
                "volume": sum(float(c["volume"]) for c in members),
                "source": members[0]["source"],
                "quality": "resampled",
            }
        )
    report = {
        "accepted": len(out),
        "dropped_incomplete_buckets": dropped_incomplete,
        "from": finer_tf,
        "to": coarser_tf,
    }
    return out, report


def parse_historical_csv(
    path: str,
    timeframe: str,
    default_symbol: str | None = None,
    source: str = "historical",
) -> tuple[list[dict], dict]:
    """Parse an educational historical OHLCV CSV. Never imputes missing rows.

    Accepted headers (case-insensitive): ts|timestamp|time|datetime|date,
    symbol (optional if default_symbol given), open, high, low, close,
    volume. Numeric ts = epoch seconds; otherwise ISO-8601 (naive = UTC).
    Returns (valid_candles, report) where report counts rejected rows and
    out-of-order rows (ts decreasing within a symbol in file order).
    """
    timeframe_seconds(timeframe)
    candles: list[dict] = []
    rejected: list[dict] = []
    out_of_order = 0
    last_ts_by_symbol: dict[str, int] = {}

    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            return [], {"accepted": 0, "rejected": [{"error": "empty csv"}], "out_of_order_rows": 0}
        headers = {h.strip().lower(): h for h in reader.fieldnames if h}
        ts_key = next((headers[k] for k in ("ts", "timestamp", "time", "datetime", "date") if k in headers), None)
        if ts_key is None:
            raise ValueError("csv missing a ts/timestamp/time/datetime column")
        for field in ("open", "high", "low", "close", "volume"):
            if field not in headers:
                raise ValueError(f"csv missing required column {field!r}")

        for row_no, row in enumerate(reader, start=2):
            row = {k.strip().lower(): v for k, v in row.items() if k}
            try:
                symbol = (row.get("symbol") or default_symbol or "").strip().upper()
                ts = _parse_ts(row[ts_key.strip().lower()])
                candle = {
                    "symbol": symbol,
                    "ts": ts,
                    "timeframe": timeframe,
                    "open": float(row[headers["open"].strip().lower()]),
                    "high": float(row[headers["high"].strip().lower()]),
                    "low": float(row[headers["low"].strip().lower()]),
                    "close": float(row[headers["close"].strip().lower()]),
                    "volume": float(row[headers["volume"].strip().lower()]),
                    "source": source,
                    "quality": "observed",
                }
            except (TypeError, ValueError) as exc:
                rejected.append({"line": row_no, "error": str(exc)})
                continue
            error = validate_candle(candle)
            if error is not None:
                rejected.append({"line": row_no, "error": error})
                continue
            prev = last_ts_by_symbol.get(symbol)
            if prev is not None and ts < prev:
                out_of_order += 1
            last_ts_by_symbol[symbol] = ts
            candles.append(candle)

    report = {
        "accepted": len(candles),
        "rejected": rejected,
        "rejected_count": len(rejected),
        "out_of_order_rows": out_of_order,
        "timeframe": timeframe,
        "source": source,
    }
    return candles, report


def _parse_ts(value) -> int:
    text = str(value).strip()
    try:
        return int(float(text))
    except ValueError:
        pass
    iso_text = text.replace("Z", "+00:00") if text.endswith("Z") else text
    dt = datetime.fromisoformat(iso_text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())
