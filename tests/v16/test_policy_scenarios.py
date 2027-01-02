"""Scorer/policy state machine + scenario consistency + explanations (V1.6 §5/§6)."""

import math
import unittest

from decision_engine.conditions import classify_condition
from decision_engine.explanation import build_explanation
from decision_engine.scenarios import SCENARIO_NAMES, ScenarioEvaluator
from decision_engine.scoring import DEFAULT_POLICY, decide, score_snapshot, validate_policy


def _snap(values=None, warm=True):
    base = {
        "momentum_20": 0.03, "momentum_50": 0.08, "sma_distance_50": 0.04,
        "adx_14": 30.0, "rsi_14": 62.0, "macd": 0.5, "macd_signal": 0.2, "atr_14": 1.0,
        "rolling_vol_50": 0.01, "vol_percentile_250": 0.5, "relative_volume_20": 1.8,
        "distance_to_high_20": 0.0, "distance_to_low_20": 0.05,
        "rolling_return_12": 0.02, "close": 110.0,
    }
    base.update(values or {})
    return {"values": base, "warmup_complete": warm, "required_missing": [],
            "ts": 1704067200, "instrument": "AAA", "cross_context": {"ew_return_12": 0.01}}


def _decide(state, snap, policy=None, quality_ok=True):
    cond = classify_condition(snap)
    scored = score_snapshot(snap)
    return decide(state, scored, snap, cond, policy or DEFAULT_POLICY, quality_ok), scored, cond


class TestScorer(unittest.TestCase):
    def test_votes_and_bounds(self):
        scored = score_snapshot(_snap())
        self.assertEqual(len(scored["votes"]), 7)
        self.assertGreaterEqual(scored["score"], -1.0)
        self.assertLessEqual(scored["score"], 1.0)
        self.assertGreater(scored["score"], 0.3)  # broadly bullish fixture

    def test_rsi_oversold_alone_cannot_trigger_buy(self):
        # Everything else flat/negative, RSI deeply oversold: the weak
        # contrarian vote must NOT produce a BUY (spec §5).
        snap = _snap({"momentum_20": -0.02, "momentum_50": -0.05, "sma_distance_50": -0.03,
                      "adx_14": 10.0, "rsi_14": 15.0, "macd": -0.4, "macd_signal": -0.1,
                      "relative_volume_20": 0.8, "distance_to_high_20": -0.04,
                      "distance_to_low_20": 0.0})
        snap["cross_context"] = {"ew_return_12": -0.01}
        out, scored, _ = _decide("NO_POSITION", snap)
        self.assertLess(scored["score"], 0.45)
        self.assertEqual(out["decision"], "WAIT")


class TestPolicyStateMachine(unittest.TestCase):
    def test_buy_from_no_position(self):
        out, _, _ = _decide("NO_POSITION", _snap())
        self.assertEqual(out["decision"], "BUY")
        self.assertEqual(out["state_after"], "SIMULATED_POSITION_OPEN")

    def test_hold_and_sell_from_open(self):
        out, _, _ = _decide("SIMULATED_POSITION_OPEN", _snap())
        self.assertEqual(out["decision"], "HOLD")
        bear = _snap({"momentum_20": -0.04, "momentum_50": -0.09, "sma_distance_50": -0.05,
                      "adx_14": 35.0, "rsi_14": 35.0, "macd": -0.6, "macd_signal": -0.2,
                      "relative_volume_20": 1.9, "distance_to_high_20": -0.06,
                      "distance_to_low_20": 0.0})
        bear["cross_context"] = {"ew_return_12": -0.015}
        out2, scored2, _ = _decide("SIMULATED_POSITION_OPEN", bear)
        self.assertLess(scored2["score"], -0.45)
        self.assertEqual(out2["decision"], "SELL")
        self.assertEqual(out2["state_after"], "NO_POSITION")

    def test_no_contradictory_transitions(self):
        bear = _snap({"momentum_20": -0.04, "momentum_50": -0.09, "sma_distance_50": -0.05,
                      "adx_14": 35.0, "rsi_14": 35.0, "macd": -0.6, "macd_signal": -0.2,
                      "relative_volume_20": 1.9, "distance_to_high_20": -0.06,
                      "distance_to_low_20": 0.0})
        bear["cross_context"] = {"ew_return_12": -0.015}
        out, _, _ = _decide("NO_POSITION", bear)
        self.assertEqual(out["decision"], "WAIT")  # never SELL from NO_POSITION
        # BUY impossible while OPEN (already long → HOLD)
        out2, _, _ = _decide("SIMULATED_POSITION_OPEN", _snap())
        self.assertNotEqual(out2["decision"], "BUY")

    def test_overextended_buy_suppressed(self):
        snap = _snap({"sma_distance_50": 0.22, "rsi_14": 82.0})
        out, _, cond = _decide("NO_POSITION", snap)
        self.assertEqual(cond["label"], "overextended_up")
        self.assertEqual(out["decision"], "WAIT")

    def test_insufficient_warmup_waits(self):
        snap = _snap(warm=False)
        snap["required_missing"] = ["momentum_50"]
        out, _, _ = _decide("NO_POSITION", snap)
        self.assertEqual(out["decision"], "WAIT")
        self.assertEqual(out["state_after"], "INSUFFICIENT_DATA")

    def test_stale_quality_waits_but_keeps_position_state(self):
        out, _, _ = _decide("SIMULATED_POSITION_OPEN", _snap(), quality_ok=False)
        self.assertEqual(out["decision"], "WAIT")
        self.assertEqual(out["state_after"], "SIMULATED_POSITION_OPEN")

    def test_observation_only_mode(self):
        pol = dict(DEFAULT_POLICY, observation_only=True)
        out, _, _ = _decide("NO_POSITION", _snap(), policy=pol)
        self.assertEqual(out["decision"], "WAIT")
        self.assertEqual(out["state_after"], "OBSERVATION_ONLY")

    def test_policy_validation(self):
        with self.assertRaises(ValueError):
            validate_policy({"buy_threshold": 1.5})
        with self.assertRaises(ValueError):
            validate_policy({"unknown_key": 1})


class TestScenarios(unittest.TestCase):
    def _candles(self, n=1200):
        rows, price = [], 100.0
        for i in range(n):
            price *= 1 + 0.004 * math.sin(i / 13) + 0.0015 * math.sin(i / 3.1)
            rows.append({
                "symbol": "AAA", "ts": 1704067200 + 3600 * i, "timeframe": "1h",
                "open": price, "high": price * 1.004, "low": price * 0.996, "close": price,
                "volume": 1000.0, "source": "simulated", "quality": "simulated",
            })
        return rows

    def test_probabilities_sum_to_one(self):
        ev = ScenarioEvaluator(self._candles(), horizon=12)
        out = ev.evaluate_at(1100, 0.008)
        self.assertEqual(out["status"], "ok")
        total = sum(s["probability"] for s in out["scenarios"])
        self.assertAlmostEqual(total, 1.0, places=5)
        self.assertEqual([s["scenario"] for s in out["scenarios"]], SCENARIO_NAMES)

    def test_insufficient_early(self):
        ev = ScenarioEvaluator(self._candles(200), horizon=12)
        out = ev.evaluate_at(100, 0.008)
        self.assertEqual(out["status"], "insufficient_data")

    def test_causal_windows_only(self):
        # Permuting the future must not change an evaluation at bar i
        # (values beyond i may affect realized_bucket(i) only via i+H<=bound,
        # and the conditioned sample ends at i-H by construction).
        rows = self._candles()
        ev1 = ScenarioEvaluator(rows, horizon=12)
        rows2 = [dict(r) for r in rows]
        for r in rows2[600:]:
            r["close"] = r["close"] * 3.0
        ev2 = ScenarioEvaluator(rows2, horizon=12)
        a = ev1.evaluate_at(500, 0.008)
        b = ev2.evaluate_at(500, 0.008)
        self.assertEqual(a["scenarios"], b["scenarios"])


class TestExplanation(unittest.TestCase):
    def test_explanation_structure(self):
        snap = _snap()
        cond = classify_condition(snap)
        scored = score_snapshot(snap)
        out = decide("NO_POSITION", scored, snap, cond, DEFAULT_POLICY, True)
        scen = {"status": "ok", "horizon": 12, "conditioned_windows": 300,
                "scenarios": [{"scenario": n, "probability": 0.25} for n in SCENARIO_NAMES]}
        exp = build_explanation(out["decision"], snap, scored, cond, scen, out["reasons"], policy=DEFAULT_POLICY)
        self.assertIn("observed", exp)
        self.assertIn("why", exp)
        self.assertTrue(exp["invalidation"])
        self.assertIn("BUY", exp["text"])
        self.assertIn("not a transaction", exp["disclaimer"])


if __name__ == "__main__":
    unittest.main()
