"""Dataset/split tests: chronological order, purge gaps, target sanity."""

import unittest

import numpy as np

from intelligence.datasets.fictional import FictionalMarketGenerator, generate_universe
from intelligence.datasets.sequence_dataset import (
    build_symbol_splits,
    chronological_window_split,
)


class TestFictionalGenerator(unittest.TestCase):
    def test_deterministic_given_seed(self):
        a = FictionalMarketGenerator(seed=11).generate_bars("ACME", 100)
        b = FictionalMarketGenerator(seed=11).generate_bars("ACME", 100)
        for key in a:
            self.assertTrue(np.array_equal(a[key], b[key]), key)
        c = FictionalMarketGenerator(seed=12).generate_bars("ACME", 100)
        self.assertFalse(np.allclose(a["close"], c["close"]))

    def test_bars_internally_consistent(self):
        bars = FictionalMarketGenerator(seed=2).generate_bars("ZETA", 500)
        self.assertTrue(np.all(bars["high"] >= np.maximum(bars["open"], bars["close"]) - 1e-9))
        self.assertTrue(np.all(bars["low"] <= np.minimum(bars["open"], bars["close"]) + 1e-9))
        self.assertTrue(np.all(bars["close"] > 0))
        self.assertTrue(np.all(bars["volume"] > 0))


class TestChronologicalSplit(unittest.TestCase):
    def test_split_order_and_purge(self):
        train, val, test = chronological_window_split(1000, seq_len=64, max_horizon=60)
        self.assertLess(train.max(), val.min())
        self.assertLess(val.max(), test.min())
        # Purge gap of at least max_horizon window positions between splits.
        self.assertGreaterEqual(val.min() - train.max(), 60)
        self.assertGreaterEqual(test.min() - val.max(), 60)
        for arr in (train, val, test):
            self.assertTrue(np.all(np.diff(arr) == 1))

    def test_no_overlap_ever(self):
        for n in (200, 500, 2000):
            train, val, test = chronological_window_split(n, seq_len=32, max_horizon=20)
            sets = [set(a.tolist()) for a in (train, val, test)]
            self.assertFalse(sets[0] & sets[1])
            self.assertFalse(sets[1] & sets[2])
            self.assertFalse(sets[0] & sets[2])


class TestSequenceDataset(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 2000 bars -> ~1877 windows/symbol: enough for 70/15/15 with 60-bar purges.
        cls.splits = build_symbol_splits(
            generate_universe(seed=7, n_bars=2000), seq_len=64, horizons=(5, 20, 60)
        )

    def test_all_splits_nonempty(self):
        for name in ("train", "val", "test"):
            total = sum(len(ds) for ds in self.splits[name])
            self.assertGreater(total, 0, name)

    def test_windows_before_splits_are_chronological(self):
        # Every val window ends after every train window ends (per symbol).
        for train_ds, val_ds in zip(self.splits["train"], self.splits["val"]):
            self.assertLess(int(train_ds.window_ends.max()), int(val_ds.window_ends.min()))
            # Targets use bars up to max_horizon ahead; input window itself is causal.
            sample = train_ds[0]
            self.assertEqual(sample["x"].shape[0], 64)  # (seq_len, features)
            self.assertEqual(sample["y_returns"].shape[0], 3)
            break

    def test_targets_finite(self):
        ds = self.splits["test"][0]
        for i in (0, len(ds) // 2, len(ds) - 1):
            item = ds[i]
            self.assertTrue(bool(np.all(np.isfinite(item["y_returns"].numpy()))))
            self.assertGreaterEqual(float(item["y_volatility"]), 0.0)
            self.assertIn(int(item["y_regime"]), range(5))  # V1.2 adds LOW_VOLATILITY
            self.assertIn(int(item["y_signal"]), range(3))


if __name__ == "__main__":
    unittest.main()
