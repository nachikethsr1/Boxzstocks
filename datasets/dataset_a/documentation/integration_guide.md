# Dataset A — Integration Guide (contingent procedure)

This guide describes what *would* have to happen before any real-market data
could enter STOCKMIND. **None of these steps has been taken.** No provider has
been purchased or contacted, no account or API key created, and no data
acquired. Do not start at Step 3.

## Gate 0 — Legal clearance (blocking)

1. Choose a provider only from `provider_research/provider_comparison_matrix.csv`
   rows whose AI-training status is `EXPLICITLY_ALLOWED` for the exact
   intended use, or obtain the missing permission in writing
   (`REQUIRES_WRITTEN_PERMISSION` rows).
2. File the executed terms (with the exact AI-training, redistribution,
   display, derived-works and termination-retention clauses) in
   `licensing/` and re-issue the licensing matrix from those documents —
   marketing pages are not contracts.
3. Have the terms reviewed by an adult/legal reviewer. Record reviewer, date,
   and verdict in provenance. Silence ≠ permission at every step.

Current state against this gate: **no provider passes as-is** for unrestricted
training + redistribution. Closest documented positions: BharatStock
(internal model *evaluation* allowed on Developer+; training needs a written
Model Training License; exchange prices need your own NSE/BSE licence);
DalalOS (internal team models language, but vendor holds no exchange licence
— legal review required, UQ-07); Massive individual plans are disqualified by
an explicit AI-training prohibition.

## Gate 1 — Raw zone landing

Store provider deliveries byte-identical with a SHA-256 manifest and one
provenance sidecar record per batch (`schemas/field_mapping_and_contract.md`
§3). Nothing is edited in the raw zone; missing bars remain missing.

## Gate 2 — Identity mapping

Map every provider symbol to the Dataset C `instrument_id`
(`EQ:XNSE:…`, `EQ:XBOM:…`, `IDX:…`) via an explicit, reviewed mapping table —
including BRK.B-style variants and NSE/BSE disambiguation (same ticker ⇒
different instrument IDs; never merged). `SOURCE_PENDING` Dataset C rows
(WIPRO, SENSEX, SPX) are not cleared by provider coverage claims.

## Gate 3 — Timestamp normalisation

Convert per §2.3 of the contract doc: epoch seconds, bar-start semantics,
exchange-session-aligned 5m grids, exchange-date-anchored daily bars,
aware-UTC only. Reject (quarantine) anything that cannot be anchored
unambiguously — including year-2099-style defects the current validator
misses; the adapter must be stricter than the engine validator, not looser.

## Gate 4 — Adjustment policy

Apply the §2.4 policy: one documented canonical series per
(provider, instrument, timeframe); raw + adjusted both retained; factors and
corporate actions in sidecars. If the provider's adjustment basis is
undocumented, quarantine the batch.

## Gate 5 — Validation before ingest

Run, in order: file-hash verification → schema/OHLC validation → grid/session
checks → duplicate/conflict pre-detection on
`(provider, instrument_id, timeframe, ts)` → provenance completeness
(provider, rights status + evidence URL, retrieval timestamp, adjustment
basis). Quarantine — never silently repair — every failure. Reuse the B/C
audit validators' patterns (`scripts/data_preparation/`) and extend them;
do not weaken them.

## Gate 6 — Scratch-store trial, then ingest

Ingest into a scratch SQLite store first; verify row counts, first-wins
conflict behaviour, idempotent re-ingest (0 new rows), V1.6 warm-up, and
replay on the scratch store. Only then consider the production store, under
`source=historical`, `quality=observed` labelling (pending the §2.2 decision)
with provenance sidecars attached.

## Gate 7 — Repository hygiene

Commit only what the licence permits to be redistributed (typically: this
research package, schemas, mapping tables, provenance metadata, hashes).
Restricted provider data stays out of git — if the licence bars
redistribution, that is final. Keep Dataset A physically and logically
separate from Dataset B (synthetic) and Dataset C (metadata) at all times.

## Explicit non-goals

- No scraping of unofficial sources (the original guide's warning about
  `nsepython`-style libraries stands).
- No broker-API data (Zerodha/Upstox) for offline training-scale extraction
  without official terms establishing the right.
- No synthetic filler for missing sessions; no relabelling B/C material as A.
