# V1.9 Stage 8 — Performance & Reproducibility (measured)

**Classification: SYNTHETIC VALIDATION benchmarks.** Scenario S8.1/S8.2
(`historical_data/validation.py`), regression tests in
`tests/v19/test_reproducibility.py`. Numbers below are from a live
`/api/v19/validation/run` execution (run `VAL_11CA708656794049`, sandbox
hardware, single run). **No production performance claim is made** — these are
fixture measurements on this machine only.

## Measured (20,000 synthetic records, S8.1)

| Metric | Measured |
|---|---|
| Ingestion | 20,000 records in 21.16 s → **945.2 records/s** |
| Validation | **269,173.3 records/s** |
| Mapping resolutions | **799,407.3 /s** |
| Replay | 20,000 bars in 0.23 s → **85,964.4 bars/s** |
| DB growth (sidecar + candles) | **9,052,160 bytes** for the run |
| Replay emission hash | `85308cddff07304957ab6477b5e8607e24411fbda6250e9dc09f89317db96b3b2` |
| Replay deterministic | **true** (identical across repeats) |

Full suite wall time via REST POST: 26.6 s including server handling.

## Reproducibility

- Re-ingesting identical fixtures yields identical stored records and
  identical replay `emission_hash` (verified in `test_reproducibility.py`).
- Ingestion is resumable: **Defect D11** — `pipeline.resume()` re-applied the
  original run's stored `limit`, so a resumed ingest accepted **0** further
  records. Fixed: stored limit is dropped on resume unless explicitly
  overridden. S8.2 verifies resume accepts the remaining records and totals
  match a single uninterrupted ingest.

## Defect found during Stage 8/10: SQLite FD leak

Discovered when the full test discover run failed nondeterministically under
repeated in-process suite runs: `OSError: [Errno 24] Too many open files`
raised inside `TemporaryDirectory` cleanup. Root cause: every store's
`_connect()` returned a bare `sqlite3.Connection` used via
`with conn:` — which commits/rolls back but **never closes**. At ulimit 1024
the leak exhausted FDs within ~3 suite runs in one process.

Fix (all 7 stores: `data/store.py`, `historical_data/provenance.py`,
`decision_engine/store.py`, `research_engine/store.py`,
`asset_intelligence/profile_manager/store.py`,
`event_intelligence/event_memory/store.py`,
`cross_asset_intelligence/store.py`): `_connect()` is now a
`@contextmanager` that commits on success, rolls back and re-raises on
exception, and **always closes**.

Measurement after fix: 9,000 store operations (3 stores × 3 op types × 1,000
iterations + overhead) — open FDs before 7, after 7, **delta 0**. The full
v19 discover (70 tests) plus all regression suites now run in-process
repeatedly without exhaustion.

## Caveats

- Single-run numbers on shared sandbox hardware; expect variance.
- Ingestion throughput is dominated by per-record provenance writes; the
  validation/mapping micro-benchmarks measure in-memory paths and are not
  comparable to end-to-end ingestion.
- DB growth figure is for the benchmark's synthetic fixture set, not a
  projection for real data volumes (which V1.9 does not use).
