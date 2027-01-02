"""V1.8 ingestion-pipeline end-to-end tests (mock adapters + Dataset B)."""

import tempfile
import unittest
from datetime import datetime, timezone

from data.store import CandleStore
from historical_data.adapters import (
    AdapterCapability,
    AdapterRegistry,
    DatasetBAdapter,
    LicensingStatus,
    MockAdapter,
    default_registry,
)
from historical_data.corporate_actions import load_dataset_b_events
from historical_data.mapping import InstrumentMappingStore, InstrumentRecord, register_dataset_b
from historical_data.pipeline import IngestionEngine, IngestionRequest
from historical_data.provenance import ProvenanceStore
from historical_data.timestamps import CalendarStore, TimestampEngine


def epoch(y, m, d, hh=0):
    return int(datetime(y, m, d, hh, tzinfo=timezone.utc).timestamp())


def day_ts(i):
    return epoch(2027, 1, 4) + i * 86400  # Mon 2027-01-04 + i days


def mock_record(symbol="NVDA", exchange="XNAS", ts=None, close=100.0, **over):
    base = {
        "provider_id": "mock",
        "provider_symbol": symbol,
        "exchange": exchange,
        "timeframe": "1d",
        "ts_raw": day_ts(0) if ts is None else ts,
        "open": close - 1, "high": close + 1, "low": close - 2, "close": close,
        "volume": 1000.0,
        "source_ref": "fixture:test",
        "adjustment_status": "unadjusted",
        "extra": {},
    }
    base.update(over)
    return base


def unclear_capability():
    return AdapterCapability(
        provider_id="unclear_mock", name="Unclear mock", category="mock",
        status="configured", supported_instruments=["NVDA"],
        supported_exchanges=["XNAS"], supported_intervals=["1d"],
        available_date_range="fixture", currencies=["USD"],
        adjustment_policy="as supplied", update_frequency="static",
        rate_limits="none", licensing="ambiguous mock terms", attribution="n/a",
        candle_source="simulated", candle_quality="simulated",
        licensing_status=LicensingStatus.UNCLEAR, dataset_classification="mock",
    )


class PipelineFixture(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = self._tmp.name
        self.store = CandleStore(f"{tmp}/market.db")
        self.prov = ProvenanceStore(f"{tmp}/prov.db")
        self.mapping = InstrumentMappingStore(
            instruments=[
                InstrumentRecord("EQ:XNAS:NVDA", "NVDA", exchange_code="XNAS"),
                InstrumentRecord("EQ:XNSE:RELIANCE", "RELIANCE", exchange_code="XNSE"),
                InstrumentRecord("EQ:XBOM:RELIANCE", "RELIANCE", exchange_code="XBOM"),
            ],
            symbol_registry=self.prov,
        )
        self.mapping.register_provider_symbol("mock", "NVDA", "XNAS", "EQ:XNAS:NVDA")
        self.mapping.register_provider_symbol("mock", "RELIANCE", "XNSE", "EQ:XNSE:RELIANCE")
        self.mapping.register_provider_symbol("mock", "RELIANCE", "XBOM", "EQ:XBOM:RELIANCE")
        self.registry = AdapterRegistry()
        self.now = epoch(2027, 2, 1)
        self.timestamps = TimestampEngine(CalendarStore(), now_ts=self.now)

    def engine(self):
        return IngestionEngine(
            self.store, self.prov, self.registry, self.mapping, self.timestamps
        )

    def request(self, **kw):
        kw.setdefault("provider_id", "mock")
        kw.setdefault("timeframe", "1d")
        kw.setdefault("instrument_id", "EQ:XNAS:NVDA")
        return IngestionRequest(**kw)


class TestHappyPath(PipelineFixture):
    def test_ingest_provenance_and_idempotent_rerun(self):
        records = [mock_record(ts=day_ts(i), close=100.0 + i) for i in range(5)]
        self.registry.register(MockAdapter(records))
        engine = self.engine()
        report = engine.ingest(self.request())
        self.assertEqual(report.status, "completed")
        self.assertEqual((report.fetched, report.accepted), (5, 5))
        self.assertTrue(report.gate_allowed)
        first, last, count = self.store.bounds("XNAS_NVDA", "1d")
        self.assertEqual(count, 5)
        row = self.prov.get_existing("mock", "EQ:XNAS:NVDA", "1d", day_ts(0))
        self.assertIsNotNone(row)
        self.assertEqual(row["provider_symbol"], "NVDA")
        self.assertEqual(row["source_ref"], "fixture:test")
        self.assertEqual(row["retrieved_at"], self.now)
        self.assertEqual(row["original_ts_raw"], str(day_ts(0)))
        self.assertEqual(row["dataset_classification"], "mock")
        self.assertEqual(row["licensing_status"], "EXPLICITLY_ALLOWED")
        # idempotent re-run: identical deliveries are duplicates, never rewrites
        report2 = engine.ingest(self.request())
        self.assertEqual(report2.accepted, 0)
        self.assertEqual(report2.duplicates_identical, 5)
        self.assertEqual(self.store.bounds("XNAS_NVDA", "1d")[2], 5)

    def test_in_batch_duplicate_counted_once(self):
        record = mock_record()
        self.registry.register(MockAdapter([record, dict(record)]))
        report = self.engine().ingest(self.request())
        self.assertEqual((report.accepted, report.duplicates_identical), (1, 1))

    def test_batch_flush_path(self):
        records = [mock_record(ts=day_ts(i)) for i in range(5)]
        self.registry.register(MockAdapter(records))
        report = self.engine().ingest(self.request(batch_size=2))
        self.assertEqual(report.accepted, 5)
        self.assertEqual(self.store.bounds("XNAS_NVDA", "1d")[2], 5)


class TestQuarantine(PipelineFixture):
    def test_conflicting_record_quarantined_never_overwritten(self):
        self.registry.register(MockAdapter([mock_record(close=100.0)]), replace=False)
        engine = self.engine()
        engine.ingest(self.request())
        self.registry.register(MockAdapter([mock_record(close=101.0)]), replace=True)
        report = engine.ingest(self.request())
        self.assertEqual(report.accepted, 0)
        self.assertEqual(report.conflicts, 1)
        self.assertEqual(report.quarantined.get("CONFLICT_WITH_STORED"), 1)
        stored = self.store.query_candles("XNAS_NVDA", "1d", limit=1)[0]
        self.assertEqual(stored["close"], 100.0)  # original wins, loudly quarantined

    def test_unmapped_and_ambiguous_symbols(self):
        self.registry.register(MockAdapter([
            mock_record(symbol="ZZZZ"),
            mock_record(symbol="RELIANCE", exchange="", ts=day_ts(1)),
        ]))
        report = self.engine().ingest(self.request(instrument_id=None))
        self.assertEqual(report.accepted, 0)
        self.assertEqual(report.quarantined.get("UNMAPPED"), 1)
        self.assertEqual(report.quarantined.get("AMBIGUOUS"), 1)

    def test_future_and_invalid_records_quarantined(self):
        self.registry.register(MockAdapter([
            mock_record(ts=epoch(2099, 1, 1)),
            mock_record(ts=day_ts(1), open=100.0, high=90.0, low=110.0, close=100.0),
        ]))
        report = self.engine().ingest(self.request())
        self.assertEqual(report.accepted, 0)
        self.assertEqual(report.quarantined.get("FUTURE_TIMESTAMP"), 1)
        self.assertEqual(report.quarantined.get("VALIDATION"), 1)
        self.assertEqual(self.store.symbols(), [])


class TestGates(PipelineFixture):
    def test_licensed_provider_rejected_at_gate(self):
        registry = default_registry()
        engine = IngestionEngine(
            self.store, self.prov, registry, self.mapping, self.timestamps
        )
        report = engine.ingest(IngestionRequest(provider_id="licensed_provider", timeframe="1d"))
        self.assertEqual(report.status, "rejected_gate")
        self.assertFalse(report.gate_allowed)
        self.assertEqual(self.store.symbols(), [])

    def test_unclear_provider_trains_denied_ingest_allowed(self):
        self.registry.register(MockAdapter([mock_record()], capability=unclear_capability()))
        self.mapping.register_provider_symbol("unclear_mock", "NVDA", "XNAS", "EQ:XNAS:NVDA")
        engine = self.engine()
        denied = engine.ingest(self.request(provider_id="unclear_mock", purpose="training"))
        self.assertEqual(denied.status, "rejected_gate")
        allowed = engine.ingest(self.request(provider_id="unclear_mock", purpose="ingest_replay"))
        self.assertEqual(allowed.status, "completed")
        self.assertEqual(allowed.accepted, 1)


class TestResumeAndOrdering(PipelineFixture):
    def test_resume_skips_completed_bars(self):
        records = [mock_record(ts=day_ts(i)) for i in range(10)]
        self.registry.register(MockAdapter(records))
        engine = self.engine()
        first = engine.ingest(self.request(limit=4, batch_size=3))
        self.assertEqual(first.accepted, 4)
        resumed = engine.resume(first.run_id, limit=None)
        self.assertEqual(resumed.resumed_from, first.run_id)
        self.assertEqual(resumed.resumed_skipped, 4)
        self.assertEqual(resumed.accepted, 6)
        self.assertEqual(self.store.bounds("XNAS_NVDA", "1d")[2], 10)

    def test_out_of_order_detected_but_ingested(self):
        records = [mock_record(ts=day_ts(i)) for i in reversed(range(5))]
        self.registry.register(MockAdapter(records))
        report = self.engine().ingest(self.request())
        self.assertEqual(report.out_of_order, 4)
        self.assertEqual(report.accepted, 5)
        queried = [c["ts"] for c in self.store.query_candles("XNAS_NVDA", "1d")]
        self.assertEqual(queried, sorted(queried))


class TestMissingAndStale(PipelineFixture):
    def test_missing_wednesday_enumerated_not_filled(self):
        records = [mock_record(ts=day_ts(i)) for i in (0, 1, 3, 4)]  # Wed 2027-01-06 missing
        self.registry.register(MockAdapter(records))
        report = self.engine().ingest(self.request())
        per = report.per_instrument["EQ:XNAS:NVDA"]
        self.assertEqual(per["missing_count"], 1)
        self.assertEqual(per["missing_sample"], [epoch(2027, 1, 6)])
        self.assertEqual(self.store.bounds("XNAS_NVDA", "1d")[2], 4)  # nothing fabricated

    def test_stale_flag_uses_request_clock(self):
        self.registry.register(MockAdapter([mock_record(ts=day_ts(0))]))
        fresh = self.engine().ingest(self.request(now_ts=epoch(2027, 1, 5)))
        self.assertFalse(fresh.per_instrument["EQ:XNAS:NVDA"]["stale"])
        stale = self.engine().ingest(self.request(now_ts=epoch(2027, 3, 1)))
        self.assertTrue(stale.per_instrument["EQ:XNAS:NVDA"]["stale"])


class TestDatasetBEndToEnd(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = self._tmp.name
        self.store = CandleStore(f"{tmp}/market.db")
        self.prov = ProvenanceStore(f"{tmp}/prov.db")
        self.mapping = InstrumentMappingStore.load_dataset_c(symbol_registry=self.prov)
        register_dataset_b(self.mapping)
        self.registry = default_registry()
        self.timestamps = TimestampEngine(CalendarStore.load_dataset_c())
        self.engine = IngestionEngine(
            self.store, self.prov, self.registry, self.mapping, self.timestamps
        )

    def test_daily_ingest_120_bars_and_idempotency(self):
        req = IngestionRequest(
            provider_id="dataset_b_synthetic", timeframe="1d",
            instrument_id="SYN:XSYN:F0001",
        )
        report = self.engine.ingest(req)
        self.assertEqual((report.accepted, report.fetched), (120, 120))
        self.assertEqual(self.store.bounds("SYNTHF0001", "1d")[2], 120)
        row = self.prov.get_existing("dataset_b_synthetic", "SYN:XSYN:F0001", "1d",
                                     self.store.bounds("SYNTHF0001", "1d")[0])
        self.assertEqual(row["dataset_classification"], "B")
        again = self.engine.ingest(req)
        self.assertEqual((again.accepted, again.duplicates_identical), (0, 120))

    def test_5m_ingest_matches_prepared_file(self):
        expected = sum(1 for _ in DatasetBAdapter().fetch(
            timeframe="5m", instrument_id="SYN:XSYN:F0001"))
        self.assertGreater(expected, 0)
        report = self.engine.ingest(IngestionRequest(
            provider_id="dataset_b_synthetic", timeframe="5m",
            instrument_id="SYN:XSYN:F0001",
        ))
        self.assertEqual(report.accepted, expected)
        self.assertEqual(self.store.bounds("SYNTHF0001", "5m")[2], expected)

    def test_adjusted_series_kept_separate_with_audit(self):
        self.engine.ingest(IngestionRequest(
            provider_id="dataset_b_synthetic", timeframe="1d",
            instrument_id="SYN:XSYN:F0172",
        ))
        raw_first = self.store.query_candles("SYNTHF0172", "1d", limit=1)[0]
        result = self.engine.build_adjusted_series(
            "SYN:XSYN:F0172", "1d", load_dataset_b_events()
        )
        self.assertGreater(result["adjusted_bars"], 0)
        adjusted = self.prov.query_adjusted("SYNTHF0172", "1d")
        self.assertAlmostEqual(adjusted[0]["cumulative_factor"], 0.25)
        self.assertAlmostEqual(adjusted[-1]["cumulative_factor"], 1.0)
        self.assertGreater(self.store.query_candles("SYNTHF0172", "1d", limit=1)[0]["close"], 0)
        self.assertEqual(
            self.store.query_candles("SYNTHF0172", "1d", limit=1)[0]["close"], raw_first["close"]
        )  # raw untouched
        audit = self.prov.adjustment_audit("SYN:XSYN:F0172")
        self.assertTrue(any(a["event_id"] == "SCE-SCN-0172" for a in audit))
        again = self.engine.build_adjusted_series(
            "SYN:XSYN:F0172", "1d", load_dataset_b_events()
        )
        self.assertEqual(again["audit_entries_new"], 0)  # idempotent audit


if __name__ == "__main__":
    unittest.main()
