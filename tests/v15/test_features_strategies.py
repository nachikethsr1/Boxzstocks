"""Feature engineering + strategy library: hand-checks, leakage, validation."""

import math
import unittest

from research_engine.features import FEATURE_CATALOG, compute_features
from research_engine.strategies import STRATEGY_LIBRARY, generate_signals, validate_strategy_params


def _candles(closes, volumes=None, tf="5m", start=1704067200, step=300):
    rows = []
    for i, c in enumerate(closes):
        rows.append({
            "symbol": "TST", "ts": start + step * i, "timeframe": tf,
            "open": c, "high": c * 1.002, "low": c * 0.998, "close": c,
            "volume": (volumes[i] if volumes else 1000.0),
            "source": "simulated", "quality": "simulated",
        })
    return rows


class TestFeatures(unittest.TestCase):
    def test_catalog_complete(self):
        payload = compute_features(_candles([100.0] * 60), "5m")
        for name in payload["features"]:
            self.assertIn(name, FEATURE_CATALOG)
            entry = FEATURE_CATALOG[name]
            for key in ("formula", "inputs", "lookback", "warmup", "units", "limitations"):
                self.assertIn(key, entry)

    def test_hand_checked_momentum_and_sma_distance(self):
        closes = [100.0 + i for i in range(80)]  # linear +1/bar
        f = compute_features(_candles(closes), "5m")["features"]
        # momentum_50 at index 60: close60/close10 - 1 = 160/110-1
        self.assertAlmostEqual(f["momentum_50"][60], 160.0 / 110.0 - 1.0, places=12)
        self.assertIsNone(f["momentum_50"][49])  # warm-up is None, never filled
        # sma_distance_20 at 50: SMA20 of closes[31..50] = mean(131..150)=140.5; close50=150
        self.assertAlmostEqual(f["sma_distance_20"][50], 150.0 / 140.5 - 1.0, places=12)
        # log return constant-ish for first step
        self.assertAlmostEqual(f["log_return"][1], math.log(101.0 / 100.0), places=12)

    def test_rsi_bounds_and_trend(self):
        up = compute_features(_candles([100.0 + i for i in range(40)]), "5m")["features"]
        self.assertEqual(up["rsi_14"][20], 100.0)  # all gains
        down = compute_features(_candles([200.0 - i for i in range(40)]), "5m")["features"]
        self.assertEqual(down["rsi_14"][20], 0.0)  # all losses

    def test_vwap_session_hand_checked(self):
        rows = _candles([100.0, 110.0, 120.0], volumes=[10.0, 10.0, 10.0])
        f = compute_features(rows, "5m")["features"]
        # typical prices: 100,110,120 (open=close, high/low ±0.2% → typical=close approx: (1.002+0.998+1)/3=1.0)
        self.assertAlmostEqual(f["vwap_session"][0], 100.0, places=9)
        self.assertAlmostEqual(f["vwap_session"][1], 105.0, places=9)
        self.assertAlmostEqual(f["vwap_session"][2], 110.0, places=9)

    def test_no_lookahead_truncation_invariance(self):
        closes = [100.0 * math.exp(0.02 * math.sin(i / 7) + i * 0.0004) for i in range(300)]
        candles = _candles(closes, volumes=[1000 + 37 * i for i in range(300)])
        full = compute_features(candles, "5m")["features"]
        cut = compute_features(candles[:200], "5m")["features"]
        for name in full:
            self.assertEqual(cut[name], full[name][:200], f"feature {name} leaked future data")

    def test_daily_vwap_is_none(self):
        rows = _candles([100.0] * 30, tf="1d", step=86400)
        f = compute_features(rows, "1d")["features"]
        self.assertTrue(all(v is None for v in f["vwap_session"]))


class TestStrategies(unittest.TestCase):
    def test_library_has_nine_strategies(self):
        self.assertEqual(len(STRATEGY_LIBRARY), 9)
        for sid, meta in STRATEGY_LIBRARY.items():
            for key in ("name", "description", "version", "parameters", "entry_logic", "exit_logic"):
                self.assertIn(key, meta, f"{sid} missing {key}")

    def test_buy_hold_and_cash_weights(self):
        candles = _candles([100.0] * 10)
        self.assertEqual(generate_signals("buy_and_hold", candles), [1.0] * 10)
        self.assertEqual(generate_signals("cash", candles), [0.0] * 10)

    def test_ma_crossover_on_step_series(self):
        closes = [100.0] * 40 + [120.0] * 40 + [90.0] * 40
        w = generate_signals("ma_crossover", _candles(closes), params={"fast": 5, "slow": 10})
        self.assertEqual(w[0], 0.0)   # warm/nan → flat
        # During the up-transition fast>slow → long; once both windows sit
        # entirely in the flat 120 segment they are equal → flat again.
        # (Strict > is the documented convention; equality is not a trend.)
        self.assertEqual(w[44], 1.0)
        self.assertEqual(w[60], 0.0)
        self.assertTrue(all(x == 0.0 for x in w[95:]))    # settled in the 90 segment → flat

    def test_mean_reversion_state_machine(self):
        # V-shaped series: dip then recover → enter on low RSI, exit on recovery.
        closes = [100.0] * 30 + [100.0 - i for i in range(1, 16)] + [85.0 + i for i in range(1, 31)]
        candles = _candles(closes)
        feats = compute_features(candles, "5m")["features"]
        w = generate_signals("mean_reversion", candles, features=feats,
                             params={"period": 14, "entry": 30, "exit": 55})
        self.assertIn(1.0, w)  # entered at some point
        # once it exits after entry, weights go back to 0 (state machine sanity)
        first_one = w.index(1.0)
        self.assertTrue(any(x == 0.0 for x in w[first_one:]))

    def test_breakout_causal(self):
        closes = [100.0] * 30 + [110.0] * 5 + [90.0] * 30
        w = generate_signals("breakout", _candles(closes), params={"entry_n": 10, "exit_n": 5})
        self.assertEqual(w[5], 0.0)
        self.assertEqual(w[-1], 0.0)  # exited after drop below trailing low

    def test_param_validation(self):
        with self.assertRaises(ValueError):
            validate_strategy_params("ma_crossover", {"fast": 50, "slow": 10})
        with self.assertRaises(ValueError):
            validate_strategy_params("ma_crossover", {"bogus": 1})
        with self.assertRaises(ValueError):
            validate_strategy_params("nope", {})
        with self.assertRaises(ValueError):
            generate_signals("momentum", _candles([100.0] * 10), params={"lookback": 99999})


if __name__ == "__main__":
    unittest.main()
