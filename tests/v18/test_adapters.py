"""V1.8 provider-adapter tests (unittest; mirrors tests/v16 conventions)."""

import itertools
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from historical_data.adapters import (
    AdapterRegistry,
    DatasetBAdapter,
    LicensedProviderAdapter,
    LicensingStatus,
    MockAdapter,
    ProviderFetchError,
    ProviderNotConfiguredError,
    RawRecord,
    TimestampConvention,
    UserCsvHistoricalAdapter,
    default_registry,
)

V15_CAPABILITY_KEYS = {
    "provider_id", "name", "category", "status", "supported_instruments",
    "supported_exchanges", "supported_intervals", "available_date_range",
    "currencies", "adjustment_policy", "update_frequency", "rate_limits",
    "licensing", "attribution", "candle_source", "candle_quality",
}


def rec(symbol="NVDA", exchange="XNAS", ts=1704067200, timeframe="1d", close=100.0, **kw):
    return RawRecord(
        provider_id=kw.pop("provider_id", "mock"),
        provider_symbol=symbol,
        exchange=exchange,
        timeframe=timeframe,
        ts_raw=ts,
        open=close - 1.0, high=close + 1.0, low=close - 2.0, close=close,
        volume=1000.0,
        **kw,
    )


class TestTimestampConvention(unittest.TestCase):
    def test_epoch_units(self):
        self.assertEqual(TimestampConvention("s").to_epoch_seconds(1704067200), 1704067200)
        self.assertEqual(TimestampConvention("ms").to_epoch_seconds(1704067200000), 1704067200)
        self.assertEqual(TimestampConvention("ns").to_epoch_seconds(1704067200000000000), 1704067200)

    def test_iso_z_and_naive_timezone(self):
        z = TimestampConvention().to_epoch_seconds("2027-01-04T03:45:00Z")
        self.assertEqual(z, int(datetime(2027, 1, 4, 3, 45, tzinfo=timezone.utc).timestamp()))
        naive_ist = TimestampConvention(timezone="Asia/Kolkata").to_epoch_seconds("2027-01-04T09:15:00")
        self.assertEqual(naive_ist, z)  # 09:15 IST == 03:45 UTC

    def test_bool_and_garbage_rejected(self):
        with self.assertRaises(ValueError):
            TimestampConvention().to_epoch_seconds(True)
        with self.assertRaises(ValueError):
            TimestampConvention().to_epoch_seconds("not-a-date")


class TestMockAdapter(unittest.TestCase):
    def test_filters_and_copy_isolation(self):
        records = [
            rec(ts=1704067200),
            rec(ts=1704153600),
            rec(symbol="AMD", ts=1704067200),
            rec(timeframe="5m", ts=1704067200),
        ]
        adapter = MockAdapter(records)
        got = list(adapter.fetch(timeframe="1d", provider_symbol="NVDA", start_ts=1704153600))
        self.assertEqual(len(got), 1)
        got[0].extra["mutated"] = True
        again = list(adapter.fetch(timeframe="1d", provider_symbol="NVDA"))
        self.assertEqual(len(again), 2)
        self.assertNotIn("mutated", again[0].extra)  # fixtures cannot be mutated via yields
        self.assertEqual(adapter.capability().provider_id, "mock")
        self.assertEqual(adapter.healthcheck()["status"], "configured")


class TestDatasetBAdapter(unittest.TestCase):
    def test_capability_shape_and_honesty(self):
        cap = DatasetBAdapter().capability().to_dict()
        self.assertTrue(V15_CAPABILITY_KEYS.issubset(cap.keys()))
        self.assertEqual(cap["candle_source"], "simulated")
        self.assertEqual(cap["candle_quality"], "simulated")
        self.assertEqual(cap["dataset_classification"], "B")
        self.assertEqual(cap["licensing_status"], "EXPLICITLY_ALLOWED")
        self.assertTrue(cap["provider_symbol_is_engine_symbol"])

    def test_fetch_bounded_with_original_ids_preserved(self):
        adapter = DatasetBAdapter()
        rows = list(itertools.islice(
            adapter.fetch(timeframe="1d", instrument_id="SYN:XSYN:F0001"), 5))
        self.assertEqual(len(rows), 5)
        self.assertTrue(all(r.provider_symbol == "SYNTHF0001" for r in rows))
        self.assertTrue(all(r.extra["instrument_id_original"] == "SYN:XSYN:F0001" for r in rows))
        self.assertTrue(all(r.extra["timestamp_utc"] for r in rows))  # original ts preserved
        ts_list = [r.ts_raw for r in rows]
        self.assertEqual(ts_list, sorted(ts_list))
        self.assertEqual(rows[0].adjustment_status, "unadjusted")

    def test_unknown_timeframe_and_instrument_raise(self):
        adapter = DatasetBAdapter()
        with self.assertRaises(ProviderFetchError):
            list(adapter.fetch(timeframe="15m"))
        with self.assertRaises(ProviderFetchError):
            list(adapter.fetch(timeframe="1d", instrument_id="SYN:XSYN:NOPE"))


class TestUserCsvHistoricalAdapter(unittest.TestCase):
    def test_wraps_v15_parser_with_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hist.csv"
            path.write_text(
                "ts,symbol,open,high,low,close,volume\n"
                "1704067200,NVDA,99,101,98,100,1000\n"
                "1704153600,NVDA,100,102,99,101,1100\n",
                encoding="utf-8",
            )
            adapter = UserCsvHistoricalAdapter(path, timeframe="1d")
            cap = adapter.capability()
            self.assertEqual(cap.candle_source, "historical")
            self.assertEqual(cap.dataset_classification, "user_supplied")
            rows = list(adapter.fetch(timeframe="1d"))
            self.assertEqual(len(rows), 2)
            self.assertIn("@", rows[0].source_ref)  # file-hash provenance tag
            self.assertEqual(rows[0].provider_symbol, "NVDA")


class TestLicensedProviderAdapter(unittest.TestCase):
    def test_capability_only_never_fetches(self):
        adapter = LicensedProviderAdapter()
        cap = adapter.capability()
        self.assertEqual(cap.status, "not_configured")
        self.assertIsNone(cap.candle_source)
        self.assertEqual(cap.licensing_status, LicensingStatus.REQUIRES_WRITTEN_PERMISSION)
        with self.assertRaises(ProviderNotConfiguredError):
            list(adapter.fetch(timeframe="1d"))


class TestRegistryMerge(unittest.TestCase):
    def test_default_registry_merges_v15_records(self):
        caps = {c["provider_id"]: c for c in default_registry().capabilities()}
        for expected in ("dataset_b_synthetic", "licensed_provider",
                         "synthetic_generator", "fictional_feed", "user_csv"):
            self.assertIn(expected, caps)
        self.assertEqual(caps["synthetic_generator"]["licensing_status"], "EXPLICITLY_ALLOWED")
        self.assertEqual(caps["user_csv"]["licensing_status"], "NOT_DOCUMENTED")
        self.assertEqual(caps["licensed_provider"]["status"], "not_configured")

    def test_duplicate_registration_rejected(self):
        registry = AdapterRegistry()
        registry.register(MockAdapter([]))
        with self.assertRaises(ValueError):
            registry.register(MockAdapter([]))


if __name__ == "__main__":
    unittest.main()
