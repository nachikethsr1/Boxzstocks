"""Baseline forecasters the Transformer must be compared against.

All baselines predict log-returns at the same horizons from the same
causal windows as the Transformer, fitted only on training passages:

- **Persistence**: ŷ_h = 0 (last price carried forward — "no change").
- **Moving-average drift**: ŷ_h = h × mean(log-return over the last
  ``ma_window`` bars ending at the window end) — trailing-drift extrapolation.
- **Linear regression (ridge)**: closed-form ridge on summary features of
  each window (last-bar features, window-mean features, and 1/5/20-bar
  log-returns), standardised on the training windows.

Baselines exist to keep the Transformer honest: it is only "better" where
these numbers demonstrably say so.
"""

from __future__ import annotations

import numpy as np

BASELINE_NAMES = ("persistence", "moving_average", "linear_regression")


def _log_returns(closes: np.ndarray) -> np.ndarray:
    out = np.zeros_like(closes, dtype=np.float64)
    if len(closes) > 1:
        out[1:] = np.log(np.maximum(closes[1:], 1e-12) / np.maximum(closes[:-1], 1e-12))
    return out


def persistence_expected_returns(ends: np.ndarray, horizons: tuple[int, ...]) -> np.ndarray:
    """Last observed price carried forward → zero log-return at all horizons."""
    return np.zeros((len(ends), len(horizons)), dtype=np.float64)


def moving_average_expected_returns(
    closes: np.ndarray, ends: np.ndarray, horizons: tuple[int, ...], ma_window: int = 20
) -> np.ndarray:
    """Trailing-drift extrapolation from the mean log-return of the last
    ``ma_window`` bars up to and including each window end."""
    logret = _log_returns(np.asarray(closes, dtype=np.float64))
    csum = np.concatenate([[0.0], np.cumsum(logret)])
    preds = np.zeros((len(ends), len(horizons)), dtype=np.float64)
    for j, end in enumerate(ends):
        end = int(end)
        start = max(0, end - ma_window + 1)
        drift = (csum[end + 1] - csum[start]) / max(end + 1 - start, 1)
        for i, h in enumerate(horizons):
            preds[j, i] = drift * h
    return preds


def window_summary_features(
    features: np.ndarray, closes: np.ndarray, ends: np.ndarray
) -> np.ndarray:
    """Per-window summary features for the linear baseline.

    Layout (27 dims for 12-dim bar features): last-bar features (12),
    window-mean features (12), and log-returns over 1/5/20 bars ending at
    the window end (3). All causal.
    """
    features = np.asarray(features, dtype=np.float64)
    closes = np.asarray(closes, dtype=np.float64)
    out = np.zeros((len(ends), features.shape[1] * 2 + 3), dtype=np.float64)
    eps = 1e-12
    for j, end_raw in enumerate(ends):
        end = int(end_raw)
        last = features[end]
        start = max(0, end - 63)
        mean_feat = features[start : end + 1].mean(axis=0)
        r1 = np.log(max(closes[end], eps) / max(closes[end - 1], eps)) if end >= 1 else 0.0
        r5 = np.log(max(closes[end], eps) / max(closes[end - 5], eps)) if end >= 5 else 0.0
        r20 = np.log(max(closes[end], eps) / max(closes[end - 20], eps)) if end >= 20 else 0.0
        out[j] = np.concatenate([last, mean_feat, [r1, r5, r20]])
    return out


class LinearRegressionBaseline:
    """Ridge regression on window summary features (closed form)."""

    def __init__(self, alpha: float = 1.0) -> None:
        self.alpha = float(alpha)
        self.mean_: np.ndarray | None = None
        self.scale_: np.ndarray | None = None
        self.coef_: np.ndarray | None = None  # (D, H)
        self.intercept_: np.ndarray | None = None

    def fit(self, x: np.ndarray, y: np.ndarray) -> "LinearRegressionBaseline":
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        self.mean_ = x.mean(axis=0)
        self.scale_ = x.std(axis=0)
        self.scale_[self.scale_ == 0.0] = 1.0
        xs = (x - self.mean_) / self.scale_
        self.intercept_ = y.mean(axis=0)
        yc = y - self.intercept_
        d = x.shape[1]
        gram = xs.T @ xs + self.alpha * np.eye(d)
        self.coef_ = np.linalg.solve(gram, xs.T @ yc)
        return self

    def predict(self, x: np.ndarray) -> np.ndarray:
        if self.coef_ is None or self.mean_ is None or self.scale_ is None or self.intercept_ is None:
            raise RuntimeError("LinearRegressionBaseline.predict called before fit")
        xs = (np.asarray(x, dtype=np.float64) - self.mean_) / self.scale_
        return xs @ self.coef_ + self.intercept_
