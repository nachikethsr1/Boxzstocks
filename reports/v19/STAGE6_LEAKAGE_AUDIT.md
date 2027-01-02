# V1.9 Stage 6 — ML Leakage Audit

**Classification: SYNTHETIC VALIDATION** (detector tests use synthetic leaky
fixtures). Scenarios S6.1–S6.5, tests in `tests/v19/test_stage6_leakage.py`.
Pipeline inspected end-to-end: `intelligence/datasets/sequence_dataset.py`,
`intelligence/evaluation/walk_forward.py`, `run_experiment.py`,
`intelligence/training/train.py`, `research_engine/ml_research.py`,
`research_engine/features.py`.

## Defects found and fixed

- **D7 (insufficient purge):** Pre-fix probe P3 showed a **63-bar overlap**
  between train and test windows: purge was fixed at 60 while a sequence of
  length 60 with horizon 4 needs `seq_len + max_horizon − 1 = 123` bars
  purged. Fixed in the sequence dataset, walk-forward splitter, and
  `run_experiment.py` (computed purge). Post-fix overlap: **0 bars** (S6.2:
  old formula (63, 63) → new formula (0, 0)). Validation split shrinks first;
  purge is never shrunk to fit (that guard caused one regression-test failure
  during development and was fixed by shrinking validation only).
- **D8 (payload keys as features):** Probe P5 showed `compare_models` default
  feature list = payload keys − 3 — i.e. *any* column in the payload, including
  label-derived ones, could become a feature. Fixed: `ml_research.py` now uses
  an explicit catalog whitelist, and its purge = `horizon + max feature
  lookback`. S6.3: smuggled label-like features admitted = `[]`,
  purge_rows = 62.
- **D9 (silent gap bridging):** Feature windows previously bridged missing
  bars without recording it; now `gaps`/`gap_count` are always emitted and
  `strict_gaps=True` segments windows (see Stage 3 report).

## Verified clean (no defect)

- Chronological train/validation/test splitting everywhere (no random shuffle
  on time series).
- Scalers/preprocessors fit on train only (S6.5); fitting on the full series
  is detected by the tests.
- Feature timestamps strictly precede target timestamps; sequence labels are
  future-derived **targets only**, never inputs.
- Prefix invariance: features computed at time T are unchanged by appending
  future bars (S6.4) — the operational definition of "no future-derived
  features".
- Synthetic labels are not predictive shortcuts: no feature in the catalog
  whitelist is derived from the synthetic label generator.

## Detectors are proven to fail

`tests/v19/test_stage6_leakage.py` includes a deliberately leaky wrapper
(future-shifted feature) and asserts the prefix-invariance / timestamp checks
**fail** on it — the audit can actually catch leakage, not just pass vacuously.
Model selection uses the purged chronological splits only; no test-set
information enters selection.

## Exact numbers

- Pre-fix overlap (probe P3): 63 bars. Post-fix: 0.
- S6.2 old-vs-new purge overlap: (63, 63) → (0, 0).
- S6.3 smuggled features admitted: `[]`; purge_rows 62.

## Known limitations / divergences (unchanged, pre-existing)

- `intelligence/architecture/features.py` uses prefix-mean semantics and
  RSI=50 pre-seeding, diverging from `research_engine` None-masking. This is a
  documented pre-existing divergence, not introduced by V1.9; both paths are
  causal (prefix-only), so neither leaks the future.
- `macd_signal` is zero-filled then masked for the first 33 bars in the
  architecture path. Causal, but consumers must respect the mask.
- Chronological walk-forward is available and exercised; expanding-window
  vs rolling-window choice remains an experiment configuration, not enforced
  globally.
