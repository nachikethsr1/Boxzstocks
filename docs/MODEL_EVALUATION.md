# Model Evaluation (V1.5 §13) — honest record

## Standing findings (unchanged, not rewritten)

1. **V1.2 Transformer vs baselines** (fictional data, purge-60 walk-forward):
   Transformer dir-acc 0.5212 / MAE 0.06769; persistence MAE 0.06593; linear
   MAE 0.06579. **The Transformer did not beat the baselines.**
2. **V1.2 regime collapse**: all 1,236 predictions were `TRENDING_DOWN`;
   macro-F1 0.078125. The collapsed head is never reused as ground truth.
   V1.4 replaced it with rule-defined regimes; `class_balance_report` here
   detects single-class collapse mechanically.
3. **V1.3 event probabilities ≈ climatology** on every asset (no skill).
4. **EXPX_007 (V1.4)**: cross-asset features did not improve direction
   prediction (0.5888 vs 0.5902 own-only).
5. **Parameter counts reconciled**: registry 10,978,191 (5-regime,
   authoritative) vs stale `state.json` 10,977,806 (legacy 4-regime); Δ=385
   is the regime-head change.

## V1.5 ML comparison (`research_engine/ml_research.py`)

Task: predict log-return `horizon` bars ahead (default 12) from causal
features. Chronological 60/20/20 with **purge = horizon** at both
boundaries; standardisation fit on train only; final test untouched by
selection. Families: persistence-zero, ridge (closed form), logistic
direction (numpy GD), small MLP (PyTorch CPU, `Linear(d→32)→ReLU→Linear(32→1)`,
skipped with explicit reason if unavailable).

Measured on the untouched test splits (synthetic data — rankings do **not**
transfer to real markets):

| Asset | Persistence dir-acc | Ridge | Logistic | MLP |
| --- | --- | --- | --- | --- |
| SYNTH_NVDA | 0.554 | 0.630 | 0.637 (Brier 0.223 < clim.) | 0.607 |
| SYNTH_AAPL | 0.505 | 0.623 | 0.626 (Brier 0.227) | 0.594 |

Simple models beating persistence on these synthetic splits is reported as
measured — with the caveats that (a) the data is synthetic with strong
generator trends in the test windows, (b) a single split on one instrument
proves nothing general, and (c) the V1.2 Transformer comparison stands as
recorded (it is not re-run here because its regime head collapsed).
Logistic probabilities are reported with Brier score vs climatology and
10-bin calibration — uncalibrated scores are never called reliable
probabilities without those numbers.

## Registry

V1.5 evaluations are stored in `research_model_evaluations` (eval ID,
symbol, horizon, dataset hash, full results incl. parameter counts and
calibration bins) and as `ml_comparison` experiments. The V1.2
`intelligence/registry.py` remains the Transformer registry of record.
Zero-return baseline handling: persistence predicts exactly 0 and its
directional accuracy is computed honestly (predicting "up" only on >0),
per §23.6 — checked in tests.
