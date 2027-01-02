"""Backtest accounting, risk metrics, robustness: hand-checked values."""

import math
import unittest

from research_engine.backtest import run_backtest
from research_engine.features import compute_features
from research_engine.risk import compute_risk_metrics
from research_engine.robustness import (
    bootstrap_mean_ci,
    cost_stress,
    parameter_sensitivity,
    walk_forward_folds,
)


def _candles(rows_spec, tf="5m", step=300, start=1704067200):
    rows = []
    for i, (o, c) in enumerate(rows_spec):
        rows.append({
            "symbol": "TST", "ts": start + step * i, "timeframe": tf,
            "open": o, "high": max(o, c) * 1.001, "low": min(o, c) * 0.999, "close": c,
            "volume": 1000.0, "source": "simulated", "quality": "simulated",
        })
    return rows


class TestBacktestAccounting(unittest.TestCase):
    def test_hand_checked_buy_and_hold_no_costs(self):
        rows = _candles([(100, 100), (100, 110), (110, 121), (121, 121)])
        res = run_backtest(rows, "buy_and_hold", config={
            "initial_balance": 10000, "commission_bps": 0, "slippage_bps": 0,
            "spread_bps": 0, "execution_delay_bars": 1, "max_exposure": 1.0})
        self.assertEqual(res["status"], "ok")
        # buy 100 units at bar1 open=100, mark: 10000, 11000, 12100, 12100
        eq = [p["equity"] for p in res["equity_curve"]]
        self.assertEqual(eq, [10000.0, 11000.0, 12100.0, 12100.0])
        self.assertAlmostEqual(res["total_return"], 0.21, places=12)
        self.assertEqual(res["trade_count"], 1)
        self.assertEqual(res["trades"][0]["side"], "buy")
        self.assertEqual(res["trades"][0]["execution_ts"], rows[1]["ts"])

    def test_no_lookahead_execution_delay(self):
        rows = _candles([(100, 100), (101, 102), (103, 104), (105, 106), (107, 108), (109, 110)])
        res = run_backtest(rows, "buy_and_hold", config={
            "commission_bps": 0, "slippage_bps": 0, "execution_delay_bars": 2, "max_exposure": 1.0})
        ts_index = {r["ts"]: i for i, r in enumerate(rows)}
        for t in res["trades"]:
            self.assertEqual(ts_index[t["execution_ts"]], t["signal_bar"] + 2)

    def test_costs_reduce_result(self):
        rows = _candles([(100, 100), (100, 110), (110, 121), (121, 121), (121, 130)])
        free = run_backtest(rows, "buy_and_hold", config={"commission_bps": 0, "slippage_bps": 0, "max_exposure": 1.0})
        costly = run_backtest(rows, "buy_and_hold", config={"commission_bps": 100, "slippage_bps": 50, "max_exposure": 1.0})
        self.assertLess(costly["final_equity"], free["final_equity"])
        self.assertGreater(costly["trades"][0]["commission"], 0)

    def test_cash_baseline_flat(self):
        rows = _candles([(100, 110), (110, 90), (90, 130)])
        res = run_backtest(rows, "cash")
        self.assertEqual(res["trade_count"], 0)
        self.assertEqual(res["total_return"], 0.0)
        self.assertEqual(res["benchmarks"]["cash"]["final_equity"], 10000.0)

    def test_insufficient_data(self):
        res = run_backtest(_candles([(100, 100), (100, 101)]), "buy_and_hold")
        self.assertEqual(res["status"], "insufficient_data")

    def test_benchmark_present_and_excess(self):
        rows = _candles([(100 + i, 100 + i) for i in range(50)])
        res = run_backtest(rows, "cash")
        self.assertIn("buy_and_hold", res["benchmarks"])
        self.assertAlmostEqual(res["excess_vs_buy_and_hold"], -res["benchmarks"]["buy_and_hold"]["total_return"], places=12)


class TestRiskMetrics(unittest.TestCase):
    def test_hand_checked_drawdown(self):
        curve = [{"ts": i, "equity": v, "qty": 1} for i, v in enumerate([100, 110, 99, 118.8])]
        m = compute_risk_metrics(curve, [], timeframe="1d")
        self.assertAlmostEqual(m["risk"]["max_drawdown"], -0.10, places=12)  # 99/110-1
        self.assertEqual(m["risk"]["max_drawdown_peak_index"], 1)
        self.assertEqual(m["risk"]["max_drawdown_trough_index"], 2)
        self.assertIsNone(m["risk"]["var_95_bar"])  # <100 returns → insufficient, not fabricated
        self.assertTrue(any("VaR" in s for s in m["insufficient"]))

    def test_flat_equity_no_nan_metrics(self):
        curve = [{"ts": i, "equity": 10000.0, "qty": 0} for i in range(50)]
        m = compute_risk_metrics(curve, [], timeframe="5m")
        self.assertEqual(m["performance"]["total_return"], 0.0)
        self.assertEqual(m["risk"]["max_drawdown"], 0.0)
        self.assertIsNone(m["risk"]["sharpe"])  # zero vol → undefined, reported


class TestRobustness(unittest.TestCase):
    def _series(self, n=400):
        rows = []
        p = 100.0
        for i in range(n):
            p *= 1 + 0.004 * math.sin(i / 13) + 0.0004
            rows.append({"symbol": "TST", "ts": 1704067200 + 3600 * i, "timeframe": "1h",
                         "open": p, "high": p * 1.002, "low": p * 0.998, "close": p,
                         "volume": 1000.0 + (i % 7) * 10, "source": "simulated", "quality": "simulated"})
        return rows

    def test_parameter_sensitivity_shape(self):
        rows = self._series()
        out = parameter_sensitivity(rows, "ma_crossover", {"fast": 10, "slow": 30},
                                    {"fast": [5, 20], "slow": [50]}, timeframe="1h")
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["summary"]["n_variants"], 4)  # base + 3
        self.assertIn("fragile_by_documented_rule", out["summary"])

    def test_walk_forward_chronological(self):
        rows = self._series()
        out = walk_forward_folds(rows, "ma_crossover", {"fast": 10, "slow": 30}, n_folds=4, timeframe="1h")
        self.assertEqual(out["status"], "ok")
        folds = out["folds"]
        self.assertEqual(len(folds), 4)
        for a, b in zip(folds, folds[1:]):
            self.assertLessEqual(a["last_ts"], b["first_ts"])  # chronological, non-overlapping

    def test_cost_stress_monotone_for_buy_hold_on_uptrend(self):
        rows = self._series()
        out = cost_stress(rows, "buy_and_hold", timeframe="1h")
        self.assertGreaterEqual(out["stress"]["cost_x0"]["total_return"],
                                out["stress"]["cost_x4"]["total_return"])

    def test_bootstrap_ci(self):
        out = bootstrap_mean_ci([0.001] * 100 + [-0.0005] * 100, seed=1)
        self.assertEqual(out["status"], "ok")
        lo, hi = out["ci_95"]
        self.assertLess(lo, hi)
        self.assertLessEqual(lo, out["mean_return"] <= hi)


if __name__ == "__main__":
    unittest.main()
