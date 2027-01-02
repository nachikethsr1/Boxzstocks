# Intelligence & Model Evaluation (V1.2)

V1.2 turns the V1.0 Transformer into a **measured, compared, and reproducible**
system. Everything here runs on deterministic **fictional** synthetic data:
no real market data, no profitability claims, and no assumption that the
Transformer beats the baselines. The numbers below are the actual measured
output of the reference run; rerunning the command reproduces them.

## Run the reference experiment

```bash
python3 -m intelligence.evaluation.run_experiment            # 3 folds, 2 epochs, 1500 bars/symbol
python3 -m intelligence.evaluation.run_experiment --quick    # CI smoke scale (1 epoch, 2 folds, 900 bars)
```

Outputs: `intelligence/artifacts/intelligence_report.json` (same content
copied to `apps/dashboard/public/intelligence.json` for the dashboard),
`intelligence/artifacts/walk_forward_final.pt`, and a registry entry in
`intelligence/registry/registry.json`.

## Evaluation protocol: chronological walk-forward with purge

Classic train/test splits leak future information into training when
sequences overlap. STOCKMIND uses an **expanding-window walk-forward** protocol
(`intelligence/evaluation/walk_forward.py`):

- The final `n_folds × test_frac` windows are split into consecutive test folds.
- For each fold: **train** = all windows before the validation segment,
  **validation** = the segment immediately before the test fold,
  **test** = an unseen future block.
- A **purge gap of `max(horizons) = 60` windows** separates train→validation
  and validation→test. Window *i*'s targets look up to 60 bars ahead, so the
  purge guarantees no training/validation target overlaps a later split's
  inputs — no look-ahead leakage by construction.
- Fold integrity (chronology, disjoint tests, purge widths) is asserted in code
  (`assert_fold_integrity`) and covered by tests, including a negative test that
  a deliberately leaky spec is rejected.

Reference run: 3 folds, 1500 bars/symbol over 6 fictional symbols, purge 60.
Per-fold sizes (window samples across symbols): fold 0 train 2,838 / val 990 /
test 1,236; fold 1 4,074 / 990 / 1,236; fold 2 5,310 / 990 / 1,236.

## Baseline competition

Four forecasters are scored identically (directional accuracy, MAE, RMSE, bias —
overall and per horizon 5/20/60) on the same unseen test windows
(`intelligence/evaluation/metrics.py`, `baselines.py`):

| Model | Definition |
|---|---|
| **Transformer** | StockMindTransformer (5-class regime head in V1.2) |
| **Persistence** | Predicts zero future return (price stays flat) |
| **Moving average** | Trailing-drift extrapolation (mean recent log-return × horizon) |
| **Linear regression** | Ridge on causal summary features |

**Measured results (walk-forward aggregate, mean across folds):**

| Model | Directional acc. | MAE | RMSE | Bias |
|---|---|---|---|---|
| Transformer | 0.5212 | 0.06769 | 0.10731 | +0.0212 |
| Persistence (0) | 0.0000 | 0.06593 | 0.11064 | +0.0245 |
| Moving average | 0.5357 | 0.09981 | 0.17418 | +0.0007 |
| Linear regression | 0.5135 | 0.06579 | 0.10567 | +0.0180 |

Read this honestly:

- **Persistence directional accuracy is 0 by construction** (`sign(0)` never
  matches a non-zero realized return). Its meaningful scores are MAE/RMSE.
- The Transformer (2 epochs, CPU) does **not** beat the linear baseline on MAE
  or RMSE, and does not beat the moving-average baseline on directional
  accuracy. Persistence has the smallest bias-adjusted error scale on this
  noisy fictional generator. **No improvement is claimed.**
- Per-fold detail and per-horizon ±std breakdowns are in the report JSON and
  rendered in the dashboard Intelligence Center.

## Uncertainty calibration

The Gaussian head (log-variance per horizon) is scored in
`intelligence/evaluation/calibration.py`:

- **Coverage vs nominal**: empirical fraction of actuals inside the 50/80/90/95 %
  Gaussian intervals, mean width, and **calibration error** (mean |coverage − nominal|).
- **Error vs predicted uncertainty**: samples binned by predicted σ; RMSE per bin
  plus Spearman correlation between σ and |error| (is the model more uncertain
  exactly where it errs more?).

Reference run (final fold): calibration error **0.0402** across levels, i.e.
measured coverage is on average ~4 percentage points from nominal. All values
are surfaced in the MCP `get_uncertainty_report` tool and the dashboard charts.

## Regime classification

Five classes: `TRENDING_UP`, `TRENDING_DOWN`, `MEAN_REVERTING` (sideways),
`HIGH_VOLATILITY`, `LOW_VOLATILITY`. **Labels are a documented synthetic
heuristic** computed from realized 20-bar return and future volatility in
`intelligence/datasets/sequence_dataset.py::regime_label` — they are *not*
verified real-world regimes and must not be presented as such. Reporting
(`intelligence/evaluation/regime_metrics.py`) includes the confusion matrix and
per-class precision/recall/F1 plus macro averages:

- Reference run (final fold): macro F1 **0.0781** — near chance. The regime head,
  trained briefly on noisy fictional labels, has no demonstrated skill.
  Per-class numbers and the matrix are in the report and dashboard.

## Model registry

`intelligence/registry.py` maintains an append-only JSON index
(`intelligence/registry/registry.json`). Each entry records: model version
(`1.0.0`, `1.1.0`, …), parameter count, dataset id **and SHA-256 dataset
fingerprint** (`datasets.fictional.dataset_fingerprint`), full training config,
seed, training duration, validation + test metrics, feature schema version
(`FEATURE_SCHEMA_VERSION`, currently 1), creation timestamp, and checkpoint
path. Checkpoints stay in `intelligence/artifacts/` (gitignored — large binaries
are not committed); the registry indexes them and reports availability.

Legacy compatibility: pre-V1.2 checkpoints with 4-class regime heads still load
(`num_regimes` is inferred from the saved weights), so V1.0/V1.1 artifacts keep
working.

## MCP intelligence tools

Six new read-only tools join the six V1.1 market-data tools (12 total), all
structured JSON over the shared registry/evaluation backend
(`mcp_server/intelligence_tools.py`):

| Tool | Returns |
|---|---|
| `get_model_info(model_id?)` | Latest/specified model metadata + available versions + checkpoint availability |
| `get_prediction_report(symbol?, model_id?)` | Current predictions for one/all symbols on the registered model's dataset |
| `get_evaluation_metrics(model_id?, section)` | Stored validation/test metrics (incl. walk-forward baseline aggregates) |
| `compare_model_versions(model_ids?)` | Side-by-side registry comparison |
| `get_uncertainty_report(model_id?)` | Coverage/width/calibration error + error-vs-σ bins (stored, else recomputed on the dataset test split) |
| `get_regime_analysis(model_id?)` | Confusion matrix + per-class P/R/F1 (synthetic labels) |

Expected failures (unknown model, missing checkpoint, empty registry) return
`{"error": ...}` payloads — never fabricated numbers.

## Dashboard Intelligence Center

`apps/dashboard/src/components/IntelligenceCenter.tsx` renders, from the report
JSON: model version/parameter count/dataset hash, the baseline-vs-Transformer
table with per-metric winners highlighted, the walk-forward fold chart with
train/validation/test separation and purge gaps, per-fold sizes, per-horizon
MAE, measured-vs-nominal coverage and error-vs-σ charts, regime per-class
metrics + confusion matrix, and registry version history. With no report
present it shows an honest empty state.

## Reproducibility

Same seed + same config ⇒ identical aggregates (model init is seeded per fold,
data generation is deterministic, training is seeded). Bit-exact reproduction
of the reference table requires the same torch/numpy versions; the CI smoke run
(`--quick` scale) plus the test suite guard the machinery:

- `intelligence/tests/test_walk_forward.py` — chronology/purge invariants,
  leaky-spec rejection, end-to-end reproducibility of a tiny experiment.
- `intelligence/tests/test_baselines_metrics.py` — hand-checked metric values,
  persistence/moving-average/ridge behaviour.
- `intelligence/tests/test_calibration_regime.py` — constructed calibration,
  error-vs-σ correlation, hand-checked confusion-matrix F1s.
- `intelligence/tests/test_registry.py` — persistence, version assignment,
  required-field enforcement, fingerprint stability, legacy 4-class loading.
- `intelligence/tests/test_intelligence_mcp.py` — all six tools against a temp
  registry with a real checkpoint; structured-error paths.

## Limitations (honest)

- Fictional generator only — results say nothing about real markets.
- 2-epoch CPU training: the Transformer is undertrained; longer training may
  change rankings, but V1.2 claims nothing beyond what was measured.
- Regime labels are a transparent heuristic, not ground truth.
- Calibration is measured on synthetic data from the same generator the model
  trained on; distribution shift in deployment would degrade it.
