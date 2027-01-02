"""V1.8 timestamp/session-engine tests."""

import unittest
from datetime import date, datetime, timezone

from historical_data.timestamps import CalendarStore, TimestampEngine


def epoch(y, m, d, hh=0, mm=0):
    return int(datetime(y, m, d, hh, mm, tzinfo=timezone.utc).timestamp())


class TestCalendarStore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cal = CalendarStore.load_dataset_c()

    def test_known_holiday_and_weekend_rows(self):
        self.assertEqual(self.cal.session_for("XNYS", date(2027, 1, 1)).status, "HOLIDAY")
        self.assertEqual(self.cal.session_for("XNYS", date(2027, 1, 2)).status, "WEEKEND")
        self.assertFalse(self.cal.is_trading_day("XNYS", date(2027, 1, 1)))

    def test_unknown_dates_are_unknown_never_assumed_open(self):
        session = self.cal.session_for("XNSE", date(2019, 6, 3))  # outside C's 2027 calendar
        self.assertEqual(session.status, "UNKNOWN")
        self.assertIsNone(self.cal.is_trading_day("XNSE", date(2019, 6, 3)))
        # standard default hours still reported for reference
        self.assertEqual(session.open_local, "09:15")

    def test_exchange_timezones(self):
        self.assertEqual(self.cal.timezone_of("XNSE"), "Asia/Kolkata")
        self.assertEqual(self.cal.timezone_of("XNAS"), "America/New_York")


class TestValidateBar(unittest.TestCase):
    def setUp(self):
        self.cal = CalendarStore.load_dataset_c()
        self.now = epoch(2027, 1, 4, 12, 0)

    def codes(self, issues):
        return {(i.code, i.severity) for i in issues}

    def test_grid_misaligned_and_negative(self):
        engine = TimestampEngine(self.cal, now_ts=self.now)
        issues = engine.validate_bar(epoch(2027, 1, 4) + 1, "1d", "XNYS")
        self.assertIn(("GRID_MISALIGNED", "error"), self.codes(issues))
        issues = engine.validate_bar(-300, "5m", "XNYS")
        self.assertIn(("NEGATIVE_TS", "error"), self.codes(issues))

    def test_future_timestamp_rejected(self):
        engine = TimestampEngine(self.cal, now_ts=self.now)
        issues = engine.validate_bar(epoch(2099, 1, 1), "1d", "XNYS")
        self.assertIn(("FUTURE_TIMESTAMP", "error"), self.codes(issues))

    def test_holiday_bar_strict_vs_warn(self):
        ts = epoch(2027, 1, 1, 15, 0)  # XNYS New Year's Day 2027 (HOLIDAY row)
        strict = TimestampEngine(self.cal, now_ts=self.now, session_mode="strict")
        self.assertIn(("NON_TRADING_DAY", "error"), self.codes(strict.validate_bar(ts, "5m", "XNYS")))
        warn = TimestampEngine(self.cal, now_ts=self.now, session_mode="warn")
        self.assertIn(("NON_TRADING_DAY", "warning"), self.codes(warn.validate_bar(ts, "5m", "XNYS")))

    def test_inside_and_outside_session_with_default_hours(self):
        engine = TimestampEngine(CalendarStore(), now_ts=self.now)  # defaults only
        inside = engine.validate_bar(epoch(2027, 1, 4, 3, 45), "5m", "XNSE")  # 09:15 IST
        codes = {i.code for i in inside}
        self.assertNotIn("OUTSIDE_SESSION", codes)
        self.assertIn("CALENDAR_UNKNOWN", codes)  # honest: no calendar row for 2027-01-04 in empty store
        outside = engine.validate_bar(epoch(2027, 1, 4, 2, 30), "5m", "XNSE")  # 08:00 IST
        self.assertIn("OUTSIDE_SESSION", {i.code for i in outside})

    def test_session_off_skips_session_checks_but_not_structural(self):
        engine = TimestampEngine(self.cal, now_ts=self.now, session_mode="off")
        issues = engine.validate_bar(epoch(2027, 1, 1, 15, 0), "5m", "XNYS")
        self.assertEqual(issues, [])
        future = engine.validate_bar(epoch(2099, 1, 1), "1d", "XNYS")
        self.assertIn(("FUTURE_TIMESTAMP", "error"), self.codes(future))


class TestExpectedAndMissing(unittest.TestCase):
    def test_weekday_fallback_daily_synthetic(self):
        engine = TimestampEngine(CalendarStore(), now_ts=epoch(2001, 2, 1))
        expected = engine.expected_bar_starts(
            "XSYN", "1d", date(2001, 1, 1), date(2001, 1, 7), weekday_fallback=True
        )
        self.assertEqual(expected.basis, "weekday_fallback_no_calendar")
        self.assertEqual(len(expected.starts), 5)  # Mon..Fri; Jan 1 2001 was a Monday
        self.assertEqual(expected.unknown_days, [])

    def test_weekday_fallback_intraday_counts_session_bars(self):
        engine = TimestampEngine(CalendarStore(), now_ts=epoch(2027, 2, 1))
        expected = engine.expected_bar_starts(
            "XNSE", "5m", date(2027, 1, 4), date(2027, 1, 4), weekday_fallback=True
        )
        self.assertEqual(len(expected.starts), 75)  # 09:15-15:30 IST at 5m
        self.assertEqual(expected.starts[0], epoch(2027, 1, 4, 3, 45))  # 09:15 IST

    def test_calendar_known_closures_are_not_expected(self):
        engine = TimestampEngine(CalendarStore.load_dataset_c(), now_ts=epoch(2027, 2, 1))
        expected = engine.expected_bar_starts("XNYS", "1d", date(2027, 1, 1), date(2027, 1, 3))
        self.assertNotIn(epoch(2027, 1, 1), expected.starts)  # HOLIDAY
        self.assertEqual(expected.unknown_days, [])  # calendar covers these dates

    def test_missing_enumeration_and_order_and_stale(self):
        engine = TimestampEngine(CalendarStore(), now_ts=epoch(2027, 1, 8))
        a, b, c = epoch(2027, 1, 4), epoch(2027, 1, 5), epoch(2027, 1, 6)
        self.assertEqual(TimestampEngine.missing_bars({a, c}, [a, b, c]), [b])
        violations = TimestampEngine.order_violations([a, c, b, b])
        self.assertEqual(violations["count"], 1)  # only c->b decreases; b->b is equal, not out of order
        self.assertEqual(violations["indices"], [2])
        self.assertTrue(engine.is_stale(a, "1d", now_ts=epoch(2027, 1, 8)))
        self.assertFalse(engine.is_stale(epoch(2027, 1, 7), "1d", now_ts=epoch(2027, 1, 8)))


if __name__ == "__main__":
    unittest.main()
