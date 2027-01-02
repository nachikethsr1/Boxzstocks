# STOCKMIND V1.8 — Historical Data Infrastructure Architecture

V1.8 builds the ingestion/normalization foundation that can accept properly
licensed real historical data in the future while being fully testable today
on synthetic data. It **extends** the V1.5 provider registry and the existing
CandleStore/replay stack — no engine redesign, no schema change to the live
store.

## Layers

```
Provider adapters (historical_data/adapters.py)
    RawRecord stream (originals preserved, never edited)
        |
IngestionEngine (historical_data/pipeline.py)
    1. LicensingGate          — deny first, before any fetch/write
    2. TimestampConvention    — provider ts -> epoch seconds (s/ms/ns/ISO)
    3. InstrumentMappingStore — provider symbol -> Dataset C instrument_id
                                -> unique engine symbol (exchange-scoped)
    4. validate_candle        — existing engine contract (unchanged)
    5. TimestampEngine        — grid / future / session / calendar checks
    6. ProvenanceStore        — content-hash duplicate+conflict detection
        |
    CandleStore (existing, sidecar DB file)  +  ProvenanceStore (sidecar DB)
        |
Replay: data.replay.ReplaySession, decision_engine.ReplayEngine (unchanged)
```

## Modules

| Module | Responsibility |
|---|---|
| `historical_data/adapters.py` | `HistoricalDataAdapter` interface, `AdapterCapability` (V1.5 shape + V1.8 fields), `LicensingStatus`, `TimestampConvention`, `RawRecord`; adapters: `DatasetBAdapter`, `MockAdapter`, `UserCsvHistoricalAdapter`, `LicensedProviderAdapter` (capability-only); `AdapterRegistry` merging V1.5 records read-only |
| `historical_data/mapping.py` | Canonical registry from Dataset C `instruments.csv` (23 exchange-qualified IDs), provider-symbol registrations with validity windows, ambiguity errors (never guessed), dated symbol renames, registry-backed engine-symbol minting (≤12 chars, exchange-scoped, never merges NSE/BSE) |
| `historical_data/timestamps.py` | `CalendarStore` (Dataset C `trading_calendars.csv` + documented exchange-hour defaults), `TimestampEngine`: grid alignment, future rejection, session/outside-hours checks (strict/warn/off), out-of-order counts, staleness, expected-bar enumeration with honest UNKNOWN days, missing-bar diffing |
| `historical_data/corporate_actions.py` | Pure `AdjustmentEngine`: splits/reverse splits, bonus, dividends (adjusted-close factor), rights (TERP), symbol changes (audit-only). Backward cumulative factors, per-event audit entries, inputs never mutated. Loaders for Dataset C events and Dataset B synthetic events |
| `historical_data/provenance.py` | `ProvenanceStore` (record provenance + content hashes, quarantine, ingestion runs/cursors, engine-symbol registry, licensing approvals/decisions, separate adjusted series + audit) and `LicensingGate` |
| `historical_data/pipeline.py` | `IngestionEngine`: batched, idempotent, resumable ingestion with conflict quarantine and per-run quality/missing/stale reports; `build_adjusted_series` |
| `historical_data/service.py` | `HistoricalDataService`: read models for REST/dashboard; owns sidecar DBs (`<market>.historical.db`, `<market>.provenance.db`) so the live store is never written by V1.8 |
| `data/rest_api.py` | Additive `/api/v18/*` dispatch following the v13–v16 pattern (`historical_service` kwarg; old routes unchanged) |

## Dataset separation (non-negotiable)

- **A** — research/licensing package (`datasets/dataset_a/`): zero records;
  the `licensed_provider` adapter is capability-only and its `fetch()` raises.
- **B** — synthetic scenarios: ingested as `source=simulated`, labelled
  SYNTHETIC everywhere; never presented as real observations.
- **C** — metadata (instruments/calendars/events): canonical identity layer;
  contains no prices and is never overwritten by provider claims
  (`SOURCE_PENDING` rows preserved).
- Provenance carries `dataset_classification` on every record; the training
  gate additionally requires `EXPLICITLY_ALLOWED` licensing or a recorded
  approval.

## Storage

The live `data/store/market.db` schema and contents are untouched. V1.8
ingestion writes candles to a sidecar CandleStore and all provenance to a
sidecar SQLite DB (both gitignored `*.db`). Adjusted series live in their
own table — raw prices are never overwritten (V1.8 §6).

## Replay compatibility

Normalized output reuses the existing candle dict shape, so
`ReplaySession` (deterministic, hash-verified) and the V1.6
`ReplayEngine` consume it unchanged. Chronological order and prefix
(no-future-leakage) properties are covered by `tests/v18/test_replay_compatibility.py`.
