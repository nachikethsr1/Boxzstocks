# STOCKMIND AI — Data Intelligence Layer (V1.1)

A normalized market-data platform for fictional and historical educational
simulation. One backend (`data/service.py` over a SQLite store) serves both
the dashboard REST API and the read-only MCP server, so every consumer sees
identical data.

## Normalized schemas

### Candle v1 (`data/schemas/candle.schema.json`)

| Field | Type | Notes |
| --- | --- | --- |
| `symbol` | string | `[A-Z0-9][A-Z0-9.-]{0,11}` |
| `ts` | int (epoch s) | Bar start, aligned to the timeframe grid |
| `timeframe` | enum | `1m`, `5m`, `15m`, `1h`, `1d` |
| `open/high/low/close` | number > 0 | `high ≥ max(open, close, low)`, `low ≤ min(...)` |
| `volume` | number ≥ 0 | |
| `source` | enum | Provenance — see below |
| `quality` | enum | Data-quality status — see below |

**Source** (where the data came from): `fictional` (invented seed feed),
`historical` (user-supplied educational replay file), `simulated`
(produced by this system's aggregation/simulation from fictional inputs).

**Quality** (how complete/derived the bar is): `observed` (native bars
present in the source), `resampled` (aggregated from a finer timeframe
already in the store), `partial` (bucket present but incomplete — fewer
source observations than expected, e.g. series edges), `simulated`
(synthesized value; reserved — the ingestion layer never creates these to
fill gaps).

### Tick v1 (`data/schemas/tick.schema.json`)

Unchanged from V1.0: `seq, symbol, ts, bid, ask, last, volume`. The Rust
validator remains the primary tick validator; `data/validation` mirrors it.

### The never-fabricate rule

Missing observations are **absent rows**, full stop. Aggregation only
combines observations that exist; resampling emits only complete buckets;
quality reports enumerate the expected grid so gaps are visible in APIs,
MCP output and the dashboard (rendered as chart gaps).

## Timeframes

`1m` (60s) is the base timeframe built from ticks. `5m`, `15m`, `1h`, `1d`
are epoch-aligned multiples built by resampling (`data/timeframes.py`):
5m ← 1m, 15m ← 5m, 1h ← 15m, 1d ← 1h. A coarser bucket is emitted only
when it contains exactly the expected number of consecutive finer bars
from a single source; incomplete buckets are dropped and counted.

## Pipeline

```
ticks (Rust/Python feed) ──validate──▶ store.ticks
                                      └─aggregate─▶ 1m candles ─resample─▶ 5m/15m/1h/1d ─▶ store.candles
historical CSV ──parse+validate──▶ store.candles (source=historical)
store.candles ─▶ MarketDataService ─▶ REST API (dashboard) · MCP tools (agents) · seed/tests
```

Seed/regenerate the database (gitignored, regenerable):

```bash
python3 scripts/seed_market_data.py --ticks 36000 --seed 42 --clear
python3 scripts/seed_market_data.py --historical-csv hist.csv --historical-symbol ACME --db data/store/market.db
```

Historical CSV format (header names case-insensitive): a timestamp column
(`ts|timestamp|time|datetime|date`; epoch seconds or ISO-8601, naive = UTC)
plus `open, high, low, close, volume` and optionally `symbol` (else
`--historical-symbol`). Bad rows are rejected with line numbers; row order
violations are counted in the ingest report. No imputation, ever.

## Deterministic historical replay (`data/replay.py`)

`ReplaySession` walks a fixed ordered item list (candles or ticks) with
transport controls: `play`, `pause`, `set_speed` (items/second), `step(n)`,
`seek(index)`, `reset`, `advance(elapsed_seconds)`. Identical item list +
identical control sequence ⇒ identical emission sequence, verifiable via
the SHA-256 `emission_hash` in the status payload. Wall-clock pacing (the
REST ticker thread) only decides *when* `advance` is called, never *what*
is emitted. Session state is mirrored to a JSON sidecar next to the DB so
the separate-process MCP server reports the same status.

## REST API (`python3 -m data.rest_api`, default port 8787)

| Method & path | Parameters | Returns |
| --- | --- | --- |
| `GET /api/health` | — | `{status, db_path, symbols, replay}` |
| `GET /api/snapshot` | `symbol?`, `timeframe=1m` | latest candle per symbol + change vs previous bar |
| `GET /api/candles` | `symbol`, `timeframe=1m`, `limit=500`, `start_ts?`, `end_ts?` | newest `limit` bars in range, chronological |
| `GET /api/range` | `symbol`, `timeframe`, `start_ts`, `end_ts` | all bars in `[start_ts, end_ts]` (gaps absent) |
| `GET /api/indicators` | `symbol`, `timeframe=1m`, `names=SMA10,RSI14,...`, `at_ts?` | latest SMA10/SMA30/EMA12/EMA26/RSI14 values + tail series + definitions |
| `GET /api/quality` | `symbol?`, `timeframe=1m` | per-symbol coverage, missing-bar lists, source/quality breakdowns |
| `GET /api/replay/status` | — | replay session status |
| `GET /api/replay/candles` | — | `{status, items}` — emitted-so-far prefix (chart reveal) |
| `POST /api/replay/control` | `{action, value?, symbol?, timeframe?}` | actions: `configure`, `play`, `pause`, `reset`, `speed`, `step`, `seek`, `advance` |

Errors are JSON `{"error": "..."}` with HTTP 400 (bad input) / 503 (no DB) /
500. CORS is enabled for local dashboard development. The Vite dev/preview
servers proxy `/api` → `localhost:8787`, so the browser only uses relative
URLs.

## MCP server (`python3 -m mcp_server.server`, read-only)

Transport: stdio (default) or `--transport streamable-http --port 8788`.
Shares the dashboard's database/service. All tools return structured JSON
(structured content where the SDK supports it); expected failures return
`{"error": "..."}` payloads instead of raising.

| Tool | Parameters | Returns |
| --- | --- | --- |
| `get_market_snapshot` | `symbol?`, `timeframe="1m"` | latest candle(s) + change vs previous bar |
| `get_candles` | `symbol`, `timeframe="1m"`, `limit=200` | most recent candles, chronological |
| `get_historical_range` | `symbol`, `timeframe`, `start_ts`, `end_ts` | candles in range; gaps absent |
| `get_indicator_values` | `symbol`, `timeframe="1m"`, `indicators?`, `at_ts?` | SMA10/SMA30/EMA12/EMA26/RSI14 latest values, tail series, definitions (matching the C++ engine) |
| `get_replay_status` | — | shared replay session status (dashboard-controlled) |
| `get_data_quality_report` | `symbol?`, `timeframe="1m"` | coverage, missing-bar lists, source/quality breakdowns |

Tool logic lives in `mcp_server/tools.py` (transport-agnostic, unit-tested);
`mcp_server/server.py` only registers the tools on the MCP SDK server
(supports both mcp 1.x `FastMCP` and 2.x `MCPServer`).

## Dashboard mapping

- Candlestick chart (observed bars) + volume subplot + optional SMA/EMA
  overlays and RSI subplot; timeframe tabs `1m/5m/15m/1h`; drag pan,
  wheel/button zoom, double-click reset; gap markers where bars are missing.
- **Observed vs predicted is visually enforced**: candles are solid
  green/red bars labelled with source/quality/coverage; the AI prediction
  is a dashed amber projection labelled "AI est." — never drawn as a candle.
- Replay card: load session for the selected symbol/timeframe, play/pause,
  step ±, speed selector, reset; chart reveals the emitted prefix while
  playing. If the API is offline the dashboard falls back to the V1.0
  engine snapshot line chart and says so.
