"""Store, tick->candle aggregation, resampling and CSV ingest tests.

Central invariant under test: missing observations are reported, never
fabricated.
"""

import os
import tempfile
import unittest

from data.ingestion.candles import (
    candles_from_ticks,
    parse_historical_csv,
    resample_candles,
    validate_candle,
)
from data.store import CandleStore

BASE = 1_699_999_200  # aligned to 1h grid (hence also 1m/5m/15m grids)


def make_ticks(symbol="ACME", start=BASE, n=120, price0=100.0):
    ticks = []
    for i in range(n):
        px = price0 + i * 0.1
        ticks.append({
            "seq": i + 1, "symbol": symbol, "ts": start + i,
            "bid": px - 0.05, "ask": px + 0.05, "last": px, "volume": 10.0,
        })
    return ticks


def make_candle(ts, close, timeframe="1m", symbol="ACME", source="historical", quality="observed"):
    return {
        "symbol": symbol, "ts": ts, "timeframe": timeframe,
        "open": close - 0.5, "high": close + 0.5, "low": close - 1.0,
        "close": close, "volume": 100.0, "source": source, "quality": quality,
    }


class TestAggregation(unittest.TestCase):
    def test_tick_aggregation_known_values(self):
        candles, report = candles_from_ticks(make_ticks(n=120), "1m", expected_per_bar=60)
        self.assertEqual(report["accepted"], 2)
        self.assertEqual(report["partial_bars"], 0)
        first, second = candles
        self.assertEqual(first["ts"], BASE)
        self.assertEqual(first["open"], 100.0)
        self.assertAlmostEqual(first["close"], 105.9)
        self.assertEqual(first["high"], first["close"])
        self.assertEqual(first["low"], 100.0)
        self.assertEqual(first["volume"], 600.0)
        self.assertEqual(first["quality"], "observed")
        self.assertEqual(second["ts"], BASE + 60)

    def test_partial_bucket_flagged_not_filled(self):
        candles, report = candles_from_ticks(make_ticks(n=90), "1m", expected_per_bar=60)
        self.assertEqual(report["partial_bars"], 1)
        self.assertEqual(candles[1]["quality"], "partial")
        self.assertEqual(len(candles), 2)  # no third fabricated bar

    def test_validation_rejects_bad_candles(self):
        good = make_candle(BASE, 100.0)
        self.assertIsNone(validate_candle(good))
        self.assertIn("high < low", validate_candle({**good, "high": 1.0}))
        self.assertIn("not aligned", validate_candle({**good, "ts": BASE + 30}))
        self.assertIn("source", validate_candle({**good, "source": "cnbc"}))
        self.assertIn("volume", validate_candle({**good, "volume": -1}))

    def test_resample_complete_only(self):
        finer = [make_candle(BASE + i * 60, 100.0 + i) for i in range(5)]
        out, report = resample_candles(finer, "1m", "5m")
        self.assertEqual(report["accepted"], 1)
        self.assertEqual(out[0]["quality"], "resampled")
        self.assertEqual(out[0]["volume"], 500.0)
        # Remove the middle bar: bucket must be dropped, not completed.
        gapped = finer[:2] + finer[3:]
        out2, report2 = resample_candles(gapped, "1m", "5m")
        self.assertEqual(out2, [])
        self.assertEqual(report2["dropped_incomplete_buckets"], 1)


class TestStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = CandleStore(os.path.join(self.tmp.name, "market.db"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_roundtrip_and_duplicate_handling(self):
        candles = [make_candle(BASE + i * 60, 100.0 + i) for i in range(3)]
        r1 = self.store.add_candles(candles)
        self.assertEqual(r1["accepted"], 3)
        r2 = self.store.add_candles(candles)
        self.assertEqual(r2["accepted"], 0)
        self.assertEqual(r2["duplicates_ignored"], 3)
        rows = self.store.query_candles("ACME", "1m")
        self.assertEqual([c["ts"] for c in rows], [BASE, BASE + 60, BASE + 120])

    def test_rejected_candles_not_stored(self):
        bad = make_candle(BASE, 100.0)
        bad["high"] = 1.0
        report = self.store.add_candles([bad])
        self.assertEqual(report["accepted"], 0)
        self.assertEqual(len(report["rejected"]), 1)
        self.assertEqual(self.store.bounds("ACME", "1m"), (None, None, 0))

    def test_quality_report_detects_gap_without_fabrication(self):
        candles = [make_candle(BASE, 100.0), make_candle(BASE + 60, 101.0),
                   make_candle(BASE + 180, 103.0)]  # BASE+120 missing
        self.store.add_candles(candles)
        report = self.store.quality_report("ACME", "1m")
        self.assertEqual(report["bar_count"], 3)
        self.assertEqual(report["expected_bars"], 4)
        self.assertEqual(report["missing_count"], 1)
        self.assertEqual(report["missing_ts"], [BASE + 120])
        self.assertAlmostEqual(report["coverage"], 0.75)
        # The gap stays absent in query results.
        rows = self.store.query_candles("ACME", "1m")
        self.assertNotIn(BASE + 120, [c["ts"] for c in rows])

    def test_ladder_resample(self):
        candles = [make_candle(BASE + i * 60, 100.0 + i) for i in range(10)]
        self.store.add_candles(candles)
        reports = self.store.build_timeframe_ladder("ACME")
        by_to = {r["to"]: r for r in reports}
        self.assertEqual(by_to["5m"]["inserted"], 2)
        self.assertEqual(self.store.bounds("ACME", "5m")[2], 2)
        rows5 = self.store.query_candles("ACME", "5m")
        self.assertTrue(all(c["quality"] == "resampled" for c in rows5))


class TestHistoricalCsvIngest(unittest.TestCase):
    def test_csv_parse_counts_rejects_and_out_of_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "hist.csv")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("ts,symbol,open,high,low,close,volume\n")
                fh.write(f"{BASE},ACME,100,101,99,100.5,10\n")
                fh.write(f"{BASE + 60},ACME,100.5,102,100,101.5,12\n")
                fh.write("not-a-number,ACME,1,1,1,1,1\n")          # bad ts -> rejected
                fh.write(f"{BASE + 90},ACME,101,102,100,101,9\n")   # misaligned -> rejected
                fh.write(f"{BASE + 60},ACME,101,102,100,101,9\n")   # out of order (equal ts ok? earlier than prev? prev=60 -> not <)
                fh.write(f"{BASE + 120},ACME,101,103,101,102,11\n")
            candles, report = parse_historical_csv(path, "1m")
        self.assertEqual(report["rejected_count"], 2)
        self.assertEqual(report["accepted"], 4)
        self.assertTrue(all(c["source"] == "historical" for c in candles))
        self.assertTrue(all(c["quality"] == "observed" for c in candles))


if __name__ == "__main__":
    unittest.main()
