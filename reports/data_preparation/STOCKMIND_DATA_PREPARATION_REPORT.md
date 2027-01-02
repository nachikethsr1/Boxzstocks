# STOCKMIND V1.7 Dataset Preparation & Compatibility Audit

**Scope:** Data-preparation / repair / compatibility audit only. No new
version, no new AI capability, no broker or live-trading functionality was
started. The decision engine was not modified. Originals in Google Drive
were not modified, overwritten, or deleted.

**Date:** 2027-01-02 · **Branch:** `arena/fe1acb3d-boxzstocks` (PR #1) ·
**Repo state audited:** V1.6 complete (`f7a1394`, status record `e51dd75`)

**Artefacts produced**

| Path | Contents |
|---|---|
| `STOCKMIND_DATA_PREPARATION/original_inventory/` | Pristine copies: downloaded ZIP + licensing MD, safely extracted tree, internal `SHA256SUMS.txt` verified |
| `STOCKMIND_DATA_PREPARATION/prepared_dataset_b/` | Adapter-prepared Dataset B (+ `evaluation/` harness files) |
| `STOCKMIND_DATA_PREPARATION/prepared_dataset_c/` | Byte-identical Dataset C copies + pending/annotation lists |
| `STOCKMIND_DATA_PREPARATION/quarantined_records/` | Quarantine record (0 records — see §E) |
| `STOCKMIND_DATA_PREPARATION/validation_reports/` | Independent audit JSONs (B, C) + packaged-validator rerun evidence |
| `STOCKMIND_DATA_PREPARATION/repair_logs/` | `REPAIR_LOG.md` + `repair_log.json` (rules R1–R8) |
| `STOCKMIND_DATA_PREPARATION/compatibility_reports/` | `compatibility_report.json`, `scenario_evaluation.json`, `scenario_evaluation.csv` |
| `scripts/data_preparation/` | `audit_datasets.py`, `prepare_datasets.py`, `compatibility_test.py`, `evaluate_scenarios.py` (all read-only w.r.t. originals; isolated test DBs only) |

---

## A. Google Drive retrieval

Both datasets were located in the user's connected Google Drive. **There are
no separate Dataset B / Dataset C files**: a single archive contains both.

- Search `name contains 'STOCKMIND'` → 1 hit: **`STOCKMIND_V17_DATASETS.zip`**
  (Drive id `1gzTOyLTzdUErTpPvc2rQhFqvc1RdlL1v`, 1,236,063 bytes, md5
  `5160ea499633405394f5b79ccc73513c`, v5, modified 2027-01-02T07:26:45Z,
  PRIVATE).
- Parent folder (`0AF3eAld7pCxvUk9PVA`) contains exactly 3 files: the ZIP, a
  licensing guide (`STOCKMIND_DATASET_LICENSING_GUIDE.md`, id
  `16DK040NFQ30dHVjENfvKYTKq0w8mrkrB`, 59,891 B, downloaded for reference),
  and an unrelated skill-library document (not downloaded).
- Local md5 of the downloaded ZIP matches Drive exactly. Extraction asserted
  every entry resolved inside the destination (no path traversal). The
  archive's internal `SHA256SUMS.txt` verifies **all entries OK**.
- Drive originals were only read/downloaded — never modified or deleted.

## B. Exact inventory

ZIP: 35 entries, 9,763,728 bytes uncompressed (12 CSV, 7 JSON, 6 MD, 4 PY,
1 TXT, 5 directories).

**Dataset B — `DATASET_B_SYNTHETIC/` (synthetic, fictional exchange XSYN)**

| File | Records | Format |
|---|---|---|
| `synthetic_daily_ohlcv.csv` | 22,680 (189 × 120 sessions) | CSV, ISO-ms UTC, `1d` |
| `synthetic_5m_ohlcv.csv` | 40,749 (3 sessions/scenario) | CSV, ISO-ms UTC, `5m` |
| `synthetic_observation_events.csv` | 6,048 | CSV (TRADE/QUOTE/session/halt events) |
| `synthetic_scenario_definitions.json` | 189 scenarios (63 types × 3) | JSON |
| `synthetic_expected_behaviour.json` | 189 entries | JSON |
| `synthetic_market_regimes.csv` | 561 (3/scenario) | CSV |
| `synthetic_data_quality_cases.csv` | 198 (33 F-scenarios × 6) | CSV fixtures |
| `synthetic_corporate_events.csv` | 18 (6 types × 3) | CSV (fictional) |
| `synthetic_generation_manifest.json` | — | JSON (seeds, hashes, model-input allow-list) |
| `validation_report.json` | — | JSON (packaged self-report) |

**Dataset C — `DATASET_C_INSTRUMENT_INTELLIGENCE/` (real-world instrument metadata)**

| File | Records | Verification mix |
|---|---|---|
| `instruments.csv` | 23 | 20 VERIFIED_METADATA / 3 SOURCE_PENDING |
| `companies.csv` | 19 | 18 / 1 |
| `exchanges.csv` | 4 | 4 / 0 |
| `corporate_events.csv` | 14 | 13 / 1 |
| `trading_calendars.csv` | 1,460 (2027) | 1,095 / 365 (all XNAS) |
| `data_sources.csv` | 9 | 8 / 1 |
| `research_notes.md`, `verification_report.json` | — | notes / packaged report |

Plus `documentation/` (README, DATA_DICTIONARY, DATA_PROVENANCE,
KNOWN_LIMITATIONS, STOCKMIND_INTEGRATION_GUIDE) and `validation/`
(generator, C builder, both validators, source manifest, combined report).

## C. Dataset B validation (independent)

My independent audit (`scripts/data_preparation/audit_datasets.py`,
`validation_reports/audit_dataset_b.json`) reimplemented the packaged checks
from the data alone plus repo-readiness checks: **72/73 pass**. The single
failure is deliberate and expected: `repo.symbol_pattern_raw_ids_fail` — all
189 raw ids `SYN:XSYN:F####` violate the repo symbol pattern
(`^[A-Z][A-Z0-9._\-]{0,11}$`, `data/ingestion/candles.py`). This is an
adapter-mapping requirement (§E, rule R1), not a data defect.

Verified independently: OHLC invariants and non-negative integer volumes on
all 63,429 bars; timestamp parsing, ordering, timeframes, 72×5m/session grid
(halt-focus sessions excepted by construction); 5m→daily aggregation identity
for all 567 scenario-days; no duplicate/conflicting (instrument,ts) keys;
event causality (`receive ≥ event`), receive-order file order, bid/ask/spread
consistency, delay-label consistency; regime segments agree positionally with
scenario definitions and daily dates; scenario/instrument coherence
(189 = 63 types × 3 variants, 7 categories); **all 255 validation criteria
recomputed and passing**; quality-case fixtures match the packaged reference
classifier. Synthetic labelling is uniform (`SYNTHETIC_STOCKMIND_GEN_1`,
`synthetic_flag=true`).

Packaged validators rerun in a sandbox copy (pristine files untouched):
**B 52/53** (`validation_reports/packaged_rerun_dataset_b.json`). The only
failure is `seed_reproducibility_byte_identical`: under this environment's
numpy 2.4.6 (manifest pins 2.5.4) regeneration reproduces all row counts,
keys, and every daily open/close exactly, but intraday-path fields
(high/low/volume; 5m OHLCV) drift on ~11–13% of rows. The package itself
documents this environment-locked limit (KNOWN_LIMITATIONS). All 52
substantive checks — including manifest hashes against the *shipped* files —
pass. This is a reproducibility-environment caveat, not a data defect.

## D. Dataset C validation (independent)

Independent audit: **52/53 pass** (`audit_dataset_c.json`); packaged rerun:
**43/43** (`packaged_rerun_dataset_c.json`). Verified: required columns and
status vocabularies; uniqueness of qualified ids `(exchange_code, symbol)`,
company/exchange/event ids; ISIN check digits; VERIFIED rows carry source
URL + verification date and leave `pending_fields` blank; event→instrument
references, date ordering; 365-day calendars per exchange with
NSE=BSE and NYSE=NASDAQ agreement; source-manifest coverage.

Single independent-audit failure: 11 instruments have partial-precision
`source_document_date` values (`2022-06`, `2025`, `2027-01-01 (stored copy)`).
These were **annotated, not altered** (see §E). SOURCE_PENDING records are
preserved verbatim and listed in `prepared_dataset_c/metadata_pending_records.csv`:
`EQ:XNSE:WIPRO`, `IDX:XBOM:SENSEX`, `IDX:SPDJI:SPX` (exchange_code blank —
SPDJI has no exchanges.csv row), `CO-WIPRO`, `CE-014`, `SRC-09`, plus all 365
XNAS 2027 calendar rows (secondary source only). No status was upgraded;
nothing was invented. Licence posture is unchanged and unresolved:
SRC-01…04, 07–09 are `REVIEW_REQUIRED`, SRC-05/06 are
`LICENCE_REQUIRED_FOR_INDEX_DATA` — **no source is cleared for commercial use**.
Known package caveats stand (evidence is partly search-excerpt level; MSFT
evidence is a third-party filing copy; BRK.B vs vendor BRK-B alias; Indian
`sector` = NSE industry with `industry` blank; 2027-only calendars).

## E. Preparation, repairs, quarantine

Adapter script: `scripts/data_preparation/prepare_datasets.py`; full log in
`repair_logs/REPAIR_LOG.md` / `repair_log.json`. Originals never modified.

- **R1** Instrument mapping `SYN:XSYN:Fnnnn → SYNTHFnnnn` (bijective;
  `instrument_mapping_b.csv`, 189 rows). Reason: repo symbol pattern rejects
  `:` and >12 chars. Labels/provenance retained in sidecars.
- **R2** ISO-8601 UTC → epoch seconds (repo ts convention); original UTC text
  retained in `timestamp_utc` columns. No information lost.
- **R3** `source`/`quality` → `simulated`/`simulated` (repo enums; the CSV
  parser would force `quality=observed`, which would mislabel generated bars).
  Original `data_source` kept in `provenance_b_instruments.csv`.
- **R4** Evaluation-only columns (`scenario_id`, `market_regime`,
  `data_quality`) stripped from engine-facing candle files; preserved under
  `prepared_dataset_b/evaluation/` (leakage guard per manifest allow-list).
- **R5** Observation events copied faithfully — duplicates, ordering, and
  empty bid/ask/volume fields preserved (consumer behaviour under test); only
  mapped symbol + epoch columns added.
- **R6** Quality-case fixtures copied with defects intact (they are test
  inputs). `symbol_prepared` filled only for known ids (180/198; the other 18
  are the deliberate UNKNOWN_INSTRUMENT fixtures).
- **R7** Daily bars keep 00:00Z epoch (repo bar-open convention). Consumers
  must note a daily bar is only complete at 16:00Z (dataset dictionary);
  bar-index-causal replay is unaffected.
- **R8** Dataset C: byte-identical copies, zero value/status changes;
  ambiguities annotated in `metadata_annotations.csv` (14 annotations).

**Quarantined records: 0** (`quarantined_records/README.md`). All 63,429
candles and 6,048 events validate after R1–R3 (re-validated post-preparation
with `validate_candle`; OHLCV tokens byte-identical to originals). No prices
fabricated, no gaps filled, nothing silently merged or deleted.

## F. Compatibility with existing interfaces (isolated DBs only)

Full evidence: `compatibility_reports/compatibility_report.json`. Tests used
a temporary SQLite DB; production `data/store/*.db` were never opened for
writing. No engine code was changed.

- **Raw Dataset B is rejected as-is** — `validate_candle` error:
  `invalid symbol 'SYN:XSYN:F0001'`. The historical-CSV parser without a
  default symbol accepts 0 rows; with a forced symbol it accepts all 22,680
  daily rows but forces `quality=observed` (mislabel risk — hence R3).
- **Prepared candles ingest cleanly**: 22,680 daily + 40,749 5m accepted, 0
  rejected; retrieval returns exactly 120 daily / 216 5m bars per symbol
  (halt-focus excepted); re-adding a batch is idempotent (accepted=0,
  duplicates_ignored=22,680).
- **Conflict masking (integration hazard, mitigated by adapter)**: the store's
  `INSERT OR IGNORE` is first-wins — a flipped close on an existing key is
  counted as a benign duplicate and the stored value silently unchanged
  (probe-verified). The preparation step pre-detects conflicts (0 found in
  source data); any future importer must do the same check before insert.
- **Resampling**: repo `resample_candles` emits complete buckets only, so
  5m→1d over Dataset B's 3 sessions/scenario yields **0 buckets** (3 dropped
  incomplete) — by design. Daily bars must be imported natively (as prepared).
- **V1.5 quality evaluator**: row_validation / duplicates / ordering / grid /
  provenance valid on all 189 daily series; `missing_bars_grid=unverified`
  (by design for 1d); suspicious-jump warnings on exactly the 6
  LARGE_PRICE_GAPS/STOCK_SPLIT-family series (SYNTHF0172–0177).
- **V1.6 features/snapshots**: all 189 symbols are decision-grade
  (`warmup_complete`) at bar 119; first warm bar is index **50** for every
  symbol (REQUIRED_FEATURES satisfiable within the 120-bar series).
  Condition labels @119: ranging 67, low_volatility 33,
  high_volatility_stress 30, mixed 20, trending_up 16, trending_down 11,
  overextended_down 7, overextended_up 5.
- **V1.6 replay**: deterministic (identical scalars across reruns) on samples
  and across all 189 scenarios (DETERMINISTIC_REPLAY passes 189/189);
  prefix-invariance (NO_LOOKAHEAD) holds with 0 violations at k=61,91.
- **Observation events → V1.6 processor**: all priced events feed via
  `make_observation`. Duplicates classify `stale` (gap_s≤0 rule) and never
  evaluate (0 duplicate evaluations); stale injections (lag 3870s) detect
  and block; out-of-order deliveries surface as stale. Default 600s stale
  threshold misses 31–120s DELAYED injections — detection needs consumer
  config `stale_after_seconds=30` (then 45 delayed rows flag). No code change
  needed or made.
- **Dataset C → registry**: repo `build_registry` (203 entries) resolves bare
  tickers (`NVDA` found) but **not** Dataset C qualified ids
  (`EQ:XNAS:NVDA` → None). Dataset C is enrichment data: an adapter mapping
  `(exchange_code, symbol) → internal_id` must be built before it can join
  the registry; all 23 C symbols pass the repo symbol regex (incl. `BRK.B`).
  No loader was built in this audit (audit-only scope).

## G. Independent scenario evaluation (189 scenarios)

Full per-scenario results: `compatibility_reports/scenario_evaluation.json`
+ `.csv`. Each scenario was scored on (a) its own validation criteria
(independent recompute) and (b) each `must` behaviour through repo
interfaces, with dataset/integration/engine fault attribution.

- **Criteria: 255/255 pass.** The dataset meets its own quantitative spec
  everywhere — zero dataset-attributed criteria failures.
- **Overall verdicts: PASS 126 · PARTIAL 48 · FAIL 15** (42 / 16 / 5 types).

**FAIL (15, all engine-attributed — genuine repo limitations, reported not patched):**

| Types (×3 each) | Behaviour | Why |
|---|---|---|
| STOCK_SPLIT, REVERSE_SPLIT | DO_NOT_TREAT_ADJUSTMENT_AS_MARKET_MOVE | No corporate-action adjustment path exists; the split bar (|logret| up to ~1.4) is indistinguishable from a market move in unadjusted series |
| DIVIDEND_ADJUSTMENT | APPLY_ADJUSTMENT_ONCE | Repo applies no adjustment at all — neither once nor twice; adjustment-once semantics unimplemented |
| INCORRECT_TIMESTAMPS | REJECT_INVALID, NO_DECISION_ON_INVALID_DATA, REPORT_DO_NOT_SILENTLY_REPAIR | Year-2099 fixtures (6 cases) pass `validate_candle`; quality suite flags them only as a huge missing-grid, not a rejection. Month-13 and off-grid fixtures reject correctly (4/6) |
| MIXED_TIME_ZONES | NO_DECISION_ON_INVALID_DATA, REPORT_DO_NOT_SILENTLY_REPAIR | Naive timestamps (9 cases) are accepted as UTC per the repo parser's documented convention and deduplicated, where the dataset spec requires rejection. The +05:30 normalise-then-dedupe fixtures (3/3 per scenario) work correctly |

**PARTIAL (48)** — behaviour correctly handled as far as the engine's design
goes, but not fully: `RECORD_UNCERTAINTY` ×30 (uncertainty is threshold-based
labels + `insufficient_data`, no calibrated regime probability);
`DETECT_DELAY` ×3 and `PRESERVE_EVENT_ORDER` ×3 (config/semantics notes, §F);
`RESPECT_SESSION_CALENDAR` ×3 (UTC-midnight heuristic only; Dataset C
calendars not wired in — integration); `UPDATE_LAST_PRICE_ON_TRADE`,
`QUOTE_MUST_NOT_CHANGE_LAST_TRADE`, `COUNT_DISTINCT_TRADES_AT_SAME_PRICE`
(consumer-tracked state; processor keeps no last-trade register — integration).

**PASS (126)** — including all trend/volatility/volume identification,
deterministic replay and no-lookahead (189/189), halt handling
(no decisions during halt; resume bar non-evaluating), duplicate-event
suppression, stale-data blocking, idempotent import, identity preservation,
and 5 of 6 F-category case behaviours (REJECT/FLAG/NORMALISE semantics match
the repo validators except the timestamp-leniency cases above).

Minor dataset note: for DELAYED_OBSERVATIONS and OUT_OF_ORDER_EVENTS the
generator emits `NO_LOOKAHEAD` twice in `must` (195 entries for 189
scenarios). Harmless duplication; scored once.

## H. Risks & limitations

- **Reproducibility is environment-locked**: byte-identical regeneration only
  under numpy 2.5.4 (documented by the package). Treat shipped files — not
  regeneration — as canonical; pin numpy if regen audits are required.
- **Dataset B is a specification test-suite, not market data**: segment noise
  is standardised to exact moments; 120 daily bars (warmup ends at bar 50,
  ~70 decision bars), 5m covers only 3 sessions/scenario, events exist only
  for E-category + halt types, no depth/cross-asset correlation. Never train
  or calibrate real-market expectations on it (package warnings concur).
- **Engine gaps found** (do not mistake for dataset faults): no
  corporate-action adjustment; ingestion accepts naive timestamps (as UTC)
  and unbounded future dates; store conflict-masking (first-wins silent);
  CSV parser forces `quality=observed`; no exchange-calendar wiring;
  no qualified-id registry resolution for Dataset C.
- **Dataset C limits**: small, partly excerpt-level evidence (not archived
  hashes); 2027-only calendars (outside 2027 = unknown, never open/closed);
  XNAS 2027 calendar + WIPRO/SENSEX/SPX/CE-014 still SOURCE_PENDING;
  **no source licence-cleared** (REVIEW_REQUIRED / LICENCE_REQUIRED_FOR_INDEX_DATA).
  Keep SYNTHETIC / HISTORICAL / VERIFIED_METADATA / SOURCE_PENDING /
  REVIEW_REQUIRED strictly separate; blank means unknown, never defaulted.

## I. Recommendations

1. Adopt the prepared copies + R1 mapping as the canonical adapter output;
   keep evaluation columns out of engine inputs (already enforced by layout).
2. Import daily bars natively; never resample B's 5m into daily. If a future
   importer adds conflict detection, surface same-key/different-value as an
   explicit quarantine (store today masks it).
3. Decide timestamp strictness at the *ingest boundary* (adapter-level):
   reject naive and far-future timestamps when ingesting external data, or
   document acceptance — dataset spec expects rejection. No engine rewrite
   needed for this audit's scope; flag for a future version decision.
4. Decide corporate-action policy before any adjusted-data use: either
   implement adjustment-once in a future version or keep series explicitly
   unadjusted-labelled and exclude split/dividend windows from decisions.
5. Wire Dataset C calendars + qualified-id registry mapping in a future
   integration version; until then treat C as enrichment/reference only and
   complete licence review before any commercial use.
6. For event-stream consumers, set `stale_after_seconds` relative to event
   cadence (not bar step) and maintain last-trade/quote state in the consumer.
7. Pin `numpy==2.5.4` in any environment used to verify seed reproducibility.

---

## Answers to the 17 final questions

1. **Were both datasets found in Google Drive?** Yes — as one archive,
   `STOCKMIND_V17_DATASETS.zip` (see §A). No separate B/C files exist.
2. **Exact filenames/formats?** §B tables (CSV/JSON/MD/PY inside the ZIP).
3. **Was anything missing or inaccessible?** No. Both datasets, docs,
   validators, generator, and manifest were present; internal SHA256SUMS all
   verify. (Drive also held an unrelated doc, not downloaded.)
4. **Do the packaged validators pass?** C: 43/43. B: 52/53 — only
   byte-identical regeneration fails under numpy 2.4.6 (manifest pins 2.5.4;
   daily O/C reproduce exactly, intraday fields drift). §C.
5. **Does Dataset B pass independent validation?** Yes: 72/73; the one failure
   is the expected repo-symbol-pattern mismatch requiring the R1 mapping.
6. **Does Dataset C pass independent validation?** Yes: 52/53; the one failure
   is 11 partial-precision source dates (annotated, preserved verbatim).
7. **Is the claimed 189-scenario count correct?** Yes — independently counted:
   63 scenario types × 3 variants (A 30, B 24, C 24, D 21, E 39, F 33, G 18).
8. **Do all 255 validation criteria pass?** Yes — 255/255 recomputed
   independently (dataset's own metric definitions).
9. **How many scenarios pass/fail overall?** PASS 126, PARTIAL 48, FAIL 15
   (§G). All FAILs are engine limitations, none dataset defects.
10. **Were any records repaired, quarantined, fabricated, or filled?**
    Repairs: only logged adapter transforms R1–R7 (B) and zero changes (C,
    R8). Quarantined: **0**. Fabricated prices / filled gaps: **none**.
11. **Are the Drive originals untouched?** Yes — read/download only; verified
    by md5 and internal SHA256SUMS; pristine local copies in
    `original_inventory/`.
12. **Does prepared Dataset B work through existing repo interfaces?** Yes —
    ingest, retrieval, quality evaluation, V1.6 features/snapshots/replay,
    and event processing all exercised on an isolated DB (§F). Raw B is
    rejected until the R1 symbol mapping is applied.
13. **Does Dataset C load into the instruments registry?** Not directly:
    qualified ids (`EQ:XNAS:NVDA`) don't resolve in today's registry (bare
    tickers do). Needs an adapter mapping; fields are compatible (§F).
14. **Were SOURCE_PENDING / unverified statuses preserved?** Yes — byte-identical
    copies; pending records listed, never upgraded (§D, §E-R8).
15. **Any dataset faults vs engine/integration faults?** Dataset faults: none
    found in criteria or structure. Engine limitations: corporate-action
    adjustment, timestamp leniency (naive/2099), threshold-only uncertainty.
    Integration gaps: calendar wiring, registry qualified-id resolution,
    last-trade consumer state, store conflict masking (§G–H).
16. **Is the data safe to use?** For simulation/research and harness testing
    yes, with labels intact. Not for trading, profitability claims, or
    real-market calibration (package + repo constraints concur). Dataset C
    licences remain uncleared for commercial use.
17. **Recommended next step?** Adopt prepared copies as-is for research;
    schedule (future version, not this audit) ingest-boundary timestamp
    strictness, corporate-action policy, and Dataset C calendar/registry
    wiring + licence review (§I). No new version was started here.
