# Dataset A — Field Mapping & Engine Compatibility Contract

Status: **ANALYSIS ONLY — nothing here is implemented, and no Dataset A data
exists to map.** Decisions marked `REQUIRES_REVIEW` need an explicit design
decision before any acquisition or code change. This document describes the
*current* engine contract (inspected during the V1.7 B/C audit, commit
`4fe806f`) and the gaps a future lawful Dataset A feed would have to cross.

## 1. Current engine candle contract (as-is)

| Aspect | Current behaviour | Source |
|---|---|---|
| Record fields | `symbol, timeframe, ts, open, high, low, close, volume, source, quality` (JSON schema) | `data/schemas/candle.schema.json` |
| Symbol grammar | `^[A-Z][A-Z0-9._-]{0,11}$` — uppercase ticker only, **no colons, no exchange prefix** | `data/ingestion/candles.py` |
| Timestamp | integer epoch seconds, `>= 0`, must align to the timeframe grid | `data/ingestion/candles.py`, `data/timeframes.py` |
| `source` enum | `fictional \| historical \| simulated` — **no per-provider value** | `data/ingestion/candles.py` |
| `quality` enum | `observed \| resampled \| partial \| simulated` | `data/ingestion/candles.py` |
| OHLC sanity | high/low bracket open/close; volume >= 0 | `data/ingestion/candles.py` |
| Storage | SQLite `candles`, PK `(symbol, timeframe, ts)`, `INSERT OR IGNORE` — **first write wins, conflicting rewrites silently dropped** | `data/store.py` |
| Resampling | internal resampler emits **complete buckets only**; 5m→1d produced 0 buckets in B/C tests (session-spanning buckets are incomplete) | `data/ingestion/candles.py` (verified `4fe806f`) |
| Consumers | V1.6 `FeatureSnapshotBuilder` warm at bar 50 (`REQUIRED_FEATURES`); replay/scenario harness | `decision_engine/` |

Known engine limitations found by scenario evaluation (`4fe806f`, evaluator v2):
split/reverse-split adjustment, dividend apply-once, year-2099 timestamps pass
validation, naive-vs-timezoned timestamps are both accepted. Feeding adjusted
provider data does **not** repair these; they remain engine defects to fix
separately if in scope.

## 2. Gaps a Dataset A feed must cross

### 2.1 Instrument identity (REQUIRES_REVIEW — design decision)

Dataset C canonical IDs are exchange-qualified: `EQ:XNAS:NVDA`,
`EQ:XNSE:RELIANCE`, `IDX:XNSE:NIFTY50`. The engine symbol regex rejects `:`,
so **no Dataset C ID can be ingested as-is**. The B/C audit also found the
registry resolves bare tickers only.

Problem: bare tickers collide across exchanges (the same symbol can list on
NSE and BSE; BRK.B dot conventions differ per provider). Options, neither
implemented:

- **Option A (preferred):** extend the engine symbol grammar to accept the
  Dataset C instrument ID (or a derived exchange-qualified symbol), with
  validator + store + tests updated. Breaking change; needs its own task.
- **Option B:** keep bare engine symbols and maintain a sidecar mapping
  `instrument_id ↔ engine_symbol`, permitted **only** where the ingested
  universe proves the bare ticker unique. Fails the moment both NSE and BSE
  listings of one ticker are ingested — which the project explicitly wants
  kept separate.

Until decided, **do not ingest anything**.

### 2.2 Source labelling (PROPOSED mapping — REQUIRES_REVIEW)

Genuine provider records would map to `source = historical`,
`quality = observed`, with the actual provider identity carried in the
provenance sidecar (§3) — the enum has no provider dimension. Alternative:
extend the enum with provider IDs (`eodhd`, `massive`, …). Either way,
`simulated` (Dataset B) and `fictional` must never be applied to real records,
and `historical` must never be applied to Dataset B/C material.

### 2.3 Timestamps & timeframes (REQUIRES_REVIEW — convention decision)

Provider timestamp conventions differ and none matches the engine directly:

| Provider | Documented convention | Conversion needed |
|---|---|---|
| EODHD | date strings (daily); intraday timestamps per API docs | date → epoch at defined anchor (see below) |
| Massive | epoch ms aggregates; REST split-adjusted default | ms → s; grid/session alignment |
| Databento | `ts_event` = bar start, **nanosecond epoch**; `ohlcv-1d` is **UTC-date based** (may differ from official settlement date) | ns → s; UTC-date daily must be re-anchored or rejected where Dataset C calendar expects exchange trading dates |
| algoseek | ET session timestamps; daily = primary-exchange official | exchange-local → epoch |
| Tick Data | millisecond timestamps | ms → s |
| TrueData / DalalOS / BharatStock | date / IST timestamps per API | IST session alignment (09:15 start) |

Decisions required before use: (a) daily-bar `ts` anchor — recommended:
**exchange trading date 00:00 exchange-local converted to epoch**, consistent
with the Dataset C calendar; (b) 5-minute grid aligned to the **exchange
session** (09:30 ET / 09:15 IST), not UTC midnight — the current grid checker
must be verified against session-aligned grids; (c) bar-start vs bar-end
semantics recorded per provider (Databento = start). Mixed naive/aware
timestamps are currently both accepted by the validator (known defect) — the
adapter must always emit aware-UTC epoch seconds.

### 2.4 Adjusted vs unadjusted (REQUIRES_REVIEW — policy decision)

The engine stores one `close`. Provider adjustment policies are mutually
inconsistent: Massive REST = split-adjusted only (no dividends), flat files
unadjusted; BharatStock `adjusted_close` = split/bonus multiplier only (not
total-return); EODHD adjusted = splits+dividends; DalalOS `adjusted=true` =
splits/bonuses. Rules for any future feed:

1. Store records **as delivered** in a raw zone (never silently rewrite).
2. Exactly **one** documented series per (provider, instrument, timeframe)
   may become the canonical engine `close`; adjusted and unadjusted forms
   must never be mixed inside one series.
3. Retain adjustment factors / corporate-action events in a sidecar so both
   forms remain reconstructable (needed to keep testing the engine's
   SPLIT/DIVIDEND scenario handling).
4. Record the provider's adjustment basis in provenance (§3). A series whose
   basis is undocumented is quarantined, not ingested.

### 2.5 Corporate actions (metadata, not candles)

Dataset C carries 14 corporate-event metadata rows. Provider CA feeds
(dividends/splits/bonus/rights) belong in a metadata sidecar keyed by Dataset
C instrument ID. They must not be encoded as candles, and `SOURCE_PENDING`
rows (e.g. CE-014) are never overwritten by provider claims.

### 2.6 Idempotency & conflicts

Store-level `INSERT OR IGNORE` silently drops conflicting rewrites (verified
in B/C audit). Any Dataset A adapter must pre-detect conflicts on
`(provider, instrument_id, timeframe, ts)` and quarantine them for review —
first-wins is only acceptable for byte-identical re-deliveries.

### 2.7 Resampling & replay

Daily bars must be ingested natively (5m→1d resampling yields no complete
session buckets). Provider-aggregated 5m (from trades/1m) vs self-aggregated
5m must be distinguished in provenance; labelling `resampled` vs `observed`
is part of the §2.2 decision. Missing bars stay missing — never fabricated;
incomplete sessions use `quality = partial` only when the provider documents
the session as partial.

## 3. Proposed provenance sidecar (schema sketch — NOT implemented)

One record per delivered batch, keyed to the candle key:

```json
{
  "provider": "example_provider",
  "dataset_a_rights_status": "EXPLICITLY_ALLOWED|REQUIRES_WRITTEN_PERMISSION|...",
  "rights_evidence_url": "https://provider.example/terms",
  "endpoint_or_file": "EODHD /eod?symbol=RELIANCE.NSE (example only)",
  "retrieved_at_utc": "2027-01-02T00:00:00Z",
  "instrument_id_dataset_c": "EQ:XNSE:RELIANCE",
  "provider_symbol": "RELIANCE.NSE",
  "exchange": "XNSE",
  "timeframe": "1d|5m",
  "ts_convention": "bar_start_epoch_s_exchange_date_anchor",
  "adjustment_basis": "split+dividend adjusted_close as delivered",
  "aggregation": "provider_native|provider_aggregated_from_trades|self_aggregated",
  "source_file_sha256": "<hash of raw delivered file>"
}
```

## 4. Replay / decision-engine compatibility

V1.6 features warm at bar 50 and the scenario harness consume whatever the
store holds; nothing in the engine distinguishes Dataset A from B/C except
`source`/`quality` labels and symbol namespace. Therefore: Dataset A records
may only enter the store after §2 decisions are implemented, under
`historical`/`observed` labelling, with provenance sidecar rows — replay then
works unchanged. Dataset B must remain on the synthetic provider path and
evaluation-only columns must never become engine inputs (B/C audit rule).

## 5. Compatibility verdict

**Not ready for ingestion, by design:** no data, no rights, no mapping layer.
The gaps above are all bridgeable *after* lawful acquisition; none requires
redesigning the engine beyond the §2.1 symbol-grammar decision.
