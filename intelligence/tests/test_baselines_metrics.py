"""Baseline calculations + forecast metrics with known expected values."""

import unittest

import numpy as np

from intelligence.evaluation.baselines import (
    LinearRegressionBaseline,
    moving_average_expected_returns,
    persistence_expected_returns,
)
from intelligence.evaluation.metrics import regression_metrics


class TestMetrics(unittest.TestCase):
    def test_known_values(self):
        y = np.array([[0.10, -0.20], [0.05, 0.10]])
        p = np.array([[0.08, -0.10], [-0.05, 0.04]])
        out = regression_metrics(y, p, (5, 20))
        h0 = out["per_horizon"]["5"]
        # errors: -0.02, -0.10 -> mae .06, bias -.06, rmse sqrt((.0004+.01)/2)
        self.assertAlmostEqual(h0["mae"], 0.06)
        self.assertAlmostEqual(h0["bias"], -0.06)
        self.assertAlmostEqual(h0["rmse"], np.sqrt(0.0052))
        self.assertAlmostEqual(h0["directional_accuracy"], 0.5)  # second sign flipped
        self.assertAlmostEqual(out["per_horizon"]["20"]["directional_accuracy"], 1.0)

    def test_shape_mismatch_raises(self):
        with self.assertRaises(ValueError):
            regression_metrics(np.zeros((3, 2)), np.zeros((3, 3)), (5, 20))


class TestBaselines(unittest.TestCase):
    def test_persistence_is_zero_and_scores_zero_directionally(self):
        ends = np.array([10, 20, 30])
        pred = persistence_expected_returns(ends, (5, 20, 60))
        self.assertTrue(np.all(pred == 0.0))
        y = np.array([[0.1, 0.2, 0.3], [-0.1, -0.2, -0.3], [0.05, 0.1, 0.15]])
        m = regression_metrics(y, pred, (5, 20, 60))
        self.assertEqual(m["overall"]["directional_accuracy"], 0.0)
        self.assertAlmostEqual(m["overall"]["mae"], float(np.mean(np.abs(y))))

    def test_moving_average_extrapolates_constant_drift(self):
        # closes grow exactly 1% per bar: log-return constant ln(1.01)
        closes = 100.0 * (1.01 ** np.arange(50))
        ends = np.array([49])
        pred = moving_average_expected_returns(closes, ends, (5, 20, 60), ma_window=20)
        drift = np.log(1.01)
        self.assertAlmostEqual(pred[0, 0], drift * 5, places=10)
        self.assertAlmostEqual(pred[0, 1], drift * 20, places=10)
        self.assertAlmostEqual(pred[0, 2], drift * 60, places=10)

    def test_linear_regression_recovers_known_relation(self):
        rng = np.random.default_rng(0)
        x = rng.normal(size=(500, 4))
        w = np.array([2.0, -1.0, 0.5, 0.0])
        y = (x @ w).reshape(-1, 1) * np.array([1.0, 2.0]) + np.array([0.3, -0.2])
        model = LinearRegressionBaseline(alpha=1e-6).fit(x, y)
        pred = model.predict(x)
        self.assertLess(float(np.mean(np.abs(pred - y))), 1e-3)

    def test_linear_baseline_predict_before_fit_raises(self):
        with self.assertRaises(RuntimeError):
            LinearRegressionBaseline().predict(np.zeros((2, 3)))


if __name__ == "__main__":
    unittest.main()
