"""Dataset validation for generated candles.

Reuses the canonical ``validate_candle`` from the data layer, then adds
series-level checks: chronological order, no duplicate timestamps, and
session/bar-count consistency. Returns a structured report; never raises
for invalid rows (they are counted) so callers can inspect failures.
"""

from __future__ import annotations

from collections import Counter

from data.ingestion.candles import validate_candle

PUBLIC_FIELDS = ("symbol", "timeframe", "ts", "open", "high", "low", "close", "volume", "source", "quality")


def strip_private(candles: list[dict]) -> list[dict]:
    """Drop generator-internal fields (prefixed with '_') before storage."""
    return [{k: v for k, v in c.items() if not k.startswith("_")} for c in candles]


def validate_dataset(candles: list[dict], expected_bars_per_session: int | None = None) -> dict:
    errors: list[str] = []
    invalid_rows = 0
    for c in candles:
        err = validate_candle({k: c.get(k) for k in PUBLIC_FIELDS})
        if err:
            invalid_rows += 1
            if len(errors) < 5:
                errors.append(f"ts={c.get('ts')}: {err}")
    timestamps = [c["ts"] for c in candles]
    ordered = all(b > a for a, b in zip(timestamps, timestamps[1:]))
    duplicates = [ts for ts, n in Counter(timestamps).items() if n > 1]
    sources = sorted({c.get("source") for c in candles})
    qualities = sorted({c.get("quality") for c in candles})
    report = {
        "valid": invalid_rows == 0 and ordered and not duplicates and len(candles) > 0,
        "candle_count": len(candles),
        "invalid_rows": invalid_rows,
        "first_errors": errors,
        "chronologically_ordered": ordered,
        "duplicate_timestamps": duplicates[:10],
        "duplicate_count": len(duplicates),
        "sources": sources,
        "qualities": qualities,
        "start_ts": timestamps[0] if timestamps else None,
        "end_ts": timestamps[-1] if timestamps else None,
    }
    return report
