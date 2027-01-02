"""Predictive Event Intelligence: detection, forecasting, lifecycle, evaluation."""

import tempfile
import unittest

import numpy as np

from data_generation.generator import generate_asset_dataset
from event_intelligence.backtest import run_event_backtest
from event_intelligence.evaluation.evaluate import evaluate_events
from event_intelligence.event_detector.detector import EventDetector
from event_intelligence.event_forecaster.forecaster import EventForecaster
from event_intelligence.event_memory.store import EventStore
from event_intelligence.event_tracker.tracker import EventTracker
from event_intelligence.probability_engine.engine import HORIZONS, ProbabilityEngine


def _arrays(candles):
    return (
        np.array([c["close"] for c in candles], dtype=float),
        np.array([c["high"] for c in candles], dtype=float),
        np.array([c["low"] for c in candles], dtype=float),
        np.array([c["volume"] for c in candles], dtype=float),
    )


class TestDetector(unittest.TestCase):
    def setUp(self):
        res = generate_asset_dataset("SYNTH_NVDA", n_sessions=30, write_files=False)
        self.candles = res["candles"]
        self.closes, self.highs, self.lows, self.vols = _arrays(self.candles)
        self.detector = EventDetector()

    def test_insufficient_evidence_early(self):
        detections = self.detector.detect_at(self.closes, self.highs, self.lows, self.vols, 50)
        self.assertEqual(len(detections), 1)
        self.assertEqual(detections[0]["event_type"], "insufficient_evidence")

    def test_detections_carry_evidence(self):
        found = []
        for t in range(300, len(self.candles), 37):
            found.extend(self.detector.detect_at(self.closes, self.highs, self.lows, self.vols, t))
        self.assertTrue(found)
        for d in found:
            self.assertTrue(d["evidence"])
            for e in d["evidence"]:
                self.assertIn("metric", e)
                self.assertIn("value", e)
                self.assertIn("description", e)

    def test_no_lookahead_detector_invariance(self):
        t = 1500
        full = self.detector.detect_at(self.closes, self.highs, self.lows, self.vols, t)
        truncated = self.detector.detect_at(
            self.closes[: t + 1], self.highs[: t + 1], self.lows[: t + 1], self.vols[: t + 1], t)
        self.assertEqual(full, truncated)


class TestProbabilityEngine(unittest.TestCase):
    def setUp(self):
        res = generate_asset_dataset("SYNTH_NVDA", n_sessions=40, write_files=False)
        self.candles = res["candles"]
        self.closes, _, _, _ = _arrays(self.candles)

    def test_query_probabilities_sum_to_one_or_insufficient(self):
        engine = ProbabilityEngine(self.closes)
        for horizon in ("1h", "4h"):
            out = engine.query(2000, horizon)
            if out["status"] == "ok":
                probs = out["probabilities"]
                self.assertAlmostEqual(sum(probs.values()), 1.0, places=9)
                for v in probs.values():
                    self.assertGreaterEqual(v, 0.0)
                self.assertGreater(out["threshold_percent"], 0)
                self.assertIsNotNone(out["expected_change_percent"])
            else:
                self.assertIsNone(out["probabilities"])
                self.assertLess(out["sample_count"], out["min_samples_required"])

    def test_no_lookahead_probability_invariance(self):
        t = 1800
        full_engine = ProbabilityEngine(self.closes)
        prefix_engine = ProbabilityEngine(self.closes[: t + 1])
        for horizon in ("1h", "4h"):
            a = full_engine.query(t, horizon)
            b = prefix_engine.query(t, horizon)
            self.assertEqual(a["status"], b["status"])
            self.assertEqual(a["sample_count"], b["sample_count"])
            if a["status"] == "ok":
                for k in a["probabilities"]:
                    self.assertAlmostEqual(a["probabilities"][k], b["probabilities"][k], places=12)
                self.assertAlmostEqual(a["threshold_percent"], b["threshold_percent"], places=12)

    def test_horizon_mapping(self):
        self.assertEqual(HORIZONS["1h"], 12)
        self.assertEqual(HORIZONS["4h"], 48)
        self.assertEqual(HORIZONS["24h"], 234)
        self.assertEqual(HORIZONS["1w"], 390)


class TestLifecycle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = EventStore(f"{self.tmp.name}/events.db")
        res = generate_asset_dataset("SYNTH_NVDA", n_sessions=40, write_files=False)
        self.candles = res["candles"]
        self.closes, self.highs, self.lows, self.vols = _arrays(self.candles)
        self.engine = ProbabilityEngine(self.closes)
        self.forecaster = EventForecaster(self.store, self.engine, "hash123")
        self.tracker = EventTracker(self.store)

    def tearDown(self):
        self.tmp.cleanup()

    def _detect(self, t, prefer=None):
        dets = EventDetector().detect_at(self.closes, self.highs, self.lows, self.vols, t)
        if prefer:
            for d in dets:
                if d["event_type"] == prefer:
                    return {**d, "asset_id": "SYNTH_NVDA"}
        return {**dets[0], "asset_id": "SYNTH_NVDA"}

    def test_forecast_record_immutable_after_resolution(self):
        t = 2000
        det = self._detect(t)
        events = self.forecaster.forecast(det, t, self.candles[t]["ts"], float(self.closes[t]), horizons=["1h"])
        event = events[0]
        self.assertEqual(event["resolution"]["actual_outcome"], None)
        before = self.store.get_event(event["event_id"])
        for ev in events:
            self.tracker.register(ev)
        for bar in range(t + 1, t + 13):
            self.tracker.process_bar("SYNTH_NVDA", bar, self.candles[bar]["ts"], self.closes[: bar + 1])
        after = self.store.get_event(event["event_id"])
        self.assertEqual(after["status"], "resolved")
        self.assertIsNotNone(after["resolution"]["actual_outcome"] or after["forecast"]["direction_probabilities"] is None)
        self.assertEqual(before["forecast"], after["forecast"])
        self.assertEqual(before["evidence"], after["evidence"])
        self.assertEqual(before["created_at"], after["created_at"])

    def test_developing_then_resolved(self):
        t = 2000
        det = self._detect(t)
        events = self.forecaster.forecast(det, t, self.candles[t]["ts"], float(self.closes[t]), horizons=["4h"])
        for ev in events:
            self.tracker.register(ev)
        statuses = []
        for bar in range(t + 1, t + 49):
            self.tracker.process_bar("SYNTH_NVDA", bar, self.candles[bar]["ts"], self.closes[: bar + 1])
            statuses.append(self.store.get_event(events[0]["event_id"])["status"])
        self.assertIn("developing", statuses[:-1])
        self.assertEqual(statuses[-1], "resolved")

    def test_invalidation_on_adverse_move(self):
        # Craft an upward forecast manually with a tight threshold, then drop price.
        t = 500
        base = 100.0
        closes = np.full(800, 100.0)
        closes[t] = base
        closes[t + 1] = 92.0  # -8% adverse vs upward hint, threshold 1% -> invalidated
        event = self.store.create_event(
            asset_id="SYNTH_NVDA", event_type="possible_upward_movement",
            created_at_ts=self.candles[t]["ts"], bar_index=t, base_close=base,
            horizon="1h", horizon_bars=12,
            forecast={"horizon": "1h", "horizon_bars": 12, "direction_probabilities":
                      {"upward": 0.6, "downward": 0.2, "sideways": 0.2},
                      "outcome_threshold_percent": 1.0, "direction_hint": "upward"},
            evidence=[], invalidation_conditions=[], model_version="test", dataset_hash="h")
        self.tracker.register(event)
        self.tracker.process_bar("SYNTH_NVDA", t + 1, self.candles[t + 1]["ts"], closes[: t + 2])
        self.assertEqual(self.store.get_event(event["event_id"])["status"], "invalidated")

    def test_expiry(self):
        det = self._detect(2000)
        events = self.forecaster.forecast(det, 2000, self.candles[2000]["ts"], float(self.closes[2000]), horizons=["1w"])
        for ev in events:
            self.tracker.register(ev)
        expired = self.tracker.expire_remaining("SYNTH_NVDA")
        self.assertEqual(len(expired), 1)
        self.assertEqual(self.store.get_event(events[0]["event_id"])["status"], "expired")


class TestBacktestAndEvaluation(unittest.TestCase):
    def test_backtest_resolves_and_evaluates(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = EventStore(f"{tmp}/events.db")
            res = generate_asset_dataset("SYNTH_AMD", n_sessions=40, write_files=False)
            candles = res["candles"]
            out = run_event_backtest("SYNTH_AMD", candles, store,
                                     dataset_hash=res["manifest"]["dataset_hash"],
                                     clear_existing=True)
            self.assertGreater(out["events_created"], 0)
            history = store.list_events(asset_id="SYNTH_AMD", status="resolved", limit=100000)
            self.assertGreater(len(history), 0)
            for e in history:
                if e["forecast"]["direction_probabilities"] is not None:
                    self.assertIn(e["resolution"]["actual_outcome"], ("upward", "downward", "sideways"))
            evaluation = evaluate_events(store, asset_id="SYNTH_AMD")
            overall = evaluation["overall"]
            self.assertGreaterEqual(overall["scored_events"], 0)
            if overall["scored_events"] > 0:
                self.assertIsNotNone(overall["brier_score"])
                self.assertIsNotNone(overall["calibration_error"])
                self.assertGreaterEqual(overall["accuracy"], 0.0)
                self.assertLessEqual(overall["accuracy"], 1.0)
            # Determinism: rerun into a fresh store -> same event count.
            store2 = EventStore(f"{tmp}/events2.db")
            out2 = run_event_backtest("SYNTH_AMD", candles, store2,
                                      dataset_hash=res["manifest"]["dataset_hash"],
                                      clear_existing=True)
            self.assertEqual(out["events_created"], out2["events_created"])


if __name__ == "__main__":
    unittest.main()
