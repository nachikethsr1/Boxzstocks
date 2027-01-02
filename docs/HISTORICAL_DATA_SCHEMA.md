# Historical Data Schema Documentation (V1.8)

## 1. Engine candle record (unchanged, reused)

Ingestion writes the existing candle shape validated by
`data.ingestion.candles.validate_candle` and stored by `CandleStore`
(`data/schemas/candle.schema.json`):

| Field | Type | Notes |
|---|---|---|
| `symbol` | str | Engine symbol (≤12 chars, `^[A-Z][A-Z0-9._-]{0,11}$`), minted uniquely per canonical instrument — never exchange-merged |
| `timeframe` | str | `1m 5m 15m 30m 1h 1d` (epoch grid) |
| `ts` | int | Epoch seconds, bar start, grid-aligned, UTC-normalized |
| `open/high/low/close` | float | As delivered (raw zone semantics: never adjusted in place) |
| `volume` | float | As delivered |
| `source` | enum | `fictional \| historical \| simulated` from adapter capability |
| `quality` | enum | `observed \| resampled \| partial \| simulated` from adapter capability |

## 2. RawRecord (adapter boundary)

`historical_data.adapters.RawRecord`: `provider_id, provider_symbol,
exchange, timeframe, ts_raw` (original encoding preserved), `open, high,
low, close, volume, source_ref, adjustment_status
(unadjusted|adjusted|unknown), extra{}`.

## 3. Provenance store (`<market>.provenance.db`)

| Table | Key columns |
|---|---|
| `record_provenance` | PK `(provider_id, instrument_id, timeframe, ts)`; `engine_symbol, provider_symbol, exchange_code, content_hash, source_ref, retrieved_at, original_ts_raw, timezone, adjustment_status, dataset_classification, licensing_status, batch_id, ingestion_run_id` |
| `quarantine` | `stage` (gate/timestamp/mapping/validation/conflict), `reason` (e.g. `FUTURE_TIMESTAMP`, `CONFLICT_WITH_STORED`, `UNMAPPED`, `AMBIGUOUS`, `VALIDATION`, `TS_PARSE`), `record_json` (full raw record), `created_at` |
| `ingestion_runs` | `run_id` PK; provider/instrument/timeframe/purpose; `status` (`running|completed|failed|rejected_gate`); `request_json`, `stats_json` (full report), `cursor_json` (per-instrument last accepted ts for resume) |
| `engine_symbols` | PK `instrument_id`; unique `engine_symbol`; `provider_symbol, exchange_code, minted_at` |
| `licensing_approvals` | PK `(provider_id, scope)`; `approved_by, approved_at, note` |
| `gate_decisions` | append-only; `provider_id, purpose, allowed, licensing_status, reason, run_id, decided_at` |
| `adjusted_candles` | PK `(engine_symbol, timeframe, ts)`; adjusted OHLCV + `cumulative_factor` — **separate series, raw store untouched** |
| `adjustment_audit` | `event_id, instrument_id, engine_symbol, event_type, ex_ts, factor_before, factor_after, method, detail` |

Content hash: SHA-256 over
`provider|instrument|timeframe|ts|repr(o)|repr(h)|repr(l)|repr(c)|repr(v)`
— identical re-deliveries hash equal (duplicates), differing values under
the same key hash differently (conflicts → quarantine).

## 4. Instrument identity

- Canonical: Dataset C `instrument_id` (`EQ:XNAS:NVDA`, `EQ:XNSE:RELIANCE`,
  `IDX:XNSE:NIFTY50`, B: `SYN:XSYN:F0001`).
- Provider registration: `(provider_id, provider_symbol, exchange_code) ->
  instrument_id` with optional validity window; overlapping conflicting
  registrations are rejected at load time.
- Renames: `SymbolRename(instrument_id, old_symbol, new_symbol,
  effective_ts)` — e.g. seeded FB→META (2022-06-09, per Dataset C).
- Engine symbol minting: preferred (adapter-declared valid symbol) →
  `{EXCHANGE}_{SYMBOL}` sanitized → truncated with numeric suffix on
  collision/length. Persisted in `engine_symbols`, so symbols are stable
  across runs. Two exchanges never share a symbol.

## 5. Timestamps

Storage is always epoch seconds (UTC). Originals survive twice: raw
`ts_raw` in provenance (`original_ts_raw`) and provider conventions in the
capability record. Daily bars anchor at 00:00 UTC (engine `1d` grid);
intraday grids are epoch-aligned (session starts 09:15 IST / 09:30 ET are
5-minute-aligned in UTC epoch terms). Session validation uses Dataset C
calendars where present; unknown dates are reported as UNKNOWN, never
assumed open.

## 6. Corporate actions

Events (`CorporateActionEvent`) carry `price_factor` (splits/bonus),
`cash_amount` (dividends), `rights_ratio`+`subscription_price` (rights),
old/new symbols (renames), effective timestamp/date, and source
classification (B synthetic vs C metadata). `AdjustmentEngine.apply`
returns adjusted candles (with `adjustment_factor`) plus an audit list;
unparseable/uncomputable events are audited skips, never guessed factors.
