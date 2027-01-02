"""Observation classification + snapshot causality (V1.6 §3/§4)."""

import math
import unittest

from decision_engine.observations import ObservationProcessor, make_observation
from decision_engine.snapshots import FeatureSnapshotBuilder
from research_engine.features import compute_features

T0 = 1704067200  # 2024-01-01T00:00:00Z


def _obs(ts, price, receive=None, inst="AAA"):
    return make_observation(inst, "test", ts, price, receive_ts=receive)


class TestObservationClassification(unittest.TestCase):
    def test_new_then_unchanged_then_new(self):
        p = ObservationProcessor("5m")
        a = p.classify(_obs(T0, 100.0))
        b = p.classify(_obs(T0 + 300, 100.0))   # same price, next bar
        c = p.classify(_obs(T0 + 600, 101.0))
        self.assertEqual(a["classification"], "new")
        self.assertEqual(b["classification"], "unchanged_price")
        self.assertFalse(b["evaluate"])          # no repeated decisions on unchanged prices
        self.assertEqual(c["classification"], "new")
        self.assertTrue(c["evaluate"])

    def test_stale_receive_lag(self):
        p = ObservationProcessor("5m")  # stale_after = 600s
        p.classify(_obs(T0, 100.0))
        late = p.classify(_obs(T0 + 300, 101.0, receive=T0 + 300 + 601))
        self.assertEqual(late["classification"], "stale")
        self.assertFalse(late["evaluate"])  # stale is never a fresh event

    def test_missing_gap_same_day_vs_market_closed(self):
        p = ObservationProcessor("5m")
        p.classify(_obs(T0 + 3600, 100.0))
        missing = p.classify(_obs(T0 + 3600 + 1800, 100.0))  # 30m gap, same UTC day
        self.assertEqual(missing["classification"], "missing_observation_gap")
        p2 = ObservationProcessor("5m")
        p2.classify(_obs(T0 + 86400 - 300, 100.0))            # 23:55
        closed = p2.classify(_obs(T0 + 86400 + 3600, 101.0))  # next day 01:00
        self.assertEqual(closed["classification"], "market_closed_period")

    def test_duplicate_timestamp_not_fresh(self):
        p = ObservationProcessor("5m")
        p.classify(_obs(T0, 100.0))
        dup = p.classify(_obs(T0, 100.5))
        self.assertEqual(dup["classification"], "stale")
        self.assertFalse(dup["evaluate"])

    def test_freshness_report(self):
        p = ObservationProcessor("5m")
        p.classify(_obs(T0, 100.0))
        fresh = p.freshness("AAA", T0 + 60)
        self.assertEqual(fresh["status"], "fresh")
        stale = p.freshness("AAA", T0 + 10 * 3600)
        self.assertEqual(stale["status"], "stale")


def _candles(n=300):
    rows, price = [], 100.0
    for i in range(n):
        price *= 1 + 0.003 * math.sin(i / 9) + 0.0005
        rows.append({
            "symbol": "AAA", "ts": T0 + 300 * i, "timeframe": "5m",
            "open": price, "high": price * 1.002, "low": price * 0.998, "close": price,
            "volume": 1000.0 + (i % 30) * 7, "source": "simulated", "quality": "simulated",
        })
    return rows


class TestSnapshots(unittest.TestCase):
    def test_prefix_invariance_no_leakage(self):
        rows = _candles()
        full = FeatureSnapshotBuilder(rows, compute_features(rows, "5m"), "5m")
        cut_rows = rows[:200]
        cut = FeatureSnapshotBuilder(cut_rows, compute_features(cut_rows, "5m"), "5m")
        s_full = full.build(199)
        s_cut = cut.build(199)
        self.assertEqual(s_full["values"], s_cut["values"])
        self.assertEqual(s_full["snapshot_id"], s_cut["snapshot_id"])

    def test_warmup_flags(self):
        rows = _candles()
        b = FeatureSnapshotBuilder(rows, compute_features(rows, "5m"), "5m")
        early = b.build(10)
        self.assertFalse(early["warmup_complete"])
        self.assertIn("momentum_50", early["required_missing"])
        late = b.build(200)
        self.assertTrue(late["warmup_complete"])

    def test_snapshot_id_deterministic(self):
        rows = _candles()
        b = FeatureSnapshotBuilder(rows, compute_features(rows, "5m"), "5m")
        self.assertEqual(b.build(100)["snapshot_id"], b.build(100)["snapshot_id"])
        self.assertNotEqual(b.build(100)["snapshot_id"], b.build(101)["snapshot_id"])


if __name__ == "__main__":
    unittest.main()
