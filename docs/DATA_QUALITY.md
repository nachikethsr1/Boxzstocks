# Data Quality Engine (V1.5 §5D)

`research_engine/quality.py` evaluates candle lists **without modifying
them** — suspicious observations are flagged for human review, never silently
repaired or removed.

## Checks

| Check | What it catches | Status mapping |
| --- | --- | --- |
| `row_validation` | OHLC inversions, non-positive prices, schema violations (via `validate_candle`) | invalid |
| `duplicate_bars` | duplicate (symbol, timeframe, ts) keys in raw lists (store PK prevents in-store dupes) | invalid |
| `timestamp_ordering` | decreasing ts in presentation order | warning |
| `grid_alignment` | bars off the UTC timeframe grid | warning |
| `missing_bars_grid` | grid bars absent between first/last | missing (intraday) / **unverified** (1d: weekends expected; calendar not configured) |
| `suspicious_price_jumps` | bar moves with \|log return\| > 0.20 (possible splits/bad ticks) | warning |
| `zero_volume_streaks` | ≥20 consecutive zero-volume bars | warning |
| `provenance_labels` | by_source / by_quality mix | valid (informational) |

Overall status: `invalid` > `warning`/`missing` > `unverified` > `valid`.
Reports are stored in `research_quality_reports` with dataset hashes.

## Session caveat (measured)

The synthetic universe trades 78 bars/day (5m), so the UTC grid over
19,656 bars expects ~101k bars: SYNTH_NVDA 5m reports `missing=81,510` under
the raw grid. This is **expected off-session absence**, not data loss — the
report states the caveat explicitly, and daily (`1d`) coverage is classified
`unverified` rather than `missing` because no exchange calendar is configured
in this build. Do not "fix" session data by fabricating night bars.

## API

- REST: `GET /api/v15/quality?symbol=&timeframe=`
- MCP: `get_research_data_quality`
- Dashboard: Market Explorer quality table.
