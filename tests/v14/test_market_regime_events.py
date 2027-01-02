"""Market-wide stats, cross-asset regime rules, cross-asset event detection."""

import tempfile
import unittest

import numpy as np

from cross_asset_intelligence.events import detect_cross_asset_events
from cross_asset_intelligence.market import compute_market_series, market_summary
from cross_asset_intelligence.regime import classify_market, evaluate_regimes, detect_market_regimes
from cross_asset_intelligence.store import CrossAssetStore


def _universe(n=900, seed=3, spike=False):
    rng = np.random.default_rng(seed)
    assets = ["AAA", "BBB", "CCC", "DDD", "EEE"]
    factor = rng.standard_normal(n) * 0.006
    matrix = np.column_stack([factor * rng.uniform(0.7, 1.3) + rng.standard_normal(n) * 0.004 for _ in assets])
    if spike:
        matrix[700:706] *= 6.0  # simultaneous volatility burst
    timestamps = [1704067200 + 300 * i for i in range(n)]
    closes = {}
    for ai, a in enumerate(assets):
        path = 100.0 * np.exp(np.cumsum(matrix[:, ai]))
        closes[a] = path
    return timestamps, matrix, assets, closes


class TestMarketSeries(unittest.TestCase):
    def test_hand_checked_aggregates(self):
        timestamps, matrix, assets, closes = _universe(n=200)
        series = compute_market_series(timestamps, matrix, assets, closes, step=12)
        pts = series["equal_weighted_return"]
        self.assertTrue(pts)
        # first sampled point is t=0
        self.assertAlmostEqual(pts[0]["value"], float(matrix[0].mean()), places=12)
        disp = series["cross_sectional_dispersion"]
        self.assertAlmostEqual(disp[0]["value"], float(matrix[0].std()), places=12)
        pos = series["percent_positive"]
        self.assertAlmostEqual(pos[0]["value"], float((matrix[0] > 0).mean()), places=12)
        summary = market_summary(series, matrix)
        self.assertEqual(summary["assets"], assets)
        self.assertGreaterEqual(summary["latest_percent_positive"], 0.0)

    def test_regime_distribution_sums(self):
        timestamps, matrix, assets, closes = _universe(n=600)
        series = compute_market_series(timestamps, matrix, assets, closes, step=12)
        total = sum(v["fraction"] or 0 for v in series["regime_distribution"].values())
        self.assertAlmostEqual(total, 1.0, places=9)


class TestRegimeRules(unittest.TestCase):
    def test_rule_table(self):
        self.assertEqual(classify_market(0.5, 0.0, 0.9), "high_volatility")
        self.assertEqual(classify_market(0.5, 0.0, 0.1), "low_volatility")
        self.assertEqual(classify_market(0.8, 0.01, 0.5), "broad_trending_up")
        self.assertEqual(classify_market(0.2, -0.01, 0.5), "broad_trending_down")
        self.assertEqual(classify_market(0.5, 0.01, 0.5), "mixed_divergent")
        self.assertEqual(classify_market(0.8, -0.01, 0.5), "mixed_divergent")  # breadth/sign disagree

    def test_timeline_and_evaluation_shape(self):
        timestamps, matrix, assets, closes = _universe(n=1200)
        timeline = detect_market_regimes(timestamps, matrix, assets, closes, step=24)
        self.assertTrue(timeline)
        for rec in timeline:
            self.assertIn(rec["regime"], ("broad_trending_up", "broad_trending_down",
                                          "high_volatility", "low_volatility", "mixed_divergent"))
        reference = ["mixed_divergent"] * len(timeline)
        ev = evaluate_regimes(timeline, reference)
        self.assertEqual(ev["status"], "ok")
        counts = [sum(row) for row in ev["confusion_matrix_rows_reference_cols_predicted"]]
        self.assertEqual(sum(counts), len(timeline))
        self.assertGreaterEqual(ev["persistence_baseline_accuracy"], 0.0)


class TestCrossEvents(unittest.TestCase):
    def test_simultaneous_volatility_detected(self):
        timestamps, matrix, assets, closes = _universe(n=900, spike=True)
        events = detect_cross_asset_events(timestamps, matrix, assets, closes, "testhash")
        cats = [e["category"] for e in events]
        self.assertIn("simultaneous_volatility", cats)
        for e in events:
            self.assertTrue(e["event_id"].startswith("XEVENT_"))
            self.assertTrue(e["evidence"])
            self.assertTrue(e["threshold"])
            self.assertGreaterEqual(len(e["affected_assets"]), 1)
            self.assertNotIn("probabilities", e)  # no forecasting probabilities attached

    def test_deterministic_ids(self):
        timestamps, matrix, assets, closes = _universe(n=900, spike=True)
        a = detect_cross_asset_events(timestamps, matrix, assets, closes, "testhash")
        b = detect_cross_asset_events(timestamps, matrix, assets, closes, "testhash")
        self.assertEqual([e["event_id"] for e in a], [e["event_id"] for e in b])

    def test_short_data_no_events(self):
        timestamps, matrix, assets, closes = _universe(n=100)
        self.assertEqual(detect_cross_asset_events(timestamps, matrix, assets, closes, "h"), [])


class TestStorePersistence(unittest.TestCase):
    def test_event_roundtrip_and_append_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CrossAssetStore(f"{tmp}/x.db")
            timestamps, matrix, assets, closes = _universe(n=900, spike=True)
            events = detect_cross_asset_events(timestamps, matrix, assets, closes, "hashA")
            self.assertTrue(events)
            for e in events:
                store.create_event(e)
            listed = store.list_events(limit=1000)
            self.assertEqual(len(listed), len(events))
            one = store.get_event(events[0]["event_id"])
            self.assertEqual(one["category"], events[0]["category"])
            with self.assertRaises(Exception):
                store.create_event(events[0])  # duplicate PK: append-only, no silent overwrite
            # experiments append-only
            store.record_experiment({"experiment_id": "EXPX_T1", "kind": "k"}, 1.0, "2027-01-01")
            store.record_experiment({"experiment_id": "EXPX_T1", "kind": "k"}, 2.0, "2027-01-02")
            exps = store.list_experiments()
            self.assertEqual(len(exps), 1)  # same id ignored, not overwritten


if __name__ == "__main__":
    unittest.main()
