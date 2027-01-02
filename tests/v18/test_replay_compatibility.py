"""V1.8 historical-replay compatibility tests.

Normalized data produced by the V1.8 pipeline must drive the existing
replay engines (``data.replay.ReplaySession`` and
``decision_engine.replay.ReplayEngine``) chronologically, with no
future-data leakage and no fabricated observations. Synthetic Dataset B is
the test corpus; nothing here touches the live market store.
"""

import tempfile
import unittest
from datetime import datetime, timezone

from data.replay import ReplaySession
from data.store import CandleStore
from decision_engine.observations import ObservationProcessor, observation_from_candle
from decision_engine.replay import ReplayEngine
from historical_data.adapters import MockAdapter, default_registry
from historical_data.corporate_actions import load_dataset_b_events
from historical_data.mapping import InstrumentMappingStore, InstrumentRecord, register_dataset_b
from historical_data.pipeline import IngestionEngine, IngestionRequest
from historical_data.provenance import ProvenanceStore
from historical_data.timestamps import CalendarStore, TimestampEngine


def epoch(y, m, d, hh=0, mm=0):
    return int(datetime(y, m, d, hh, mm, tzinfo=timezone.utc).timestamp())


class DatasetBReplayFixture(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = self._tmp.name
        self.store = CandleStore(f"{tmp}/market.db")
        self.prov = ProvenanceStore(f"{tmp}/prov.db")
        self.mapping = InstrumentMappingStore.load_dataset_c(symbol_registry=self.prov)
        register_dataset_b(self.mapping)
        self.timestamps = TimestampEngine(CalendarStore.load_dataset_c())
        self.engine = IngestionEngine(
            self.store, self.prov, default_registry(), self.mapping, self.timestamps
        )

    def ingest_b(self, instrument_id, timeframe="1d"):
        return self.engine.ingest(IngestionRequest(
            provider_id="dataset_b_synthetic", timeframe=timeframe,
            instrument_id=instrument_id,
        ))


class TestDailyReplay(DatasetBReplayFixture):
    def test_daily_replay_chronological_deterministic_prefix_safe(self):
        self.ingest_b("SYN:XSYN:F0001", "1d")
        items = self.store.query_candles("SYNTHF0001", "1d")
        self.assertEqual(len(items), 120)
        session = ReplaySession(items, "SYNTHF0001", "1d")
        emitted = []
        while not session.finished:
            emitted.extend(session.step(17))
        self.assertEqual([c["ts"] for c in emitted], [c["ts"] for c in items])
        self.assertTrue(all(b["ts"] > a["ts"] for a, b in zip(emitted, emitted[1:])))
        self.assertEqual(session.visible(), items)
        again = ReplaySession(items, "SYNTHF0001", "1d")
        self.assertEqual(session.dataset_hash, again.dataset_hash)
        # prefix property (no future leakage): visible(k) is exactly items[:k]
        prefix = ReplaySession(items, "SYNTHF0001", "1d")
        prefix.seek(50)
        self.assertEqual(prefix.visible(), items[:50])

    def test_decision_engine_replay_has_no_future_leakage(self):
        self.ingest_b("SYN:XSYN:F0001", "1d")
        items = self.store.query_candles("SYNTHF0001", "1d")
        full = ReplayEngine(items, "1d").run("SYNTHF0001", horizon=12)
        self.assertGreater(full["n_records"], 0)
        head = ReplayEngine(items[:60], "1d").run("SYNTHF0001", horizon=12)
        # The 60-bar prefix engine cannot reference bar 61+ (index >= 60):
        # its records all carry bar_index < 60, and the full 120-bar run
        # evaluates strictly more bars. No future bar leaks into the prefix.
        for record in head.get("records_sample", []):
            self.assertLess(int(record["bar_index"]), 60)
        for record in full.get("records_sample", []):
            self.assertLess(int(record["bar_index"]), 120)
        self.assertGreater(full["n_records"], head["n_records"])

    def test_duplicate_ingest_does_not_duplicate_replay(self):
        self.ingest_b("SYN:XSYN:F0001", "1d")
        self.ingest_b("SYN:XSYN:F0001", "1d")  # all duplicates
        items = self.store.query_candles("SYNTHF0001", "1d")
        self.assertEqual(len(items), 120)


class TestFiveMinuteAndMultiInstrument(DatasetBReplayFixture):
    def test_5m_replay_chronological(self):
        report = self.ingest_b("SYN:XSYN:F0001", "5m")
        self.assertGreater(report.accepted, 100)
        items = self.store.query_candles("SYNTHF0001", "5m")
        session = ReplaySession(items, "SYNTHF0001", "5m")
        emitted = session.step(len(items) + 5)
        self.assertEqual(len(emitted), len(items))
        self.assertTrue(all(b["ts"] > a["ts"] for a, b in zip(emitted, emitted[1:])))

    def test_multiple_instruments_replay_independently(self):
        self.ingest_b("SYN:XSYN:F0001", "1d")
        self.ingest_b("SYN:XSYN:F0002", "1d")
        hashes = {}
        for symbol in ("SYNTHF0001", "SYNTHF0002"):
            items = self.store.query_candles(symbol, "1d")
            self.assertEqual(len(items), 120)
            self.assertTrue(all(c["symbol"] == symbol for c in items))
            hashes[symbol] = ReplaySession(items, symbol, "1d").dataset_hash
        self.assertNotEqual(hashes["SYNTHF0001"], hashes["SYNTHF0002"])


class TestMissingStaleClosure(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = self._tmp.name
        self.store = CandleStore(f"{tmp}/market.db")
        self.prov = ProvenanceStore(f"{tmp}/prov.db")
        self.mapping = InstrumentMappingStore(
            instruments=[
                InstrumentRecord("EQ:XNAS:NVDA", "NVDA", exchange_code="XNAS"),
                InstrumentRecord("EQ:XNYS:BRK.B", "BRK.B", exchange_code="XNYS"),
            ],
            symbol_registry=self.prov,
        )
        self.mapping.register_provider_symbol("mock", "NVDA", "XNAS", "EQ:XNAS:NVDA")
        self.mapping.register_provider_symbol("mock", "BRK.B", "XNYS", "EQ:XNYS:BRK.B")

    def _engine(self, timestamps, records):
        from historical_data.adapters import AdapterRegistry

        registry = AdapterRegistry()
        registry.register(MockAdapter(records))
        return IngestionEngine(self.store, self.prov, registry, self.mapping, timestamps)

    @staticmethod
    def _rec(symbol, exchange, ts, timeframe="1d", close=100.0):
        return {
            "provider_id": "mock", "provider_symbol": symbol, "exchange": exchange,
            "timeframe": timeframe, "ts_raw": ts,
            "open": close - 1, "high": close + 1, "low": close - 2, "close": close,
            "volume": 1000.0, "source_ref": "fixture:replay",
            "adjustment_status": "unadjusted", "extra": {},
        }

    def test_missing_observation_absent_from_replay(self):
        base = epoch(2027, 1, 4)
        records = [self._rec("NVDA", "XNAS", base + i * 86400) for i in (0, 1, 3, 4)]
        engine = self._engine(TimestampEngine(CalendarStore(), now_ts=epoch(2027, 2, 1)), records)
        report = engine.ingest(IngestionRequest(
            provider_id="mock", timeframe="1d", instrument_id="EQ:XNAS:NVDA"))
        self.assertEqual(report.accepted, 4)
        items = self.store.query_candles("XNAS_NVDA", "1d")
        session = ReplaySession(items, "XNAS_NVDA", "1d")
        emitted = session.step(10)
        self.assertEqual(len(emitted), 4)  # gap is absent, never fabricated
        gaps = [b["ts"] - a["ts"] for a, b in zip(emitted, emitted[1:])]
        self.assertIn(2 * 86400, gaps)

    def test_holiday_bar_quarantined_strict_mode_closure(self):
        records = [
            self._rec("BRK.B", "XNYS", epoch(2027, 1, 1, 15, 0), timeframe="5m"),  # HOLIDAY
            self._rec("BRK.B", "XNYS", epoch(2027, 1, 4, 15, 0), timeframe="5m"),
        ]
        engine = self._engine(
            TimestampEngine(CalendarStore.load_dataset_c(), now_ts=epoch(2027, 1, 5),
                            session_mode="strict"),
            records,
        )
        report = engine.ingest(IngestionRequest(
            provider_id="mock", timeframe="5m", instrument_id="EQ:XNYS:BRK.B"))
        self.assertEqual(report.quarantined.get("NON_TRADING_DAY"), 1)
        self.assertEqual(report.accepted, 1)
        items = self.store.query_candles("XNYS_BRK.B", "5m")
        self.assertEqual([c["ts"] for c in ReplaySession(items, "XNYS_BRK.B", "5m").step(5)],
                         [epoch(2027, 1, 4, 15, 0)])

    def test_duplicate_and_stale_observations_classified_not_fresh(self):
        candle = {
            "symbol": "XNAS_NVDA", "timeframe": "1d", "ts": epoch(2027, 1, 4),
            "open": 99.0, "high": 101.0, "low": 98.0, "close": 100.0,
            "volume": 1000.0, "source": "simulated", "quality": "simulated",
        }
        processor = ObservationProcessor("1d")
        first = processor.classify(observation_from_candle(candle, seq=0))
        self.assertEqual(first["classification"], "new")
        duplicate = processor.classify(observation_from_candle(candle, seq=1))
        self.assertEqual(duplicate["classification"], "stale")  # dup delivery is not fresh news
        late = processor.classify(observation_from_candle(
            {**candle, "ts": epoch(2027, 1, 5)}, seq=2, receive_ts=epoch(2027, 1, 20)))
        self.assertEqual(late["classification"], "stale")  # receive lag beyond threshold


class TestCorporateActionReplay(DatasetBReplayFixture):
    def test_adjusted_series_replays_chronologically(self):
        self.ingest_b("SYN:XSYN:F0172", "1d")
        self.engine.build_adjusted_series("SYN:XSYN:F0172", "1d", load_dataset_b_events())
        raw = self.store.query_candles("SYNTHF0172", "1d")
        rows = self.prov.query_adjusted("SYNTHF0172", "1d")
        self.assertEqual(len(rows), len(raw))
        items = [
            {
                "symbol": "SYNTHF0172", "timeframe": "1d", "ts": r["ts"],
                "open": r["open"], "high": r["high"], "low": r["low"],
                "close": r["close"], "volume": r["volume"],
                "source": "simulated", "quality": "simulated",
            }
            for r in rows
        ]
        session = ReplaySession(items, "SYNTHF0172", "1d")
        emitted = session.step(len(items) + 1)
        self.assertTrue(all(b["ts"] > a["ts"] for a, b in zip(emitted, emitted[1:])))
        # pre-split adjusted closes are the raw closes scaled by the 0.25 factor
        self.assertAlmostEqual(emitted[0]["close"], raw[0]["close"] * 0.25)
        self.assertAlmostEqual(emitted[-1]["close"], raw[-1]["close"])


if __name__ == "__main__":
    unittest.main()
