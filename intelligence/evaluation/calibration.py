"""Gaussian uncertainty calibration for the Transformer's log-variance head.

For each horizon the model implies a predictive distribution
N(mu, sigma^2) with sigma = sqrt(exp(log_variance)). Calibration reports:

- **Coverage** at nominal levels (50/80/90/95%): empirical fraction of
  actuals inside the central predictive interval.
- **Interval width**: mean interval width per level (sharper = narrower).
- **Calibration error**: mean |empirical coverage - nominal level|.
- **Error vs predicted uncertainty**: samples binned by predicted sigma;
  a calibrated head shows RMSE rising ~linearly with bin sigma, and a
  positive Spearman correlation between sigma and |error|.
"""

from __future__ import annotations

from statistics import NormalDist

import numpy as np

_NORM = NormalDist()
DEFAULT_LEVELS = (0.5, 0.8, 0.9, 0.95)


def predictive_sigma(log_variance: np.ndarray) -> np.ndarray:
    return np.sqrt(np.exp(np.clip(np.asarray(log_variance, dtype=np.float64), -20.0, 5.0)))


def _z_for_level(level: float) -> float:
    return _NORM.inv_cdf((1.0 + level) / 2.0)


def coverage_and_width(
    y_true: np.ndarray, mu: np.ndarray, sigma: np.ndarray, levels=DEFAULT_LEVELS
) -> dict:
    y_true = np.asarray(y_true, dtype=np.float64)
    mu = np.asarray(mu, dtype=np.float64)
    sigma = np.asarray(sigma, dtype=np.float64)
    coverage: dict[str, float] = {}
    width: dict[str, float] = {}
    errors = []
    for level in levels:
        z = _z_for_level(level)
        inside = np.abs(y_true - mu) <= z * sigma
        coverage[str(level)] = float(np.mean(inside))
        width[str(level)] = float(np.mean(2.0 * z * sigma))
        errors.append(abs(coverage[str(level)] - level))
    return {
        "levels": list(levels),
        "coverage_by_level": coverage,
        "width_by_level": width,
        "calibration_error": float(np.mean(errors)) if errors else 0.0,
    }


def _spearman(a: np.ndarray, b: np.ndarray) -> float:
    if a.size < 3:
        return 0.0

    def ranks(v: np.ndarray) -> np.ndarray:
        order = np.argsort(v)
        ranks_arr = np.empty_like(order, dtype=np.float64)
        ranks_arr[order] = np.arange(len(v), dtype=np.float64)
        return ranks_arr

    ra, rb = ranks(a), ranks(b)
    ra -= ra.mean()
    rb -= rb.mean()
    denom = float(np.sqrt(np.sum(ra**2) * np.sum(rb**2)))
    return float(np.sum(ra * rb) / denom) if denom > 0 else 0.0


def error_vs_uncertainty(
    y_true: np.ndarray, mu: np.ndarray, sigma: np.ndarray, bins: int = 5
) -> dict:
    """Bin by predicted sigma; report per-bin sigma/RMSE/MAE + correlation."""
    err = np.asarray(y_true, dtype=np.float64) - np.asarray(mu, dtype=np.float64)
    sig = np.asarray(sigma, dtype=np.float64).ravel()
    err_flat = err.ravel()
    if sig.size == 0:
        return {"bins": [], "sigma_error_spearman": 0.0}
    quantiles = np.quantile(sig, np.linspace(0, 1, bins + 1))
    quantiles = np.unique(quantiles)
    if len(quantiles) < 2:
        # Constant sigma: a single bin covering everything.
        quantiles = np.array([sig.min(), sig.max()])
        if quantiles[0] == quantiles[1]:
            quantiles = np.array([quantiles[0], quantiles[0] + 1e-12])
    rows = []
    for i in range(len(quantiles) - 1):
        lo, hi = quantiles[i], quantiles[i + 1]
        mask = (sig >= lo) & (sig <= hi) if i == len(quantiles) - 2 else (sig >= lo) & (sig < hi)
        if mask.sum() == 0:
            continue
        rows.append(
            {
                "bin": i,
                "sigma_min": float(lo),
                "sigma_max": float(hi),
                "sigma_mean": float(sig[mask].mean()),
                "rmse": float(np.sqrt(np.mean(err_flat[mask] ** 2))),
                "mae": float(np.mean(np.abs(err_flat[mask]))),
                "count": int(mask.sum()),
            }
        )
    return {
        "bins": rows,
        "sigma_error_spearman": _spearman(sig, np.abs(err_flat)),
    }


def uncertainty_report(
    y_true: np.ndarray,
    mu: np.ndarray,
    log_variance: np.ndarray,
    horizons: tuple[int, ...],
    levels=DEFAULT_LEVELS,
) -> dict:
    sigma = predictive_sigma(log_variance)
    overall = coverage_and_width(y_true, mu, sigma, levels)
    per_horizon: dict[str, dict] = {}
    for i, h in enumerate(horizons):
        sub = coverage_and_width(
            np.asarray(y_true)[:, i], np.asarray(mu)[:, i], sigma[:, i], levels
        )
        per_horizon[str(h)] = {
            "calibration_error": sub["calibration_error"],
            "coverage_by_level": sub["coverage_by_level"],
            "width_by_level": sub["width_by_level"],
        }
    evu = error_vs_uncertainty(y_true, mu, sigma)
    return {
        "levels": list(levels),
        "coverage_by_level": overall["coverage_by_level"],
        "width_by_level": overall["width_by_level"],
        "calibration_error": overall["calibration_error"],
        "per_horizon": per_horizon,
        "bins": evu["bins"],
        "sigma_error_spearman": evu["sigma_error_spearman"],
        "mean_predictive_sigma": float(np.mean(sigma)),
        "note": (
            "Calibration is measured on held-out fictional test windows. "
            "Coverage near nominal + width narrow = sharp and calibrated; "
            "coverage far from nominal means the uncertainty head is mis calibrated "
            "on this data regardless of point-forecast quality."
        ),
    }
