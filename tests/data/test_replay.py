"""Deterministic replay tests: identical inputs + control scripts must
produce identical emission sequences and hashes."""

import unittest

from data.replay import ReplaySession

BASE = 1_700_000_040


def make_candles(n=50):
    return [
        {
            "symbol": "ACME", "timeframe": "1m", "ts": BASE + i * 60,
            "open": 100.0 + i, "high": 101.0 + i, "low": 99.0 + i,
            "close": 100.5 + i, "volume": 10.0,
            "source": "historical", "quality": "observed",
        }
        for i in range(n)
    ]


def scripted_run(items):
    """A fixed control script; returns (emitted_sequence, session)."""
    session = ReplaySession(items, symbol="ACME", timeframe="1m")
    emitted = []
    session.play()
    emitted += session.advance(1.0)          # speed 1/s -> 1 item
    session.set_speed(4.0)
    emitted += session.advance(1.5)          # -> 6 items
    session.pause()
    emitted += session.advance(10.0)         # paused -> nothing
    emitted += session.step(3)               # manual step -> 3
    session.seek(20)                         # jump forward (hash recomputed)
    emitted += session.advance(0.0)          # still paused
    session.play()
    emitted += session.advance(2.0)          # -> 8 items (cursor 28)
    session.reset()
    emitted_after_reset = session.step(2)
    return emitted, emitted_after_reset, session


class TestDeterministicReplay(unittest.TestCase):
    def test_identical_input_identical_output(self):
        items = make_candles()
        emitted1, after_reset1, s1 = scripted_run(items)
        emitted2, after_reset2, s2 = scripted_run(items)
        self.assertEqual(emitted1, emitted2)
        self.assertEqual(after_reset1, after_reset2)
        self.assertEqual(s1.emission_hash, s2.emission_hash)
        self.assertEqual(s1.dataset_hash, s2.dataset_hash)
        self.assertEqual(s1.cursor, s2.cursor)

    def test_pause_blocks_advance_and_speed_scales(self):
        session = ReplaySession(make_candles(20), "ACME", "1m")
        self.assertEqual(session.advance(5.0), [])  # starts paused
        session.set_speed(2.0)
        session.play()
        self.assertEqual(len(session.advance(1.0)), 2)
        self.assertEqual(len(session.advance(0.4)), 0)  # fractional carry
        self.assertEqual(len(session.advance(0.1)), 1)  # carry completes an item

    def test_reset_restores_start(self):
        session = ReplaySession(make_candles(10), "ACME", "1m")
        session.step(4)
        self.assertEqual(session.cursor, 4)
        session.reset()
        self.assertEqual(session.cursor, 0)
        self.assertFalse(session.playing)
        self.assertEqual(session.visible(), [])
        first = session.step(1)
        self.assertEqual(first[0]["ts"], BASE)

    def test_seek_and_finish(self):
        session = ReplaySession(make_candles(5), "ACME", "1m")
        session.seek(3)
        self.assertEqual(session.cursor, 3)
        rest = session.step(10)  # clamped at the end, no fabrication past data
        self.assertEqual(len(rest), 2)
        self.assertTrue(session.finished)
        self.assertFalse(session.playing)
        self.assertEqual(session.step(1), [])

    def test_invalid_controls_raise(self):
        session = ReplaySession(make_candles(3), "ACME", "1m")
        with self.assertRaises(ValueError):
            session.set_speed(0)
        with self.assertRaises(ValueError):
            session.advance(-1)
        with self.assertRaises(ValueError):
            session.step(-1)

    def test_gaps_in_item_list_are_preserved(self):
        items = make_candles(10)
        del items[5]  # a missing bar in the source series
        session = ReplaySession(items, "ACME", "1m")
        emitted = session.step(20)
        stamps = [c["ts"] for c in emitted]
        self.assertNotIn(BASE + 5 * 60, stamps)
        self.assertEqual(len(stamps), 9)


if __name__ == "__main__":
    unittest.main()
