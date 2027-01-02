# V1.9 Stage 1 — Raw vs Adjusted Validation

**Classification: SYNTHETIC VALIDATION.** All fixtures are adversarial synthetic
records generated in-process (temp-dir stores). No real prices, no real corporate
actions, no downloaded data. Scenarios: S1.1–S1.6 in
`historical_data/validation.py`, verified independently in
`tests/v19/test_stage1_raw_adjusted.py` (70-test suite).

## What was verified

| Scenario | Check | Result |
|---|---|---|
| S1.1 | Split: raw preserved, adjusted stored separately | PASS — raw OHLC in `candles` unchanged after split ingestion; adjusted series in sidecar store |
| S1.2 | Incorrectly adjusted input (wrong factor) | PASS — `ADJUSTMENT_BASIS_MIX` quarantine path, not silently merged |
| S1.3 | Missing adjustment factors | PASS — bar retained raw-only; factor gap surfaced, no invented factor |
| S1.4 | Duplicate corporate-action application | PASS — dedupe by event identity (see Defect D3) |
| S1.5 | Mixed adjusted/unadjusted delivery | PASS — 5 records quarantined as `ADJUSTMENT_BASIS_MIX`, distinguishable from plain duplicates |
| S1.6 | Inconsistent adjustment conventions | PASS — basis tag per record; conventions never silently unified |

## Defects found and fixed

- **D3 (duplicate application):** Pre-fix probe P1 fed the same 2:1 split through
  the adjustment engine twice → bar0 close came out **25.0 instead of 50.0**
  (factor applied twice). Fixed with event-identity dedupe in
  `historical_data/corporate_actions.py`; post-fix probe returns exactly **50.0**.
  Repeat applications now record `duplicate_event_skipped` /
  `duplicate_event_conflict_skipped` in the audit trail instead of re-applying.
- **D5 (mixed bases undetected):** A batch mixing adjusted and unadjusted bars
  for one instrument was previously indistinguishable from duplicates. The
  ingestion pipeline (`historical_data/pipeline.py`) now quarantines basis-mixed
  deliveries as `ADJUSTMENT_BASIS_MIX` (S1.5: 5 quarantined) rather than merging
  them into one series.

## Exact numbers

- Post-fix duplicate-split probe: expected `50.0`, actual `50.0` (was `25.0`).
- S1.5 quarantine count: expected 5, actual 5.
- Dataset B end-to-end (real synthetic file): single-event 0.25 splits exist,
  e.g. `SYN:XSYN:F0172` / `SCE-SCN-0172`; raw prices provably unchanged after
  adjustment (exact factor math: bar0 `275.000000` in S2.1 == hand-computed).

## Conventions documented

- Adjusted series live **separately** from raw candles; raw candles are never
  overwritten (`CandleStore.replace_candle` is additive and explicit, used only
  for provider-priority supersession with a resolution log).
- Every adjusted value carries its factor set — traceability is per-bar, not
  per-batch.
- Volume convention and per-event factor derivation are those implemented in
  `historical_data/corporate_actions.py` and exercised by the exact-math tests.

## Known limitations

- Dedupe is keyed on event identity fields; a genuinely distinct second action
  with identical key fields on the same instrument/day would be reported as a
  duplicate conflict (`duplicate_event_conflict_skipped`) for manual review
  rather than applied — conservative by design.
- Unsupported corporate-action formats are reported explicitly via the
  unsupported-event audit path (never silently dropped).
