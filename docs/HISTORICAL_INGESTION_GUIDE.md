# Historical Ingestion Guide (V1.8)

Pipeline: **Provider Adapter -> Raw Record -> Validation -> Normalization ->
Instrument Mapping -> Provenance -> CandleStore (sidecar)**.

## Gate 0 — legal clearance (blocking, before any real provider)

No real provider is configured in this build. Before connecting one:

1. Establish AI-training and redistribution rights **in writing** for the
   exact intended use (see `datasets/dataset_a/licensing/` evidence and
   `docs/LICENSING_GATES.md`).
2. Record approvals: `ProvenanceStore.record_approval(provider, scope,
   approved_by, note)` for `training` and/or ingest scopes.
3. Implement the adapter per `docs/PROVIDER_ADAPTER_GUIDE.md` with
   `licensing_status` reflecting the executed agreement only.

Until then the only ingestible sources are synthetic Dataset B, the V1.5
user-CSV path (user asserts rights), and test mocks.

## Running an ingestion

```python
from historical_data.pipeline import IngestionEngine, IngestionRequest

report = engine.ingest(IngestionRequest(
    provider_id="dataset_b_synthetic",
    timeframe="1d",                      # or "5m"
    instrument_id="SYN:XSYN:F0001",      # or provider_symbol=... / exchange hint
    start_ts=None, end_ts=None,          # adapter-side range filter
    limit=None,                          # fetched-record cap (demo guardrail)
    purpose="ingest_replay",             # or "training" (gate-checked)
    batch_size=1000,
    resume=False,
))
```

Via REST/dashboard: `POST /api/v18/ingest/dataset-b` (synthetic only) or the
dashboard's "Ingest Dataset B sample" button.

## Stage semantics (per record)

| Stage | Failure | Outcome |
|---|---|---|
| Licensing gate | denied | whole run `rejected_gate`, zero writes, decision persisted |
| Timestamp parse | `TS_PARSE` | quarantine |
| Instrument mapping | `UNMAPPED` / `AMBIGUOUS` | quarantine (never guessed, never cross-exchange) |
| `validate_candle` | `VALIDATION` | quarantine |
| Session/future/grid | `FUTURE_TIMESTAMP`, `GRID_MISALIGNED`, strict `NON_TRADING_DAY`/`OUTSIDE_SESSION` | quarantine |
| Duplicate | identical content hash exists | counted `duplicates_identical`, no rewrite |
| Conflict | same key, different values (batch/stored/engine) | quarantine `CONFLICT_*`, original preserved |

Warnings (calendar unknown, warn-mode session issues) are counted in the
report, not hidden. Out-of-order deliveries are counted per instrument.

## Batches, transactions, resume

- Candles flush every `batch_size` via `CandleStore.add_candles` (one
  transaction per batch); provenance rows follow; the run cursor
  (per-instrument last accepted ts) advances only after both succeed.
- `IngestionEngine.resume(run_id, **overrides)` reloads the stored request
  and fast-forwards past cursor-completed bars (counted `resumed_skipped`).
  `latest_incomplete_run` + `resume=True` auto-resumes `running` runs.
- Re-running any completed ingestion is safe: identical bars are duplicates.

## Report

Every run persists an `IngestionReport` (run row `stats_json`): fetched /
accepted / duplicates / conflicts / quarantined-by-reason, per-instrument
counts, session-warning counts, out-of-order count, missing-bar enumeration
(with calendar basis), staleness flags, V1.5 quality-suite summary on the
accepted sample, gate decision, and timing. Missing bars are **reported,
never filled**.

## Adjusted series

`engine.build_adjusted_series(instrument_id, timeframe, events)` computes
the adjusted series from stored raw candles into `adjusted_candles` +
`adjustment_audit` (idempotent). Raw rows are never modified. Events come
from `load_dataset_b_events()` / `load_dataset_c_events()` or caller-built
`CorporateActionEvent`s. See `docs/HISTORICAL_DATA_SCHEMA.md` §6.

## Stores

V1.8 writes only to sidecars derived from the market DB path
(`<stem>.historical.db`, `<stem>.provenance.db`, both gitignored). The live
`market.db` used by charts/MCP/decisions is never written by this pipeline.
