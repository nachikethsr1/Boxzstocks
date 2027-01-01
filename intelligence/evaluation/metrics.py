"""Forecast error metrics shared by all model/baseline comparisons.

Definitions (per horizon, and pooled overall):
- directional_accuracy: fraction where sign(prediction) == sign(actual).
  A prediction of exactly 0 counts correct only when the actual return is
  exactly 0 (so the persistence baseline scores 0 directional accuracy by
  construction — its MAE/RMSE are the meaningful comparison).
- MAE / RMSE: mean absolute / root-mean-squared error of log-returns.
- bias: mean(prediction - actual); positive = systematically over-forecasting.
"""

from __future__ import annotations

import numpy as np


def regression_metrics(
    y_true: np.ndarray, y_pred: np.ndarray, horizons: tuple[int, ...]
) -> dict:
    y_true = np.asarray(y_true, dtype=np.float64)
    y_pred = np.asarray(y_pred, dtype=np.float64)
    if y_true.shape != y_pred.shape:
        raise ValueError(f"shape mismatch: y_true {y_true.shape} vs y_pred {y_pred.shape}")
    if y_true.ndim != 2 or y_true.shape[1] != len(horizons):
        raise ValueError(f"expected (n, {len(horizons)}) arrays, got {y_true.shape}")

    per_horizon: dict[str, dict] = {}
    for i, h in enumerate(horizons):
        err = y_pred[:, i] - y_true[:, i]
        per_horizon[str(h)] = {
            "directional_accuracy": float(np.mean(np.sign(y_pred[:, i]) == np.sign(y_true[:, i]))),
            "mae": float(np.mean(np.abs(err))),
            "rmse": float(np.sqrt(np.mean(err**2))),
            "bias": float(np.mean(err)),
            "n": int(y_true.shape[0]),
        }
    err_all = (y_pred - y_true).ravel()
    overall = {
        "directional_accuracy": float(np.mean(np.sign(y_pred) == np.sign(y_true))),
        "mae": float(np.mean(np.abs(err_all))),
        "rmse": float(np.sqrt(np.mean(err_all**2))),
        "bias": float(np.mean(err_all)),
        "n": int(err_all.size),
    }
    return {"per_horizon": per_horizon, "overall": overall}
