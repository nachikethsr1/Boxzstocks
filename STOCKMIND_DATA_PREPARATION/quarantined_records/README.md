# Quarantined records — STOCKMIND data preparation audit

**Records quarantined: 0.**

Every Dataset B candle and observation event validated after the documented
adapter mapping (symbol rename, epoch conversion, source/quality relabel —
see `../repair_logs/REPAIR_LOG.md` rules R1–R7), so no per-record quarantine
files were needed. Dataset C records were copied byte-identical (rule R8);
its ambiguities (partial-precision dates, SOURCE_PENDING rows) are annotated
in `../prepared_dataset_c/metadata_annotations.csv` and
`../prepared_dataset_c/metadata_pending_records.csv` rather than quarantined,
so no record was silently dropped.

Deliberately NOT quarantined or repaired (they are test inputs, preserved
verbatim in the prepared copies):

- The 198 synthetic data-quality case fixtures, including their intentional
  defects (invalid OHLC, bad timestamps, unknown instrument ids, timeframe
  mismatches). 18 fixtures reference deliberately invalid instrument ids and
  therefore have an empty `symbol_prepared` in
  `../prepared_dataset_b/quality_cases_prepared.csv`.
- Duplicate observation-event deliveries (dedupe is consumer behaviour under
  test; the V1.6 observation processor classifies them stale).
- Empty bid/ask/trade_volume fields on non-QUOTE/non-TRADE event rows
  (by construction in the source data).

If future imports quarantine records, per-file CSVs named
`b_candles_<tf>_quarantine.csv` / `b_observation_events_quarantine.csv` belong
in this directory (the preparation script already emits them when needed).
