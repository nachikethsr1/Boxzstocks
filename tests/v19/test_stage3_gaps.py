"""V1.9 Stage 3 — missing 5-minute candles, calendar honesty (D1/D2)."""

import csv
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

from historical_data.corporate_actions import REPO_ROOT  # noqa: F401  (path anchor)
from historical_data.timestamps import CalendarStore, TimestampEngine

CAL_CSV = Path("STOCKMIND_DATA_PREPARATION/prepared_dataset_c/trading_calendars.csv")


def _epoch(y, m, d, hh=0, mm=0):
    return int(datetime(y, m, d, hh, mm, tzinfo=timezone.utc).timestamp())


class TestDatasetCRealCalendar(unittest.TestCase):
    """Regression tests against the REAL prepared Dataset C calendar."""

    @classmethod
    def setUpClass(cls):
        cls.cal = CalendarStore.load_dataset_c()
        cls.raw = {}
        with open(CAL_CSV, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                cls.raw[(r["exchange_code"].strip(), r["session_date"].strip())] = r

    def test_all_scheduled_open_days_load_as_trading(self):
        scheduled = [(ex, d) for (ex, d), r in self.raw.items()
                     if r["session_status"].strip() == "SCHEDULED_OPEN"]
        self.assertGreater(len(scheduled), 900)
        for ex, ds in scheduled[:50]:
            y, m, d = (int(x) for x in ds.split("-"))
            session = self.cal.session_for(ex, date(y, m, d))
            self.assertEqual(session.status, "TRADING", (ex, ds))
            self.assertTrue(self.cal.is_trading_day(ex, date(y, m, d)))

    def test_real_early_close_day_xnys_2027_11_26(self):
        session = self.cal.session_for("XNYS", date(2027, 11, 26))
        self.assertEqual(session.status, "EARLY_CLOSE")
        self.assertEqual((session.open_local, session.close_local), ("09:30", "13:00"))
        self.assertTrue(self.cal.is_trading_day("XNYS", date(2027, 11, 26)))
        engine = TimestampEngine(self.cal, now_ts=_epoch(2027, 12, 1))
        expected = engine.expected_bar_starts("XNYS", "5m", date(2027, 11, 26), date(2027, 11, 26))
        self.assertEqual(len(expected.starts), 42)  # 09:30-13:00 at 5m
        self.assertEqual(expected.unknown_days, [])
        # XNYS is EST (UTC-5) on 2027-11-26: session 09:30-13:00 ET == 14:30-18:00 UTC.
        strict = TimestampEngine(self.cal, now_ts=_epoch(2027, 12, 1), session_mode="strict")
        codes = {(i.code, i.severity) for i in strict.validate_bar(_epoch(2027, 11, 26, 18, 30), "5m", "XNYS")}
        self.assertIn(("OUTSIDE_SESSION", "error"), codes)  # 13:30 ET, after early close
        codes_in = {i.code for i in strict.validate_bar(_epoch(2027, 11, 26, 17, 55), "5m", "XNYS")}
        self.assertNotIn("OUTSIDE_SESSION", codes_in)  # 12:55 ET, inside

    def test_full_trading_day_expected_78_bars(self):
        engine = TimestampEngine(self.cal, now_ts=_epoch(2027, 12, 1))
        expected = engine.expected_bar_starts("XNYS", "5m", date(2027, 3, 15), date(2027, 3, 15))
        self.assertEqual(len(expected.starts), 78)
        self.assertEqual(expected.basis, "dataset_c_calendar")

    def test_holiday_special_session_stays_unknown_not_assumed(self):
        specials = [(ex, ds) for (ex, ds), r in self.raw.items()
                    if "SPECIAL" in r["session_status"].upper()]
        for ex, ds in specials:
            y, m, d = (int(x) for x in ds.split("-"))
            self.assertEqual(self.cal.session_for(ex, date(y, m, d)).status, "UNKNOWN")

    def test_us_daily_monday_not_non_trading(self):
        # D2 regression: Mon 2027-01-04 00:00 UTC daily bar on XNAS.
        engine = TimestampEngine(self.cal, now_ts=_epoch(2027, 6, 1),
                                 session_mode="strict")
        issues = engine.validate_bar(_epoch(2027, 1, 4), "1d", "XNAS")
        self.assertEqual([(i.code, i.severity) for i in issues], [])
        # Sunday-anchored daily bar still flagged (local Sunday 2027-01-03)
        issues_sun = engine.validate_bar(_epoch(2027, 1, 3), "1d", "XNAS")
        self.assertIn(("NON_TRADING_DAY", "error"),
                      {(i.code, i.severity) for i in issues_sun})

    def test_missing_enumeration_exact_ts(self):
        engine = TimestampEngine(self.cal, now_ts=_epoch(2027, 12, 1))
        expected = engine.expected_bar_starts("XNYS", "5m", date(2027, 11, 26), date(2027, 11, 26))
        present = set(expected.starts[1:-1])  # drop first and last bar
        missing = TimestampEngine.missing_bars(present, expected.starts)
        self.assertEqual(missing, [expected.starts[0], expected.starts[-1]])


if __name__ == "__main__":
    unittest.main()
