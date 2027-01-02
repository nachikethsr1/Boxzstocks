# STOCKMIND V1.8 — Historical Data Infrastructure: Completion Report

Date: 2027-01-02 · Branch: `arena/fe1acb3d-boxzstocks` · Base: `b87e4ea` (V1.7 Dataset A integration, CI 4/4)

## Verdict

**Delivered.** A production-quality historical-data foundation exists and is
fully tested today on synthetic data: modular provider adapters, reliable
exchange-qualified instrument mapping, a session-aware timestamp engine,
auditable corporate-action adjustment with raw/adjusted separation, an
idempotent/resumable ingestion pipeline with conflict quarantine, per-record
provenance with licensing gates that keep unapproved data out of training,
replay compatibility (daily + 5-minute, leakage-free), and a dashboard
Historical Data Management section. **No real market data was downloaded,
fabricated, or purchased** — Dataset A remains a research package and the
licensed-provider adapter is capability-only by design.

## 1. Inspection first (verified, not assumed)

- V1.5 already had a provider registry (`research_engine/providers.py`:
  capability records + `UserCsvAdapter` + `parse_historical_csv`) — V1.8
  **extends** that shape instead of replacing it.
- `CandleStore` (SQLite, first-wins `INSERT OR IGNORE`, epoch-grid
  timestamps, `validate_candle` contract) is consumed as-is; V1.8 writes to
  sidecar DBs so the live store/schema are untouched.
- Dataset C provides 23 exchange-qualified instruments, exchanges with IANA
  zones, a 2027-only trading calendar (1,460 rows), 14 corporate events and
  9 sources (`commercial_use_status` mostly REVIEW_REQUIRED).
- Prepared Dataset B (63,429 candles) already satisfies the engine symbol
  grammar — the V1.8 Dataset B adapter preserves that identity mapping.

## 2. Requirement coverage

| # | Requirement | Delivered |
|---|---|---|
| 3 | Provider adapter architecture | `HistoricalDataAdapter` interface + `AdapterCapability` (V1.5 keys + format/convention/licensing/classification), `MockAdapter`, `DatasetBAdapter`, `UserCsvHistoricalAdapter`, `LicensedProviderAdapter` (raises, never fetches); `AdapterRegistry` merges V1.5 records |
| 4 | Instrument mapping | Dataset C canonical IDs; provider registrations with validity windows; ambiguity errors; exchange-qualified resolution never falls back across exchanges; dated renames (seeded FB→META); persisted unique engine-symbol minting |
| 5 | Timestamp/session engine | UTC epoch normalization with originals preserved; Dataset C calendars + documented defaults; grid/future rejection; strict/warn/off session modes; out-of-order + stale detection; missing-bar enumeration (never filled) |
| 6 | Corporate actions | Splits/reverse/bonus/dividends/rights/symbol-changes; pure backward-adjustment engine with per-event audit; adjusted series stored separately; raw prices immutable; Dataset B/C loaders |
| 7 | Ingestion engine | Adapter → raw → timestamp → mapping → validation → session → dedupe/conflict → provenance → CandleStore; batched transactions; restart-safe cursors + `resume()`; detailed persisted reports incl. missing/stale/DQ |
| 8 | Provenance & licensing gates | Per-record provider/original-ID/source/retrieval/original-ts/adjustment/classification/licensing; five-status vocabulary; training gate (EXPLICITLY_ALLOWED or recorded approval only); A/B/C separation enforced by classification + labelling |
| 9 | Replay compatibility | `ReplaySession` + V1.6 `ReplayEngine` over pipeline output: daily + 5m, multi-instrument, missing/stale/duplicate handling, corporate-action adjusted replay, market-closure quarantine — chronological, prefix (no-leakage) verified |
| 10 | Dashboard | V1.8 "Historical Data Management" section: dataset cards (A/B/C labelled), coverage tables, provider/licensing tables + gate decisions, quality/quarantine stats, ingestion runs + validation history, synthetic-ingest demo button |
| 11 | Testing | `tests/v18` (unittest): adapters, mapping, timestamps, corporate actions, provenance/licensing, pipeline (incl. resume/dup/conflict/gate), replay, REST — executed below |
| 12 | Documentation | `docs/HISTORICAL_DATA_ARCHITECTURE.md`, `PROVIDER_ADAPTER_GUIDE.md`, `HISTORICAL_DATA_SCHEMA.md`, `HISTORICAL_INGESTION_GUIDE.md`, `LICENSING_GATES.md`, `V1.8_TESTING.md`, `V1.8_KNOWN_LIMITATIONS.md`, this report |

## 3. Test execution (actual, 2027-01-02)

- **V1.8 suite: 84/84 tests PASS** (`python3 -m unittest discover -s tests/v18 -t .`).
  Development surfaced and fixed two real pipeline bugs (in-run cursor
  false-skips; explicit-resume cursor not loaded) plus mock-filter and
  fallback-semantics issues — all now covered by regression tests.
- **Regression: all passing locally** — `tests/data` 27, `tests/v13` 33,
  `tests/v14` 36, `tests/v15` 34, `tests/v16` 30.
- **Dashboard**: `npm run build` (tsc strict + vite) passes.
- **Live API smoke** on an alternate port with a throwaway DB: `/api/v18/overview`
  labels A/B/C correctly, gate check denies `licensed_provider` training,
  Dataset B ingest POST completes with accepted=5. (Port 8787 was occupied by
  the pre-existing stack, which was left undisturbed.)
- **CI**: see `DEVELOPMENT_STATUS.md` V1.8 entry for run IDs (recorded in the
  follow-up status commit, mirroring the V1.6 pattern).

## 4. Boundaries respected

No brokerage/orders/real money · no paid providers, accounts, credentials,
or downloads · no unauthorised or fabricated historical records · Dataset
A/B/C provenance preserved and labelled · live CandleStore schema and
B/C artefacts untouched · no force pushes · work committed on the existing
branch only.

## 5. Known limitations (summary)

Sidecar stores (no silent promotion into the live DB); engine-symbol
minting order-dependence for over-length symbols (registry-persisted);
2027-only calendars with honest UNKNOWNs; text-parsed Dataset C action
ratios (unparseable = audited skip); narrow REST ingestion surface
(synthetic only). Full list: `docs/V1.8_KNOWN_LIMITATIONS.md`.

## 6. Objective statement

The foundation can accept properly licensed real historical data in the
future by adding one adapter (Gate 0 rights first) — no engine redesign
required — while being fully testable today on synthetic Dataset B.
**V1.8 objective met.**
