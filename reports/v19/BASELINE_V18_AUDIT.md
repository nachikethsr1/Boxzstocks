# STOCKMIND V1.9 Stage 0 — Baseline Audit of V1.8 (verified 2027-01-02)

Repository HEAD at inspection: `24245d4` (branch `arena/fe1acb3d-boxzstocks`),
CI runs `53315588446` + `53315593361` **success** (verified via `gh run list`,
not assumed from the task text). Working tree clean.

Baseline test execution (local, before any V1.9 change):

- `tests/v18`: **84/84 OK** (9.1s)
- `intelligence/tests`: **45/45 OK** (9.9s)

## Implementation map (actual paths/contracts inspected)

| Area | Path | Contract relied on by V1.9 |
|---|---|---|
| Adapters | `historical_data/adapters.py` | `TimestampConvention.to_epoch_seconds` (s/ms/ns/ISO), `RawRecord` originals, `MockAdapter` (untagged pass-through), `LicensedProviderAdapter.fetch` raises |
| Mapping | `historical_data/mapping.py` | Dataset C canonical IDs; `resolve()` never falls back across exchanges; persisted engine-symbol minting |
| Timestamps | `historical_data/timestamps.py` | `CalendarStore.load_dataset_c`, `validate_bar` (strict/warn/off), `expected_bar_starts`, UNKNOWN honesty |
| Corporate actions | `historical_data/corporate_actions.py` | Pure `AdjustmentEngine.apply`, backward factors, audit entries, Dataset B/C loaders |
| Provenance/gates | `historical_data/provenance.py` | `record_provenance` PK per provider, `content_hash`, quarantine, `LicensingGate` (training = EXPLICITLY_ALLOWED or recorded approval) |
| Pipeline | `historical_data/pipeline.py` | Gate-first, content-hash dup/conflict, cross-provider engine-symbol guard, resume cursors, missing enumeration, sidecar-only writes |
| Service/REST | `historical_data/service.py`, `data/rest_api.py` (`/api/v18/*`) | Sidecar DB derivation; additive versioned dispatch pattern |
| ML research | `research_engine/features.py`, `research_engine/ml_research.py` | Causal trailing features; chronological 60/20/20, purge=horizon, train-only scaler |
| Transformer data | `intelligence/datasets/sequence_dataset.py`, `intelligence/evaluation/walk_forward.py` | Chronological splits with purge; causal `build_features` |
| Decisions | `decision_engine/observations.py`, `snapshots.py`, `store.py` | Event/receive timestamps preserved; store tables are `INSERT OR IGNORE` (append-only history) |

## Defects confirmed empirically (expected vs actual, before fixes)

| ID | Severity | Location | Evidence |
|---|---|---|---|
| D1 | **Critical** | `CalendarStore.load_dataset_c` | Dataset C uses `SCHEDULED_OPEN` (1,002 rows) — not in the exact-match trading-hint set, so **every real trading day loads as UNKNOWN** (loaded counts: UNKNOWN 1004, HOLIDAY 38, WEEKEND 416, EARLY_CLOSE 2). `EARLY_CLOSE` (XNYS 2027-11-26 09:30–13:00) also treated as a *closed* day: `is_trading_day=False`, 0 expected bars. V1.8 tests only asserted HOLIDAY/WEEKEND rows, so this passed CI. |
| D2 | High | `TimestampEngine.validate_bar` | Daily bar Mon 2027-01-04 00:00 UTC on XNAS → local Sunday evening → `NON_TRADING_DAY` warning, while `expected_bar_starts` emits that same ts as a Monday trading bar. Validation and expectation disagree for US daily bars. |
| D3 | High | `AdjustmentEngine.apply` | Duplicate event in list applied twice: split factor 0.5 → first close 50.0 (once) vs **25.0** (duplicated list). Stage 1 requirement violated. |
| D4 | High | `corporate_actions` / pipeline | No announcement-vs-effective distinction and no as-of adjustment: a full-history adjusted series leaks not-yet-announced actions into earlier bars used for decisions/features. |
| D5 | Medium | `pipeline.py` | Mixed adjustment bases: an `adjusted` bar identical in values to stored `unadjusted` bars is counted a plain duplicate — provenance then holds both bases under one engine symbol with no detection. |
| D6 | Medium | `pipeline.py` | Cross-provider conflicts are first-stored-wins implicitly; no explicit/configurable provider priority, no resolution log (quarantine only). Stage 4 requires explicit, configurable, logged resolution. |
| D7 | High (research safety) | `chronological_window_split`, `make_walk_forward_folds` | Purge = `max_horizon` (60) window positions with seq_len 64: train labels reach bar 822 while validation inputs start at bar 760 — **63 bars of train-label period inside later-split input windows**. Docstrings claim disjointness that does not hold. |
| D8 | High (research safety) | `ml_research.compare_models` | (a) Purge (=horizon rows/side) ignores feature lookback (up to 50 bars): train-label period overlaps validation/test feature windows. (b) Default feature set = *all payload keys* minus 3 exclusions — any extra key (e.g. a label/regime column injected into the payload) silently becomes a predictive feature. |
| D9 | Medium | `research_engine/features.compute_features` | Features bridge missing bars (returns computed across gaps) with no gap information in the payload. Catalog documents row-wise computation, but consumers cannot tell a bridged feature from a genuine one. |
| D10 | Low | `ObservationProcessor.classify` | `_last` overwritten unconditionally: a stale/out-of-order delivery corrupts the next classification's gap basis and `freshness()` state. |

## Verified-sound areas (no change planned)

- Licensing gates: training denied for UNCLEAR/NOT_DOCUMENTED/not-configured; decisions persisted. Re-verified by V1.9 tests.
- Pipeline idempotency/resume/conflict quarantine (V1.8) — extended, not redesigned.
- Decision store append-only (`INSERT OR IGNORE`); snapshots trailing-only; `data/indicators.py` and `intelligence/architecture/features.build_features` causal (prefix-invariant) — to be re-proven by V1.9 leakage tests.
- Dataset B regime labels are **not** consumed as features anywhere in engine/ML code (grep-verified); V1.9 adds a regression test.

## V1.9 fix plan

D1–D10 fixed minimally in place (see completion report for per-defect
evidence), adversarial scenario suites per stage in `tests/v19/`, a runnable
validation service (`historical_data/validation.py`) behind `/api/v19/*` +
dashboard section, and measured benchmarks (no extrapolated claims).
