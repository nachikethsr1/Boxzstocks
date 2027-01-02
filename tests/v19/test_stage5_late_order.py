"""V1.9 Stage 5 — late / out-of-order data & decision-history immutability."""

import tempfile
import unittest
from datetime import date
from pathlib import Path

from decision_engine.observations import ObservationProcessor, make_observation
from decision_engine.store import DecisionStore
from historical_data.timestamps import TimestampEngine
from historical_data.validation import NOW_TS, _Stack, _epoch, _records, _session_bars


class TestProcessorMonotonicState(unittest.TestCase):
    def test_late_old_observation_does_not_regress_state(self):
        p = ObservationProcessor("5m")
        t0 = _epoch(date(2027, 1, 4), 15, 0)
        p.classify(make_observation("ACME", "f", t0, 100.0, receive_ts=t0))
        p.classify(make_observation("ACME", "f", t0 + 300, 101.0, receive_ts=t0 + 300))
        late = p.classify(make_observation("ACME", "f", t0, 99.0, receive_ts=t0 + 600))
        self.assertEqual(late["classification"], "stale")  # gap_s <= 0
        fresh = p.freshness("ACME", t0 + 400)
        self.assertEqual(fresh["status"], "fresh")
        self.assertEqual(fresh["last_price"], 101.0)
        self.assertEqual(fresh["last_event_ts"], t0 + 300)

    def test_next_in_order_after_late_uses_true_gap(self):
        p = ObservationProcessor("5m")
        t0 = _epoch(date(2027, 1, 4), 15, 0)
        p.classify(make_observation("ACME", "f", t0 + 600, 102.0, receive_ts=t0 + 600))
        # late arrival of the t0 bar (older than state) — stale, no regression
        p.classify(make_observation("ACME", "f", t0, 100.0, receive_ts=t0 + 900))
        nxt = p.classify(make_observation("ACME", "f", t0 + 900, 103.0, receive_ts=t0 + 900))
        self.assertEqual(nxt["classification"], "new")  # gap exactly one step vs t0+600
        self.assertEqual(nxt["gap_s"], 300)


class TestDecisionStoreAppendOnly(unittest.TestCase):
    def test_recorded_decision_never_overwritten(self):
        with tempfile.TemporaryDirectory() as td:
            store = DecisionStore(str(Path(td) / "dec.db"))
            rec = {
                "decision_id": "DEC_TEST_1", "instrument": "ACME", "ts": 1000,
                "state_before": "NO_POSITION", "state_after": "SIMULATED_POSITION_OPEN",
                "decision": "BUY", "confidence": 0.7,
                "snapshot_id": "SNAP_1", "policy_version": "p1",
                "explanation": "fixture",
            }
            self.assertTrue(store.record_decision(rec))
            tampered = dict(rec, decision="SELL", confidence=0.1)
            self.assertFalse(store.record_decision(tampered))  # INSERT OR IGNORE
            stored = store.get_decision("DEC_TEST_1")
            self.assertEqual(stored["decision"], "BUY")
            self.assertEqual(store.counts()["decision_records"], 1)


class TestLateBarIngestion(unittest.TestCase):
    def test_late_new_bar_accepted_conflicting_correction_quarantined(self):
        with tempfile.TemporaryDirectory() as td:
            stack = _Stack(Path(td))
            stack.register("prov_a", "ACME", "XTST")
            bars = _session_bars(date(2027, 1, 4))  # full 78-bar session
            delivered = [b for i, b in enumerate(bars) if i != 5]  # gap at index 5
            stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", delivered))
            r1 = stack.ingest("prov_a")
            self.assertEqual(r1["per_instrument"]["EQ:XTST:ACME"]["missing_count"], 1)
            # late arrival of the genuinely missing bar (new key) -> accepted
            late_new = _records("prov_a", "ACME", "XTST", "5m", [bars[5]],
                                source_ref="late:redelivery")
            stack.registry.register(
                type(stack.registry.get("prov_a"))(late_new,
                                                   capability=stack.registry.get("prov_a").capability()),
                replace=True)
            r2 = stack.ingest("prov_a")
            self.assertEqual(r2["accepted"], 1)
            sym = stack.mapping.engine_symbol("EQ:XTST:ACME")
            self.assertEqual(len(stack.stored(sym)), 78)
            # late conflicting correction for an existing key -> quarantined
            corr = dict(bars[3])
            corr["close"] += 4.0
            corr["high"] += 4.0
            stack.registry.register(
                type(stack.registry.get("prov_a"))(
                    _records("prov_a", "ACME", "XTST", "5m", [corr], source_ref="correction:v2"),
                    capability=stack.registry.get("prov_a").capability()),
                replace=True)
            r3 = stack.ingest("prov_a")
            self.assertEqual(r3["accepted"], 0)
            q = stack.provenance.quarantine_summary()["by_reason"]
            self.assertEqual(q.get("CONFLICT_WITH_STORED", 0), 1)
            self.assertEqual(stack.stored(sym)[3]["close"], bars[3]["close"])

    def test_out_of_order_counted_per_symbol_stream(self):
        with tempfile.TemporaryDirectory() as td:
            stack = _Stack(Path(td))
            stack.register("prov_a", "ACME", "XTST")
            stack.register("prov_a", "ACME", "XTS2", "EQ:XTS2:ACME")
            a_bars = _session_bars(date(2027, 1, 4))[:6]
            b_bars = [dict(b, close=b["close"] + 50, high=b["high"] + 50,
                           open=b["open"] + 50, low=b["low"] + 50) for b in a_bars]
            # interleaved, each symbol's own stream shuffled deterministically
            recs = []
            for i in (5, 3, 4, 0, 2, 1):
                recs.append(_records("prov_a", "ACME", "XTST", "5m", [a_bars[i]])[0])
                recs.append(_records("prov_a", "ACME", "XTS2", "5m", [b_bars[i]])[0])
            stack.add_provider("prov_a", recs)
            rep = stack.ingest("prov_a")
            # per-symbol decreases: 5->3, 3->0, 4->2 = 3 per stream, 6 total
            self.assertEqual(rep["out_of_order"], 6)
            self.assertEqual(rep["accepted"], 12)


class TestWatermarkExplicitness(unittest.TestCase):
    def test_staleness_thresholds_explicit(self):
        engine = TimestampEngine(None, now_ts=NOW_TS)
        last = NOW_TS - 3 * 86400
        self.assertTrue(engine.is_stale(last, "1d"))            # age 3d > default 2 bars
        self.assertFalse(engine.is_stale(last, "1d", threshold_bars=3))  # 3d not > 3 bars
        p = ObservationProcessor("5m")
        self.assertEqual(p.config["stale_after_seconds"], 600)  # 2 x step, documented
        p2 = ObservationProcessor("5m", {"stale_after_seconds": 42})
        self.assertEqual(p2.config["stale_after_seconds"], 42)


if __name__ == "__main__":
    unittest.main()
