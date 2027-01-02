"""Fold evaluation assembly: Transformer vs baselines, uncertainty, regime.

``evaluate_fold`` runs one walk-forward fold end-to-end (model already
trained by the caller): regression metrics for the Transformer and the
three baselines on identical test windows, Gaussian calibration from the
uncertainty head, and regime classification reporting. ``build_report``
assembles the intelligence-report v1 document consumed by the registry,
the MCP tools and the dashboard.
"""

from __future__ import annotations

import numpy as np
import torch
from torch.utils.data import ConcatDataset, DataLoader

from intelligence.architecture.features import build_features
from intelligence.architecture.model import REGIME_CLASSES, ModelConfig
from intelligence.datasets.sequence_dataset import SequenceDataset
from intelligence.evaluation import baselines as baseline_module
from intelligence.evaluation.calibration import uncertainty_report
from intelligence.evaluation.metrics import regression_metrics
from intelligence.evaluation.regime_metrics import classification_metrics
from intelligence.evaluation.walk_forward import FoldSpec

REPORT_SCHEMA_VERSION = 1


def fold_datasets(
    bars_by_symbol: dict,
    spec: FoldSpec,
    seq_len: int,
    horizons: tuple[int, ...],
) -> dict[str, list[SequenceDataset]]:
    """Per-split SequenceDatasets for one fold (same window ends per symbol)."""
    max_horizon = max(horizons)
    splits: dict[str, list[SequenceDataset]] = {"train": [], "val": [], "test": []}
    for symbol, bars in bars_by_symbol.items():
        features = build_features(bars)
        last_end = len(bars["close"]) - 1 - max_horizon
        ends = np.arange(seq_len - 1, last_end + 1)
        idx = spec.indices(ends)
        for name in ("train", "val", "test"):
            if len(idx[name]):
                splits[name].append(
                    SequenceDataset(bars, features, idx[name], seq_len, horizons)
                )
    return splits


def _collect_targets(datasets: list[SequenceDataset]):
    ys, regimes = [], []
    for ds in datasets:
        for i in range(len(ds)):
            item = ds[i]
            ys.append(item["y_returns"].numpy())
            regimes.append(int(item["y_regime"]))
    return (
        np.array(ys, dtype=np.float64) if ys else np.zeros((0, 3)),
        np.array(regimes, dtype=np.int64),
    )


def collect_model_outputs(model, datasets: list[SequenceDataset], device, batch_size: int = 256) -> dict:
    if not datasets:
        return {
            "y_returns": np.zeros((0, model.config.num_horizons)),
            "mu": np.zeros((0, model.config.num_horizons)),
            "logvar": np.zeros((0, model.config.num_horizons)),
            "y_regime": np.zeros((0,), dtype=np.int64),
            "regime_pred": np.zeros((0,), dtype=np.int64),
        }
    loader = DataLoader(ConcatDataset(datasets), batch_size=batch_size, shuffle=False)
    model.to(device)
    model.eval()
    ys, mus, lvs, yrs, rps = [], [], [], [], []
    with torch.no_grad():
        for batch in loader:
            out = model(batch["x"].to(device))
            ys.append(batch["y_returns"].cpu().numpy())
            mus.append(out["expected_returns"].cpu().numpy())
            lvs.append(out["log_variance"].cpu().numpy())
            yrs.append(batch["y_regime"].cpu().numpy())
            rps.append(out["regime_logits"].argmax(dim=-1).cpu().numpy())
    return {
        "y_returns": np.concatenate(ys),
        "mu": np.concatenate(mus),
        "logvar": np.concatenate(lvs),
        "y_regime": np.concatenate(yrs),
        "regime_pred": np.concatenate(rps),
    }


def _baseline_predictions(fold: dict[str, list[SequenceDataset]], horizons) -> dict[str, np.ndarray]:
    """Persistence / moving-average / linear predictions on the test windows,
    row-aligned with ``collect_model_outputs`` on the same test datasets."""
    preds: dict[str, list[np.ndarray]] = {"persistence": [], "moving_average": [], "linear_regression": []}

    # Linear baseline: fit on train windows (summaries), predict test.
    x_train, y_train = [], []
    for ds in fold["train"]:
        ends = ds.window_ends
        x_train.append(baseline_module.window_summary_features(ds.features, ds.close, ends))
        y_train.append(_collect_targets([ds])[0])
    linear = baseline_module.LinearRegressionBaseline(alpha=1.0)
    if x_train:
        linear.fit(np.concatenate(x_train), np.concatenate(y_train))

    for ds in fold["test"]:
        ends = ds.window_ends
        preds["persistence"].append(
            baseline_module.persistence_expected_returns(ends, horizons)
        )
        preds["moving_average"].append(
            baseline_module.moving_average_expected_returns(ds.close, ends, horizons)
        )
        x_test = baseline_module.window_summary_features(ds.features, ds.close, ends)
        preds["linear_regression"].append(linear.predict(x_test))
    return {name: np.concatenate(parts) if parts else np.zeros((0, len(horizons))) for name, parts in preds.items()}


def evaluate_fold(model, fold: dict[str, list[SequenceDataset]], device=None) -> dict:
    """Evaluate the trained Transformer vs baselines on one fold's test split."""
    device = device or torch.device("cpu")
    config: ModelConfig = model.config
    horizons = config.horizons

    test_out = collect_model_outputs(model, fold["test"], device)
    val_out = collect_model_outputs(model, fold["val"], device)
    y_test = test_out["y_returns"]

    models: dict[str, dict] = {}
    models["transformer"] = regression_metrics(y_test, test_out["mu"], horizons)
    for name, pred in _baseline_predictions(fold, horizons).items():
        models[name] = regression_metrics(y_test, pred, horizons)

    val_metrics = regression_metrics(val_out["y_returns"], val_out["mu"], horizons) if len(val_out["mu"]) else {}

    labels = REGIME_CLASSES[: config.num_regimes]
    regime = classification_metrics(test_out["y_regime"], test_out["regime_pred"], labels)
    uncertainty = uncertainty_report(y_test, test_out["mu"], test_out["logvar"], horizons)

    return {
        "models": models,
        "validation_transformer": val_metrics,
        "uncertainty": uncertainty,
        "regime": regime,
        "n_train": sum(len(ds) for ds in fold["train"]),
        "n_val": sum(len(ds) for ds in fold["val"]),
        "n_test": int(y_test.shape[0]),
    }


def aggregate_models(fold_results: list[dict]) -> dict:
    """Mean/std across folds for every model's overall + per-horizon metrics."""
    names = list(fold_results[0]["models"].keys()) if fold_results else []
    aggregate: dict[str, dict] = {}
    metric_keys = ("directional_accuracy", "mae", "rmse", "bias")
    for name in names:
        entry: dict = {"overall": {}, "per_horizon": {}}
        for key in metric_keys:
            vals = np.array([fr["models"][name]["overall"][key] for fr in fold_results], dtype=np.float64)
            entry["overall"][key] = {
                "mean": float(vals.mean()),
                "std": float(vals.std()),
                "folds": [float(v) for v in vals],
            }
        horizons = fold_results[0]["models"][name]["per_horizon"].keys()
        for h in horizons:
            entry["per_horizon"][h] = {}
            for key in metric_keys:
                vals = np.array(
                    [fr["models"][name]["per_horizon"][h][key] for fr in fold_results], dtype=np.float64
                )
                entry["per_horizon"][h][key] = {
                    "mean": float(vals.mean()),
                    "std": float(vals.std()),
                    "folds": [float(v) for v in vals],
                }
        aggregate[name] = entry
    return aggregate


def validate_report(report: dict) -> list[str]:
    errors: list[str] = []
    if report.get("schema_version") != REPORT_SCHEMA_VERSION:
        errors.append("schema_version must be 1")
    wf = report.get("walk_forward", {})
    if not wf.get("folds"):
        errors.append("walk_forward.folds missing/empty")
    if "aggregate" not in wf:
        errors.append("walk_forward.aggregate missing")
    for model_name in ("transformer", "persistence", "moving_average", "linear_regression"):
        if model_name not in wf.get("aggregate", {}):
            errors.append(f"aggregate missing model {model_name}")
    if "uncertainty" not in report:
        errors.append("uncertainty section missing")
    if "regime" not in report:
        errors.append("regime section missing")
    if not report.get("disclaimer"):
        errors.append("disclaimer missing")
    return errors
