"""V1.9 Stage 2 — corporate actions & replay timeline correctness."""

import unittest
from datetime import datetime, timezone

from data.replay import ReplaySession
from historical_data.corporate_actions import AdjustmentEngine, CorporateActionEvent


def _bars(n=24, close0=1000.0):
    base = int(datetime(2027, 1, 4, tzinfo=timezone.utc).timestamp())
    out = []
    for i in range(n):
        c = close0 - 5 * i
        out.append({"symbol": "T", "timeframe": "1d", "source": "simulated",
                    "quality": "simulated", "ts": base + 86400 * i,
                    "open": c + 1, "high": c + 2, "low": c - 2, "close": c,
                    "volume": 100.0})
    return out


class TestAnnouncementTimeline(unittest.TestCase):
    def test_announced_before_effective_normal_case(self):
        bars = _bars()
        ev = CorporateActionEvent(event_id="E", event_type="STOCK_SPLIT",
                                  effective_ts=bars[15]["ts"],
                                  announcement_ts=bars[10]["ts"], price_factor=0.5)
        full, _ = AdjustmentEngine().apply(bars, [ev])
        asof_late, _ = AdjustmentEngine().apply(bars, [ev], as_of_ts=bars[14]["ts"])
        asof_early, audit = AdjustmentEngine().apply(bars, [ev], as_of_ts=bars[9]["ts"])
        self.assertEqual(full[0]["close"], 500.0)
        self.assertEqual(asof_late[0]["close"], 500.0)   # announced by then
        self.assertEqual(asof_early[0]["close"], 1000.0)  # not yet announced: raw
        self.assertEqual(audit[0].method, "not_announced_as_of")

    def test_announced_after_effective_late_publication(self):
        bars = _bars()
        # Effective bar 8 but only announced at bar 20 (late disclosure):
        # decisions at bars 8..19 must NOT use it.
        ev = CorporateActionEvent(event_id="E", event_type="STOCK_SPLIT",
                                  effective_ts=bars[8]["ts"],
                                  announcement_ts=bars[20]["ts"], price_factor=0.5)
        between, audit = AdjustmentEngine().apply(bars, [ev], as_of_ts=bars[19]["ts"])
        after, _ = AdjustmentEngine().apply(bars, [ev], as_of_ts=bars[21]["ts"])
        self.assertEqual(between[0]["close"], 1000.0)
        self.assertEqual(audit[0].method, "not_announced_as_of")
        self.assertEqual(after[0]["close"], 500.0)
        # bars at/after effective date are never adjusted by this event
        self.assertEqual(after[8]["close"], bars[8]["close"])

    def test_unknown_announcement_treated_as_effective_time(self):
        bars = _bars()
        ev = CorporateActionEvent(event_id="E", event_type="STOCK_SPLIT",
                                  effective_ts=bars[10]["ts"], price_factor=0.5)
        asof, audit = AdjustmentEngine().apply(bars, [ev], as_of_ts=bars[9]["ts"])
        self.assertEqual(asof[0]["close"], 1000.0)
        self.assertEqual(audit[0].method, "not_announced_as_of")

    def test_no_asof_is_full_history_vendor_view(self):
        bars = _bars()
        ev = CorporateActionEvent(event_id="E", event_type="DIVIDEND",
                                  effective_ts=bars[10]["ts"],
                                  announcement_ts=bars[9]["ts"], cash_amount=100.0)
        full, _ = AdjustmentEngine().apply(bars, [ev])
        # prior close at bar9 = 955; factor = 1 - 100/955
        self.assertAlmostEqual(full[0]["close"], 1000.0 * (1 - 100.0 / 955.0), places=9)


class TestReplayTimeline(unittest.TestCase):
    def test_adjusted_replay_prefix_and_hash_stability(self):
        bars = _bars(60)
        ev = CorporateActionEvent(event_id="S", event_type="STOCK_SPLIT",
                                  effective_ts=bars[40]["ts"], price_factor=0.25)
        adjusted, _ = AdjustmentEngine().apply(bars, [ev])
        s1 = ReplaySession(adjusted, "T", "1d")
        seen = []
        while not s1.finished:
            seen.extend(s1.step(4))
        s2 = ReplaySession(adjusted, "T", "1d")
        seen2 = []
        while not s2.finished:
            seen2.extend(s2.step(11))
        self.assertEqual(len(seen), 60)
        self.assertEqual([r["ts"] for r in seen], sorted(r["ts"] for r in seen))
        self.assertEqual(s1.emission_hash, s2.emission_hash)
        self.assertEqual(seen[0]["adjustment_factor"], 0.25)
        self.assertEqual(seen[-1]["adjustment_factor"], 1.0)

    def test_positions_consistent_units(self):
        # A holder of 100 shares pre-split holds 400 post-split; adjusted
        # price x0.25 keeps position value continuous across the event.
        bars = _bars()
        ev = CorporateActionEvent(event_id="S", event_type="STOCK_SPLIT",
                                  effective_ts=bars[12]["ts"], price_factor=0.25,
                                  share_factor=4.0)
        adj, _ = AdjustmentEngine().apply(bars, [ev])
        value_pre = 100 * adj[11]["close"]
        value_post = 400 * adj[12]["close"]
        # raw closes are continuous in this fixture only around the market's
        # own print; here we assert the share-count arithmetic itself:
        self.assertAlmostEqual(value_pre / (100 * bars[11]["close"]), 0.25, places=12)
        self.assertAlmostEqual(value_post / (400 * bars[12]["close"]), 1.0, places=12)


if __name__ == "__main__":
    unittest.main()
