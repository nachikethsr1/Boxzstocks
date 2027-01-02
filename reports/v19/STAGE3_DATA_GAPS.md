# V1.9 Stage 3 — Missing 5-Minute Intervals

**Classification: SYNTHETIC VALIDATION.** Calendar truth from the real
Dataset C 2027 calendars (`prepared_dataset_c/`, 1,460 rows); candle fixtures
synthetic. Scenarios S3.1–S3.4, tests in `tests/v19/test_stage3_gaps.py`.

## What was verified

| Scenario | Check | Result |
|---|---|---|
| S3.1 | Single + consecutive interior gaps enumerated, never fabricated | PASS |
| S3.2 | First/last-bar gaps and stale tails | PASS |
| S3.3 | Holiday/closure not misclassified as missing | PASS — Tue/Wed/early-close delivery gap accounting exact (78+78+42 bars) |
| S3.4 | UNKNOWN session stays UNKNOWN | PASS — unlisted dates never inferred as trading or non-trading |

## Defects found and fixed

- **D1 (early-close misclassification):** Pre-fix probe P2 fed the real XNYS
  early close (`XNYS 2027-11-26`, 09:30–13:00 ET = 14:30–18:00 UTC) and got
  `SCHEDULED_OPEN`/closed with 0 expected bars. `SCHEDULED_OPEN` normalized to
  UNKNOWN (1,004 rows affected), and `EARLY_CLOSE` days were treated as closed.
  Fixed in `historical_data/timestamps.py`: early-close keeps its hours,
  `is_trading_day` is true for `EARLY_CLOSE`. Post-fix loaded status counts over
  all 1,460 Dataset C rows: **TRADING 1002, EARLY_CLOSE 2, HOLIDAY 38,
  WEEKEND 416, UNKNOWN 2** (was: UNKNOWN 1004). Expected 5m bars on 2027-11-26:
  **42**.
- **D2 (daily-bar probe):** Daily bars timestamped at session open probed
  `NON_TRADING_DAY` for XNAS Mondays (probe P4). Fixed with a +12h probe
  offset in the daily-bar path; post-fix P4 returns `[]` (no false gap).
- **D9 (silent gap bridging in features):** `research_engine/features.py` now
  always emits `gaps`/`gap_count` metadata per window; `strict_gaps=True`
  segments windows at gaps instead of bridging them silently. Indicators no
  longer treat missing bars as observations in strict mode.

## UNKNOWN remains UNKNOWN

- Calendar dates absent from the loaded calendar resolve to `UNKNOWN` session
  status. They are excluded from both "missing" and "not expected" accounting
  — coverage statistics report them separately (2 such dates in the packaged
  2027 calendars).
- Closure detection uses the loaded calendar, not weekday heuristics, when a
  calendar is present; the weekday fallback is explicitly labelled
  `weekday_fallback_no_calendar` in evidence.

## Gap report (expected vs actual)

- Early-close day 2027-11-26 (XNYS): expected 42 five-minute bars; a full
  delivery yields 0 gaps; 18:30 UTC (13:30 ET) correctly falls *outside* the
  session, 17:55 UTC (12:55 ET) *inside* — ET/UTC conversion verified exactly.
- Multi-day fixture (S3.3): expected vs actual gap sets match bar-for-bar
  across a holiday hole and a short session.

## Known limitations

- Gap enumeration is only as complete as the loaded calendar; with no calendar
  loaded, weekend fallback applies and is labelled as such.
- Late-arriving bars that fill a previously reported gap do not retroactively
  edit the gap report; they appear as new ingestions (see Stage 5).
