# V1.9 Architecture Review

**Scope:** validation-focused release on the V1.8 historical-data
infrastructure. No architectural redesign was performed; working components
(adapters, mapping, timestamp/session engine, corporate-action engine,
provenance store, licensing gates, ingestion pipeline, sidecar stores, replay)
were audited in place and defect-fixed where probes proved a defect.
Baseline audit: `reports/v19/BASELINE_V18_AUDIT.md`.

## Defect register (all fixed, all with regression coverage)

| ID | Defect | Evidence | Fix |
|---|---|---|---|
| D1 | `SCHEDULED_OPEN`→UNKNOWN (1,004 rows); `EARLY_CLOSE` treated as closed, 0 expected bars | Probe P2, XNYS 2027-11-26 | `_normalize_session_status`; early-close keeps hours; `is_trading_day` true for EARLY_CLOSE |
| D2 | Daily-bar session probe → `NON_TRADING_DAY` on XNAS Mondays | Probe P4 | +12h probe offset for daily bars |
| D3 | Duplicate corporate action applied twice (bar0 25.0 vs correct 50.0) | Probe P1 | Event-identity dedupe; `duplicate_event_skipped` audit |
| D4 | No announcement gating → future-action leakage into earlier bars | S2.2 (1000.0 vs 500.0) | `announcement_ts` + `apply(as_of_ts=…)` |
| D5 | Mixed adjusted/unadjusted bases undetectable | S1.5 (5 quarantined) | `ADJUSTMENT_BASIS_MIX` quarantine in pipeline |
| D6 | Implicit first-wins hid provider conflicts | S4.2 | Opt-in `provider_priority` + `replace_candle` + `conflict_resolutions` log |
| D7 | Purge=60 < needed 123 → 63-bar train/test overlap | Probe P3, S6.2 | Purge = `seq_len + max_horizon − 1`; shrink validation only, never purge |
| D8 | `compare_models` features = payload keys − 3 (label leakage by construction) | Probe P5, S6.3 | Catalog whitelist; purge = horizon + max lookback |
| D9 | Feature windows silently bridged data gaps | S3.x | Always emit `gaps`/`gap_count`; `strict_gaps` segmented mode |
| D10 | Decision `_last` observation could regress on late data | S5.4 | Monotonic `_last` by event time |
| D11 | `pipeline.resume()` re-applied stored `limit` → 0 further records accepted | S8.2 | Drop stored limit on resume unless overridden |
| D12 | Out-of-order counted globally per symbol (false positives across streams) | S5.2 | Count per `(provider_symbol, exchange)` stream |
| FD | SQLite connections never closed (`with conn:` commits only) → EMFILE in-process | Discover-run failure, `traceback_tail` evidence | Closing `@contextmanager _connect` in all 7 stores; measured FD delta 0 / 9,000 ops |

## What was deliberately NOT changed

- Storage model (SQLite sidecars, `INSERT OR IGNORE` primitive) — behaviour
  layered above it (priority supersession, quarantine) achieves the guarantees
  without schema redesign.
- Adapter/mapping interfaces — extended additively (`provider_priority`,
  rename tolerance documented, never merging exchanges).
- Licensing gates and Dataset A/B/C separation — untouched; Dataset B keeps
  its SYNTHETIC classification everywhere; Dataset A remains research-only
  with 0 market records.
- V1.6 decision-history semantics — only the monotonic-`_last` defect (D10)
  was repaired; deterministic-ID INSERT OR IGNORE preserved.
- Pre-existing feature divergences between `intelligence/architecture/` and
  `research_engine/` (prefix-mean/RSI seeding vs None-masking) — documented,
  causal, left as-is.

## New in V1.9

- `historical_data/validation.py` — 31-scenario adversarial suite
  (`ValidationService`; runs persisted to provenance `validation_runs`;
  scenario exceptions capture `traceback_tail` evidence).
- `/api/v19/*` REST endpoints (overview, latest, POST run) in
  `data/rest_api.py`.
- Dashboard V1.9 center (`api/v19.ts`, `components/v19/`) — synthetic-labelled
  throughout; failed scenarios are displayed, never hidden.
- `tests/v19/` — 70 tests, including detector-must-fail leakage tests and an
  exact-phrase/number regression suite; CI step added.

## Honest limitations

- Validation is fixture-based by design (no unauthorised data was or will be
  used); multi-action-per-instrument chains and non-standard provider factor
  encodings are covered only synthetically, with unsupported formats reported
  explicitly.
- Performance numbers are single-run sandbox measurements (Stage 8 report),
  not production claims.
- Unit/integration green ≠ proof of correctness against future providers;
  the suite is adversarial within the V1.8 architecture it audits.
