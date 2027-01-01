"""Uncertainty calibration + regime classification metric tests."""

import unittest

import numpy as np

from intelligence.evaluation.calibration import (
    coverage_and_width,
    error_vs_uncertainty,
    predictive_sigma,
    uncertainty_report,
)
from intelligence.evaluation.regime_metrics import classification_metrics, confusion_matrix

LABELS = ("TRENDING_UP", "TRENDING_DOWN", "MEAN_REVERTING", "HIGH_VOLATILITY", "LOW_VOLATILITY")


class TestCalibration(unittest.TestCase):
    def test_predictive_sigma(self):
        sigma = predictive_sigma(np.log(np.array([0.04, 0.09])))
        self.assertAlmostEqual(float(sigma[0]), 0.2)
        self.assertAlmostEqual(float(sigma[1]), 0.3)

    def test_perfectly_constructed_calibration(self):
        # Deterministic symmetric z-scores repeated: coverage at 90% should
        # be high (all |z| <= 1.65 -> inside 90% interval z=1.645... use exact quantiles).
        from statistics import NormalDist

        nd = NormalDist()
        probs = [0.025, 0.1, 0.25, 0.4, 0.5, 0.6, 0.75, 0.9, 0.975]
        zs = np.array([nd.inv_cdf(p) for p in probs] * 20)
        sigma = np.full_like(zs, 0.02)
        y = zs * 0.02
        mu = np.zeros_like(zs)
        report = coverage_and_width(y.reshape(-1, 1), mu.reshape(-1, 1), sigma.reshape(-1, 1))
        cov90 = report["coverage_by_level"]["0.9"]
        self.assertGreater(cov90, 0.75)
        self.assertLess(report["calibration_error"], 0.2)
        # width at 90% = 2 * 1.6449 * 0.02
        self.assertAlmostEqual(report["width_by_level"]["0.9"], 2 * 1.6448536269514722 * 0.02, places=6)

    def test_error_vs_uncertainty_correlation(self):
        rng = np.random.default_rng(3)
        sigma = np.repeat([0.005, 0.01, 0.02, 0.04, 0.08], 100)
        y = rng.normal(0, 1, sigma.shape) * sigma  # errors scale with sigma
        mu = np.zeros_like(y)
        out = error_vs_uncertainty(y.reshape(-1, 1), mu.reshape(-1, 1), sigma.reshape(-1, 1), bins=5)
        self.assertGreater(out["sigma_error_spearman"], 0.5)
        rmses = [b["rmse"] for b in out["bins"]]
        self.assertEqual(rmses, sorted(rmses))

    def test_uncertainty_report_shape(self):
        rng = np.random.default_rng(1)
        y = rng.normal(0, 0.03, (200, 3))
        mu = np.zeros_like(y)
        logvar = np.full_like(y, np.log(0.03**2))
        rep = uncertainty_report(y, mu, logvar, (5, 20, 60))
        for h in ("5", "20", "60"):
            self.assertIn(h, rep["per_horizon"])
        self.assertEqual(len(rep["bins"]), 1)  # constant sigma -> single unique-edge bin set may vary


class TestRegimeMetrics(unittest.TestCase):
    def test_confusion_and_scores_hand_checked(self):
        labels = ("A", "B", "C")
        y_true = np.array([0, 0, 1, 1, 2, 2])
        y_pred = np.array([0, 1, 1, 1, 2, 0])
        cm = confusion_matrix(y_true, y_pred, 3)
        self.assertEqual(cm, [[1, 1, 0], [0, 2, 0], [1, 0, 1]])
        report = classification_metrics(y_true, y_pred, labels)
        # A: tp1 fp1 fn1 -> P=.5 R=.5 F1=.5 ; B: tp2 fp1 fn0 -> P=2/3 R=1 F1=.8 ; C: tp1 fp0 fn1 -> P=1 R=.5 F1=2/3
        self.assertAlmostEqual(report["per_class"]["A"]["f1"], 0.5)
        self.assertAlmostEqual(report["per_class"]["B"]["f1"], 0.8)
        self.assertAlmostEqual(report["per_class"]["C"]["f1"], 2 / 3)
        self.assertAlmostEqual(report["accuracy"], 4 / 6)
        self.assertAlmostEqual(report["macro_f1"], (0.5 + 0.8 + 2 / 3) / 3)

    def test_zero_division_is_zero_not_nan(self):
        report = classification_metrics(np.array([0, 0]), np.array([0, 0]), ("A", "B"))
        self.assertEqual(report["per_class"]["B"]["precision"], 0.0)
        self.assertEqual(report["per_class"]["B"]["recall"], 0.0)
        self.assertEqual(report["accuracy"], 1.0)


if __name__ == "__main__":
    unittest.main()
