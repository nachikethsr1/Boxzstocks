"""Data-quality engine (V1.5 §5D).

Checks run over candle lists *without modifying them*: STOCKMIND never
silently repairs or removes suspicious observations. Every check is
classified ``valid`` / ``warning`` / ``invalid`` / ``missing`` /
``unverified`` and the report is human-readable.

Session note: for ``1d`` bars on intraday-session instruments the UTC grid
includes weekends, so grid "missing" counts overstate gaps. V1.5 reports
both the raw grid expectation and a weekday-only expectation, and marks
daily coverage ``unverified`` rather than pretending to know the exchange
calendar (which is provider/exchange-specific and not configured here).
"""

from __future__ import annotations

from datetime import datetime, timezone

from data.ingestion.candles import validate_candle
from data.timeframes import expected_bar_starts, timeframe_seconds

# Bar-to-bar |log return| above this is flagged suspicious (not removed).
SUSPICIOUS_JUMP_LOG = 0.20
ZERO_VOLUME_STREAK = 20


def _check(status: str, name: str, detail: str, count: int) -> dict:
    return {"check": name, "status": status, "count": int(count), "detail": detail}


def evaluate_candles(candles: list[dict], timeframe: str, symbol: str | None = None) -> dict:
    """Run the full quality suite over ``candles`` (any order tolerated —
    ordering problems are reported, not hidden)."""
    seconds = timeframe_seconds(timeframe)
    checks: list[dict] = []

    # --- invalid rows (schema/OHLC rules) ---
    invalid = []
    for i, c in enumerate(candles):
        err = validate_candle(c)
        if err is not None:
            invalid.append({"index": i, "ts": c.get("ts"), "error": err})
    checks.append(_check(
        "invalid" if invalid else "valid", "row_validation",
        "OHLC relationships, positive prices, schema fields" if not invalid
        else f"{len(invalid)} rows failed validation (kept in raw record, excluded downstream by caller decision)",
        len(invalid),
    ))

    # --- duplicates (store PK prevents in-store dupes; raw lists may have them) ---
    seen: dict[tuple, int] = {}
    dup_ts = set()
    for c in candles:
        key = (c.get("symbol"), c.get("timeframe"), c.get("ts"))
        if key in seen:
            dup_ts.add(key)
        seen[key] = seen.get(key, 0) + 1
    checks.append(_check(
        "invalid" if dup_ts else "valid", "duplicate_bars",
        "no duplicate (symbol, timeframe, ts)" if not dup_ts else f"{len(dup_ts)} duplicated bar keys",
        len(dup_ts),
    ))

    ordered = sorted(candles, key=lambda c: (c.get("ts") or 0))
    ts_list = [int(c["ts"]) for c in ordered if isinstance(c.get("ts"), (int, float))]

    # --- ordering (as presented) ---
    presented = [int(c["ts"]) for c in candles if isinstance(c.get("ts"), (int, float))]
    out_of_order = sum(1 for a, b in zip(presented, presented[1:]) if b < a)
    checks.append(_check(
        "warning" if out_of_order else "valid", "timestamp_ordering",
        "strictly increasing in presentation order" if not out_of_order
        else f"{out_of_order} decreases in presentation order (sorted view used for analysis)",
        out_of_order,
    ))

    # --- grid alignment ---
    misaligned = [ts for ts in ts_list if ts % seconds != 0]
    checks.append(_check(
        "warning" if misaligned else "valid", "grid_alignment",
        f"all bars aligned to the {timeframe} UTC grid" if not misaligned
        else f"{len(misaligned)} bars off-grid for {timeframe}",
        len(misaligned),
    ))

    # --- missing bars on the grid between first and last ---
    missing: list[int] = []
    weekday_missing: list[int] = []
    if ts_list:
        expected = expected_bar_starts(ts_list[0], ts_list[-1], timeframe)
        present = set(ts_list)
        missing = [ts for ts in expected if ts not in present]
        if timeframe == "1d":
            weekday_missing = [
                ts for ts in missing
                if datetime.fromtimestamp(ts, tz=timezone.utc).weekday() < 5
            ]
    if timeframe == "1d":
        checks.append(_check(
            "unverified", "missing_bars_grid",
            f"{len(missing)} UTC-grid days absent ({len(weekday_missing)} Mon–Fri). "
            "Weekend/holiday absence is EXPECTED for daily equity bars; the exchange "
            "calendar is not configured, so daily coverage is unverified, not 'bad'.",
            len(missing),
        ))
    else:
        checks.append(_check(
            "missing" if missing else "valid", "missing_bars_grid",
            f"{len(missing)} grid bars absent between first and last (reported, never fabricated). "
            "For session-traded series (e.g. 78 bars/day synthetic sessions) off-session bars are "
            "expected absent — the exchange calendar is not configured, so interpret coverage with care."
            if missing else "complete grid coverage between first and last bar",
            len(missing),
        ))

    # --- suspicious jumps ---
    jumps = []
    for a, b in zip(ordered, ordered[1:]):
        try:
            ca, cb = float(a["close"]), float(b["close"])
        except (KeyError, TypeError, ValueError):
            continue
        if ca > 0 and cb > 0:
            import math

            lr = abs(math.log(cb / ca))
            if lr > SUSPICIOUS_JUMP_LOG:
                jumps.append({"ts": int(b["ts"]), "log_return": round(lr, 4)})
    checks.append(_check(
        "warning" if jumps else "valid", "suspicious_price_jumps",
        f"{len(jumps)} bar moves exceed |log return| > {SUSPICIOUS_JUMP_LOG} "
        "(flagged for review; possibly splits/bad ticks — NOT removed)"
        if jumps else f"no bar moves exceed |log return| > {SUSPICIOUS_JUMP_LOG}",
        len(jumps),
    ))

    # --- zero-volume streaks ---
    streak = 0
    max_streak = 0
    for c in ordered:
        if float(c.get("volume") or 0) <= 0:
            streak += 1
            max_streak = max(max_streak, streak)
        else:
            streak = 0
    checks.append(_check(
        "warning" if max_streak >= ZERO_VOLUME_STREAK else "valid", "zero_volume_streaks",
        f"longest zero-volume streak: {max_streak} bars" + (
            " (≥20: possible stale feed or illiquid instrument — investigate before research)"
            if max_streak >= ZERO_VOLUME_STREAK else ""),
        max_streak,
    ))

    # --- source/quality mix (provenance visibility) ---
    by_source: dict[str, int] = {}
    by_quality: dict[str, int] = {}
    for c in candles:
        by_source[str(c.get("source"))] = by_source.get(str(c.get("source")), 0) + 1
        by_quality[str(c.get("quality"))] = by_quality.get(str(c.get("quality")), 0) + 1
    checks.append(_check(
        "valid", "provenance_labels",
        f"by_source={by_source}, by_quality={by_quality}", 0,
    ))

    counts: dict[str, int] = {}
    for ch in checks:
        counts[ch["status"]] = counts.get(ch["status"], 0) + 1
    overall = (
        "invalid" if counts.get("invalid") else
        "warning" if counts.get("warning") or counts.get("missing") else
        "unverified" if counts.get("unverified") else "valid"
    )
    return {
        "symbol": symbol or (candles[0].get("symbol") if candles else None),
        "timeframe": timeframe,
        "bar_count": len(candles),
        "first_ts": ts_list[0] if ts_list else None,
        "last_ts": ts_list[-1] if ts_list else None,
        "overall_status": overall,
        "counts_by_status": counts,
        "checks": checks,
        "invalid_rows_sample": invalid[:10],
        "suspicious_jumps_sample": jumps[:10],
        "missing_count": len(missing),
        "missing_weekday_count": len(weekday_missing) if timeframe == "1d" else None,
        "missing_ts_sample": missing[:50],
        "by_source": by_source,
        "by_quality": by_quality,
        "note": "Quality evaluation never modifies data. Missing bars stay absent; "
                "suspicious bars stay flagged for human review.",
    }
