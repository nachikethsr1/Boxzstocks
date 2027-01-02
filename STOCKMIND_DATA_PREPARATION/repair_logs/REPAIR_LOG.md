# Repair log (STOCKMIND data preparation)

Originals in `original_inventory/` were never modified. Every transformation below is also in `repair_log.json`.

- **R1** — Instrument mapping SYN:XSYN:Fnnnn -> SYNTHFnnnn written (bijective) (affected: 189)
- **R2+R3+R4+R7** — Daily candles prepared (epoch ts, simulated/simulated, eval columns stripped, 00:00Z kept); valid=22680 quarantined=0 (affected: 22680)
- **R2+R3+R4** — 5m candles prepared; valid=40749 quarantined=0 (affected: 40749)
- **R4** — Provenance sidecar written (evaluation-only columns never enter engine-facing files) (affected: 189)
- **R5** — Observation events prepared faithfully (order, duplicates, empties preserved); valid=6048 quarantined=0 (affected: 6048)
- **R6** — Quality-case fixtures copied verbatim (defects intact); symbol_prepared filled only for known ids (affected: 180)
- **R1** — Synthetic corporate events prepared (fictional labels preserved verbatim) (affected: 18)
- **R4** — Evaluation harness files copied to evaluation/ (definitions, expected behaviour, regimes, manifest) (affected: 561)
- **R8** — Dataset C copied byte-identical (1529 records); 6 SOURCE_PENDING records listed, 14 annotations; zero values/statuses changed (affected: 1529)
- **VERIFY** — Prepared candles re-validated with repo validate_candle; OHLCV tokens byte-identical to originals (affected: 63429)

## Quarantine summary
- B daily candles quarantined: 0
- B 5m candles quarantined: 0
- B observation events quarantined: 0
- C records quarantined: 0 (ambiguities annotated in `metadata_annotations.csv`, nothing silently dropped)

## Explicit non-repairs
- Quality-case fixture defects are preserved verbatim (they are test inputs).
- Duplicate observation events are preserved (dedupe is consumer behaviour under test).
- Dataset C verification statuses (incl. SOURCE_PENDING) are untouched.
- Daily-bar 00:00Z timestamps retained; completeness is 16:00Z (see rule R7).
