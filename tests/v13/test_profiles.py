"""Asset Intelligence profiles: calculation correctness, cache, invalidation."""

import json
import os
import tempfile
import unittest

import numpy as np

from asset_intelligence.profile_manager.manager import ProfileManager
from data_generation.generator import generate_asset_dataset, read_dataset_csv, read_manifest


class TestProfiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.synthetic_root = os.path.join(root, "synthetic")
        self.profiles_root = os.path.join(root, "profiles")
        self.db = os.path.join(root, "market.db")
        self.manager = ProfileManager(
            profiles_root=self.profiles_root, synthetic_root=self.synthetic_root, db_path=self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def _generate(self, asset_id, seed_override=None):
        return generate_asset_dataset(
            asset_id, n_sessions=30, seed_override=seed_override, root=self.synthetic_root)

    def test_all_assets_receive_profiles(self):
        for aid in ("SYNTH_NVDA", "SYNTH_AAPL", "SYNTH_SENSEX"):
            self._generate(aid)
            res = self.manager.ensure_profile(aid)
            self.assertFalse(res["cached"])
            for doc in ("profile", "statistics", "patterns", "research", "limitations"):
                path = os.path.join(self.profiles_root, aid, f"{doc}.json")
                self.assertTrue(os.path.isfile(path), path)
                with open(path, encoding="utf-8") as fh:
                    json.load(fh)  # valid JSON

    def test_profile_schema_and_statistics_match_dataset(self):
        self._generate("SYNTH_NVDA")
        self.manager.ensure_profile("SYNTH_NVDA")
        profile = self.manager.load_document("SYNTH_NVDA", "profile")
        self.assertEqual(profile["schema_version"], "1.0")
        self.assertEqual(profile["profile_id"], "SYNTH_NVDA")
        self.assertEqual(profile["identity"]["symbol"], "NVDA")
        self.assertEqual(profile["provenance"]["data_origin"], "synthetic")
        self.assertEqual(profile["profile_metadata"]["status"], "complete")
        manifest = read_manifest("SYNTH_NVDA", root=self.synthetic_root)
        self.assertEqual(profile["provenance"]["dataset_hash"], manifest["dataset_hash"])
        self.assertEqual(profile["historical_range"]["candle_count"], 30 * 78)

        stats = self.manager.load_document("SYNTH_NVDA", "statistics")
        candles = read_dataset_csv("SYNTH_NVDA", root=self.synthetic_root)
        closes = np.array([c["close"] for c in candles])
        expected_mean = float(np.diff(np.log(closes)).mean())
        s5 = stats["timeframes"]["5m"]
        self.assertEqual(s5["sample_count"], len(candles))
        self.assertAlmostEqual(s5["mean_return"], expected_mean, places=10)
        self.assertAlmostEqual(s5["return_std"], float(np.diff(np.log(closes)).std()), places=10)
        self.assertIn("1d", stats["timeframes"])
        self.assertGreater(stats["timeframes"]["1d"]["sample_count"], 0)

    def test_patterns_evaluated_out_of_sample(self):
        self._generate("SYNTH_MSFT")
        self.manager.ensure_profile("SYNTH_MSFT")
        patterns = self.manager.load_document("SYNTH_MSFT", "patterns")["patterns"]
        self.assertGreaterEqual(len(patterns), 5)
        for p in patterns:
            self.assertTrue(p["evaluation"]["out_of_sample_tested"])
            self.assertIn(p["status"], ("research_candidate", "insufficient_evidence"))
            self.assertGreaterEqual(p["observations"]["holdout_occurrences"], 0)

    def test_cache_and_invalidation(self):
        self._generate("SYNTH_NVDA")
        first = self.manager.ensure_profile("SYNTH_NVDA")
        self.assertEqual(first["status"]["profile_version"], 1)
        second = self.manager.ensure_profile("SYNTH_NVDA")
        self.assertTrue(second["cached"], "unchanged dataset hash must reuse the cached profile")
        self.assertEqual(second["status"]["profile_version"], 1)

        # Regenerate with a different seed -> hash changes -> rebuild + version bump + archive.
        self._generate("SYNTH_NVDA", seed_override=777)
        third = self.manager.ensure_profile("SYNTH_NVDA")
        self.assertFalse(third["cached"])
        self.assertEqual(third["status"]["profile_version"], 2)
        archive = os.path.join(self.profiles_root, "SYNTH_NVDA", "versions", "v1.json")
        self.assertTrue(os.path.isfile(archive))
        with open(archive, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["profile_metadata"]["profile_version"], 1)

    def test_force_rebuild(self):
        self._generate("SYNTH_AMD")
        self.manager.ensure_profile("SYNTH_AMD")
        res = self.manager.ensure_profile("SYNTH_AMD", force=True)
        self.assertFalse(res["cached"])
        self.assertEqual(res["status"]["profile_version"], 2)

    def test_profiles_reloadable(self):
        self._generate("SYNTH_NVDA")
        self.manager.ensure_profile("SYNTH_NVDA")
        reloaded = ProfileManager(
            profiles_root=self.profiles_root, synthetic_root=self.synthetic_root, db_path=self.db)
        status = reloaded.profile_status("SYNTH_NVDA")
        self.assertTrue(status["cached"])
        self.assertEqual(status["profile_version"], 1)
        assets = reloaded.list_assets()
        self.assertEqual(len(assets), 5)
        nvda = [a for a in assets if a["asset_id"] == "SYNTH_NVDA"][0]
        self.assertTrue(nvda["profile_exists"])


if __name__ == "__main__":
    unittest.main()
