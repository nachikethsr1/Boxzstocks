"""Synthetic dataset generation: determinism, validity, labels, files."""

import os
import tempfile
import unittest

from data_generation.assets import load_catalog
from data_generation.generator import generate_asset_dataset, read_dataset_csv
from data_generation.manifest import dataset_hash
from data_generation.validation import validate_dataset

ASSET_IDS = ["SYNTH_NVDA", "SYNTH_AMD", "SYNTH_AAPL", "SYNTH_MSFT", "SYNTH_SENSEX"]


class TestGeneration(unittest.TestCase):
    def test_same_seed_identical_output(self):
        a = generate_asset_dataset("SYNTH_NVDA", n_sessions=8, write_files=False)
        b = generate_asset_dataset("SYNTH_NVDA", n_sessions=8, write_files=False)
        self.assertEqual(a["candles"], b["candles"])
        self.assertEqual(a["manifest"]["dataset_hash"], b["manifest"]["dataset_hash"])

    def test_different_seed_different_data(self):
        a = generate_asset_dataset("SYNTH_NVDA", n_sessions=8, write_files=False)
        b = generate_asset_dataset("SYNTH_NVDA", n_sessions=8, seed_override=999, write_files=False)
        self.assertNotEqual(a["manifest"]["dataset_hash"], b["manifest"]["dataset_hash"])
        self.assertNotEqual(a["candles"][10]["close"], b["candles"][10]["close"])

    def test_all_assets_separate_datasets(self):
        hashes = {}
        for aid in ASSET_IDS:
            res = generate_asset_dataset(aid, n_sessions=6, write_files=False)
            hashes[aid] = res["manifest"]["dataset_hash"]
            self.assertEqual(res["manifest"]["candle_count"], 6 * 78)
            self.assertTrue(res["validation"]["valid"], res["validation"])
        self.assertEqual(len(set(hashes.values())), 5)

    def test_ohlcv_invariants_and_ordering(self):
        candles = generate_asset_dataset("SYNTH_SENSEX", n_sessions=10, write_files=False)["candles"]
        for c in candles:
            self.assertGreater(c["open"], 0)
            self.assertGreaterEqual(c["high"], c["open"])
            self.assertGreaterEqual(c["high"], c["close"])
            self.assertLessEqual(c["low"], c["open"])
            self.assertLessEqual(c["low"], c["close"])
            self.assertGreater(c["low"], 0)
            self.assertGreaterEqual(c["volume"], 0)
        stamps = [c["ts"] for c in candles]
        self.assertEqual(stamps, sorted(stamps))
        self.assertEqual(len(set(stamps)), len(stamps))

    def test_synthetic_labels_preserved(self):
        candles = generate_asset_dataset("SYNTH_AAPL", n_sessions=4, write_files=False)["candles"]
        for c in candles:
            self.assertEqual(c["source"], "simulated")
            self.assertEqual(c["quality"], "simulated")
            self.assertEqual(c["timeframe"], "5m")

    def test_hash_reproducible_from_candles(self):
        res = generate_asset_dataset("SYNTH_MSFT", n_sessions=5, write_files=False)
        self.assertEqual(dataset_hash(res["candles"]), res["manifest"]["dataset_hash"])

    def test_validator_catches_corruption(self):
        res = generate_asset_dataset("SYNTH_NVDA", n_sessions=4, write_files=False)
        bad = [dict(c) for c in res["candles"]]
        bad[3]["high"] = bad[3]["low"] - 1.0
        report = validate_dataset(bad)
        self.assertFalse(report["valid"])
        self.assertGreaterEqual(report["invalid_rows"], 1)

    def test_files_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = generate_asset_dataset("SYNTH_AMD", n_sessions=5, root=tmp)
            asset_dir = os.path.join(tmp, "SYNTH_AMD")
            for name in ("asset.json", "candles_5m.csv", "manifest.json"):
                self.assertTrue(os.path.isfile(os.path.join(asset_dir, name)), name)
            reread = read_dataset_csv("SYNTH_AMD", root=tmp)
            self.assertEqual(reread, res["candles"])


class TestCatalog(unittest.TestCase):
    def test_catalog_shape(self):
        catalog = load_catalog()
        self.assertEqual(catalog["schema_version"], "1.0")
        ids = [a["asset_id"] for a in catalog["assets"]]
        self.assertEqual(ids, ASSET_IDS)
        for a in catalog["assets"]:
            self.assertIn(a["asset_type"], ("equity", "market_index"))
            self.assertEqual(a["data_origin"], "synthetic")
        sensex = [a for a in catalog["assets"] if a["asset_id"] == "SYNTH_SENSEX"][0]
        self.assertEqual(sensex["asset_type"], "market_index")
        self.assertEqual(sensex["currency"], "INR")


if __name__ == "__main__":
    unittest.main()
