"""V1.8 corporate-action foundation tests."""

import copy
import unittest
from datetime import datetime, timezone

from historical_data.adapters import DatasetBAdapter
from historical_data.corporate_actions import (
    AdjustmentEngine,
    CorporateActionEvent,
    events_for,
    load_dataset_b_events,
    load_dataset_c_events,
    parse_split_factor,
)


def epoch(y, m, d, hh=0):
    return int(datetime(y, m, d, hh, tzinfo=timezone.utc).timestamp())


def bar(ts, close, volume=1000.0):
    return {
        "symbol": "TEST", "timeframe": "1d", "ts": ts,
        "open": close - 1, "high": close + 1, "low": close - 2, "close": close,
        "volume": volume, "source": "simulated", "quality": "simulated",
    }


class TestParsers(unittest.TestCase):
    def test_split_description_parsing(self):
        self.assertAlmostEqual(parse_split_factor("Ten-for-one forward stock split"), 0.1)
        self.assertAlmostEqual(parse_split_factor("4-for-1 split"), 0.25)
        self.assertAlmostEqual(parse_split_factor("2:1 bonus issue"), 2 / 3)
        self.assertIsNone(parse_split_factor("no ratio mentioned here"))  # never guessed


class TestAdjustmentEngine(unittest.TestCase):
    def setUp(self):
        self.engine = AdjustmentEngine()
        self.days = [epoch(2027, 1, 4), epoch(2027, 1, 5), epoch(2027, 1, 6), epoch(2027, 1, 7)]
        self.candles = [bar(ts, 100.0 + i) for i, ts in enumerate(self.days)]

    def test_split_backward_adjustment_and_immutability(self):
        snapshot = copy.deepcopy(self.candles)
        event = CorporateActionEvent(
            event_id="EV1", event_type="STOCK_SPLIT",
            effective_ts=self.days[2], price_factor=0.25, share_factor=4.0,
        )
        adjusted, audit = self.engine.apply(self.candles, [event])
        self.assertEqual(self.candles, snapshot)  # raw untouched
        self.assertIsNot(adjusted[0], self.candles[0])
        self.assertAlmostEqual(adjusted[0]["close"], 100.0 * 0.25)
        self.assertAlmostEqual(adjusted[1]["close"], 101.0 * 0.25)
        self.assertAlmostEqual(adjusted[2]["close"], 102.0)  # ex-date bar unadjusted
        self.assertAlmostEqual(adjusted[0]["volume"], 4000.0)
        self.assertEqual(len(audit), 1)
        self.assertAlmostEqual(audit[0].factor_before, 0.25)
        self.assertAlmostEqual(audit[0].factor_after, 1.0)
        self.assertEqual(audit[0].method, "split_bonus_factor")

    def test_reverse_split(self):
        event = CorporateActionEvent(
            event_id="EV2", event_type="REVERSE_SPLIT",
            effective_ts=self.days[1], price_factor=5.0, share_factor=0.2,
        )
        adjusted, _ = self.engine.apply(self.candles, [event])
        self.assertAlmostEqual(adjusted[0]["close"], 500.0)
        self.assertAlmostEqual(adjusted[0]["volume"], 200.0)

    def test_dividend_factor_from_prior_close(self):
        event = CorporateActionEvent(
            event_id="EV3", event_type="DIVIDEND",
            effective_ts=self.days[2], cash_amount=2.0,
        )
        adjusted, audit = self.engine.apply(self.candles, [event])
        expected = 1 - 2.0 / 101.0  # prior close is day-2 bar (101)
        self.assertAlmostEqual(adjusted[0]["close"], 100.0 * expected)
        self.assertAlmostEqual(adjusted[2]["close"], 102.0)
        self.assertEqual(audit[0].method, "dividend_adjusted_close")
        self.assertAlmostEqual(adjusted[0]["volume"], 1000.0)  # dividends do not scale volume

    def test_dividend_without_prior_bar_is_audited_skip(self):
        event = CorporateActionEvent(
            event_id="EV4", event_type="DIVIDEND",
            effective_ts=self.days[0], cash_amount=2.0,
        )
        adjusted, audit = self.engine.apply(self.candles, [event])
        self.assertEqual(audit[0].method, "dividend_no_prior_close")
        self.assertAlmostEqual(adjusted[0]["close"], 100.0)

    def test_rights_terp_factor(self):
        event = CorporateActionEvent(
            event_id="EV5", event_type="RIGHTS_ISSUE",
            effective_ts=self.days[2], rights_ratio=0.5, subscription_price=80.0,
        )
        adjusted, audit = self.engine.apply(self.candles, [event])
        terp = (101.0 + 0.5 * 80.0) / 1.5
        self.assertAlmostEqual(adjusted[0]["close"], 100.0 * terp / 101.0)
        self.assertEqual(audit[0].method, "rights_terp")

    def test_symbol_change_and_unknown_types_audit_only(self):
        rename = CorporateActionEvent(
            event_id="EV6", event_type="SYMBOL_CHANGE", effective_ts=self.days[2],
            old_symbol="FB", new_symbol="META",
        )
        deal = CorporateActionEvent(
            event_id="EV7", event_type="ACQUISITION", effective_ts=self.days[2],
        )
        adjusted, audit = self.engine.apply(self.candles, [rename, deal])
        self.assertEqual([c["close"] for c in adjusted], [c["close"] for c in self.candles])
        methods = {a.event_id: a.method for a in audit}
        self.assertEqual(methods["EV6"], "symbol_change_no_price_adjustment")
        self.assertEqual(methods["EV7"], "no_price_adjustment")

    def test_missing_ratio_is_skipped_not_guessed(self):
        event = CorporateActionEvent(
            event_id="EV8", event_type="STOCK_SPLIT", effective_ts=self.days[2],
            price_factor=None,
        )
        adjusted, audit = self.engine.apply(self.candles, [event])
        self.assertEqual(audit[0].method, "split_ratio_missing")
        self.assertAlmostEqual(adjusted[0]["close"], 100.0)


class TestDatasetEventLoaders(unittest.TestCase):
    def test_dataset_c_events(self):
        events = load_dataset_c_events()
        self.assertEqual(len(events), 14)
        ce1 = next(e for e in events if e.event_id == "CE-001")
        self.assertEqual(ce1.instrument_id, "EQ:XNAS:NVDA")
        self.assertAlmostEqual(ce1.price_factor, 0.1)  # "Ten-for-one"
        self.assertEqual(ce1.dataset_classification, "C")
        scoped = events_for(events, instrument_id="EQ:XNAS:NVDA")
        self.assertTrue(any(e.event_id == "CE-001" for e in scoped))

    def test_dataset_b_synthetic_events_and_apply(self):
        events = load_dataset_b_events()
        self.assertGreater(len(events), 0)
        split = next(e for e in events if e.event_id == "SCE-SCN-0172")
        self.assertEqual(split.event_type, "STOCK_SPLIT")
        self.assertAlmostEqual(split.price_factor, 0.25)
        self.assertAlmostEqual(split.share_factor, 4.0)
        self.assertEqual(split.dataset_classification, "B")

        adapter = DatasetBAdapter()
        raw = [
            {
                "symbol": r.provider_symbol, "timeframe": "1d", "ts": int(r.ts_raw),
                "open": r.open, "high": r.high, "low": r.low, "close": r.close,
                "volume": r.volume, "source": "simulated", "quality": "simulated",
            }
            for r in adapter.fetch(timeframe="1d", provider_symbol="SYNTHF0172")
        ]
        self.assertGreater(len(raw), 50)
        adjusted, audit = AdjustmentEngine().apply(raw, [split])
        self.assertAlmostEqual(adjusted[0]["adjustment_factor"], 0.25)
        self.assertAlmostEqual(adjusted[-1]["adjustment_factor"], 1.0)
        self.assertTrue(any(a.method == "split_bonus_factor" for a in audit))


if __name__ == "__main__":
    unittest.main()
