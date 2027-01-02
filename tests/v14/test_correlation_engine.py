"""Correlation engine: hand-checked values, alignment, missing data, rolling."""

import unittest

import numpy as np

from cross_asset_intelligence.alignment import align_returns, pairwise_series, strict_log_returns
from cross_asset_intelligence.correlation import (
    correlate,
    correlation_matrix,
    rolling_correlation,
    spearman,
)


def _candles(symbol, closes, start=1704067200, step=300):
    return [
        {"symbol": symbol, "timeframe": "5m", "ts": start + i * step,
         "open": c, "high": c * 1.001, "low": c * 0.999, "close": c,
         "volume": 1000.0, "source": "simulated", "quality": "simulated"}
        for i, c in enumerate(closes)
    ]


def _pearson_oracle(x, y):
    x = np.asarray(x, float); y = np.asarray(y, float)
    xm, ym = x - x.mean(), y - y.mean()
    return float((xm * ym).sum() / np.sqrt((xm**2).sum() * (ym**2).sum()))


class TestCorrelationValues(unittest.TestCase):
    def test_pearson_hand_checked(self):
        x = np.array([0.0, 1, 2, 3, 5])
        y = np.array([0.0, 1, 1, 2, 4])
        res = correlate(x, y, "pearson")
        self.assertAlmostEqual(res["value"], _pearson_oracle(x, y), places=12)
        self.assertEqual(res["count"], 5)
        self.assertEqual(correlate(x, 2 * x + 1, "pearson")["value"], 1.0)
        self.assertAlmostEqual(correlate(x, -x, "pearson")["value"], -1.0)

    def test_spearman_with_ties(self):
        x = np.array([1.0, 2, 2, 4, 5])
        y = np.array([1.0, 2, 3, 4, 6])
        # ranks x: 1, 2.5, 2.5, 4, 5 ; y: 1..5 monotone apart from tie -> compute oracle
        rx = np.array([1.0, 2.5, 2.5, 4, 5])
        ry = np.array([1.0, 2, 3, 4, 5])
        self.assertAlmostEqual(spearman(x, y), _pearson_oracle(rx, ry), places=12)

    def test_constant_and_short_series_insufficient(self):
        const = correlate(np.ones(10), np.arange(10.0), "pearson")
        self.assertEqual(const["status"], "insufficient_data")
        self.assertIsNone(const["value"])
        short = correlate(np.array([1.0, 2.0]), np.array([1.0, 2.0]), "pearson")
        self.assertEqual(short["status"], "insufficient_data")
        self.assertEqual(short["count"], 2)

    def test_invalid_method_raises(self):
        with self.assertRaises(ValueError):
            correlate(np.arange(5.0), np.arange(5.0), "kendall")


class TestAlignment(unittest.TestCase):
    def test_gap_produces_absent_return_not_zero(self):
        candles = _candles("AAA", [100, 101, 102, 105, 106])
        del candles[2]  # remove bar at ts+600 -> return at +900 gap-spans and must be absent
        rets = strict_log_returns(candles)
        start = 1704067200
        self.assertNotIn(start + 900, rets)
        self.assertIn(start + 1200, rets)  # previous bar (+900) exists -> valid
        self.assertEqual(len(rets), 2)  # only strict-adjacent pairs

    def test_inner_join_and_diagnostics(self):
        a = _candles("AAA", [100, 101, 103, 102, 105, 107])
        b = _candles("BBB", [50, 51, 52, 53, 54])  # one fewer bar
        aligned = align_returns({"AAA": a, "BBB": b})
        self.assertEqual(aligned["assets"], ["AAA", "BBB"])
        # BBB has 4 returns; AAA's extra timestamp is dropped from the join.
        self.assertEqual(aligned["diagnostics"]["aligned_observations"], 4)
        self.assertEqual(aligned["matrix"].shape, (4, 2))
        self.assertGreater(aligned["diagnostics"]["dropped_timestamps"], 0)

    def test_missing_never_zero_filled(self):
        a = _candles("AAA", [100, 110, 121])
        b = _candles("BBB", [100, 100, 100])  # constant -> zero returns legitimately
        aligned = align_returns({"AAA": a, "BBB": b})
        # BBB returns are genuinely 0 (flat price) — present in matrix, not fabricated.
        self.assertTrue(np.all(aligned["matrix"][:, 1] == 0.0))
        res = correlate(aligned["matrix"][:, 0], aligned["matrix"][:, 1])
        self.assertEqual(res["status"], "insufficient_data")  # constant -> undefined, not 0.0

    def test_pairwise_counts(self):
        a = _candles("AAA", list(range(100, 130)))
        b = _candles("BBB", list(range(200, 225)))
        series = pairwise_series({"AAA": a, "BBB": b}, "AAA", "BBB")
        self.assertEqual(len(series["timestamps"]), 24)
        self.assertEqual(series["count_a_total"], 29)


class TestMatrixAndRolling(unittest.TestCase):
    def test_matrix_symmetric_diagonal_counts(self):
        rng = np.random.default_rng(0)
        matrix = rng.standard_normal((100, 3))
        out = correlation_matrix(matrix, ["A", "B", "C"], "pearson")
        for i in range(3):
            self.assertEqual(out["matrix"][i][i], 1.0)
            for j in range(3):
                self.assertAlmostEqual(out["matrix"][i][j], out["matrix"][j][i], places=12)
                self.assertEqual(out["counts"][i][j], 100)

    def test_rolling_window_and_no_lookahead(self):
        rng = np.random.default_rng(1)
        x = rng.standard_normal(60)
        y = 0.8 * x + rng.standard_normal(60) * 0.6
        ts = [1704067200 + 300 * i for i in range(60)]
        full = rolling_correlation(ts, x, y, window=20, method="pearson", step=1)
        self.assertEqual(len(full["points"]), 41)
        # First point uses exactly bars 0..19.
        first = correlate(x[:20], y[:20], "pearson")
        self.assertAlmostEqual(full["points"][0]["value"], first["value"], places=12)
        # Truncating the future must not change earlier points.
        cut = 40
        trunc = rolling_correlation(ts[:cut], x[:cut], y[:cut], window=20, method="pearson", step=1)
        self.assertEqual(full["points"][: len(trunc["points"])], trunc["points"])

    def test_rolling_insufficient_windows_reported(self):
        x = np.ones(30)  # constant
        y = np.arange(30.0)
        ts = [1704067200 + 300 * i for i in range(30)]
        out = rolling_correlation(ts, x, y, window=20)
        self.assertEqual(out["insufficient_windows"], len(out["points"]))
        self.assertTrue(all(p["value"] is None for p in out["points"]))


if __name__ == "__main__":
    unittest.main()
