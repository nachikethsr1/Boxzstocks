"""Similarity + clustering: determinism, contributions, quality, edge cases."""

import unittest

import numpy as np

from cross_asset_intelligence.clustering import cluster_report, ward_clustering
from cross_asset_intelligence.similarity import (
    asset_feature_vector,
    neighbours,
    similarity_report,
    standardize,
)


def _stats(mean=0.001, std=0.01, skew=0.0, kurt=0.0, dd=-0.1, vol=1e6, autocorr=0.05):
    return {
        "sample_count": 1000,
        "mean_return": mean,
        "return_std": std,
        "return_skewness": skew,
        "return_kurtosis_excess": kurt,
        "max_drawdown": dd,
        "average_volume": vol,
        "momentum_statistics": {"autocorrelation_1lag": autocorr},
        "regime_distribution": {
            "TRENDING_UP": {"fraction": 0.2},
            "TRENDING_DOWN": {"fraction": 0.2},
            "MEAN_REVERTING": {"fraction": 0.3},
            "HIGH_VOLATILITY": {"fraction": 0.2},
            "LOW_VOLATILITY": {"fraction": 0.1},
        },
    }


def _feature_map():
    return {
        "AAA": asset_feature_vector(_stats(std=0.010, vol=1e6)),
        "BBB": asset_feature_vector(_stats(std=0.011, vol=1.1e6, skew=0.1)),
        "CCC": asset_feature_vector(_stats(std=0.030, vol=5e6, skew=1.2, kurt=4.0, dd=-0.5, autocorr=-0.3)),
        "DDD": asset_feature_vector(_stats(std=0.029, vol=4.5e6, skew=1.1, kurt=3.8, dd=-0.48, autocorr=-0.28)),
    }


class TestSimilarity(unittest.TestCase):
    def test_identical_assets_similarity_one(self):
        f = _stats()
        report = similarity_report({"AAA": asset_feature_vector(f), "BBB": asset_feature_vector(f)})
        # All features constant across the two identical assets -> dropped -> insufficient.
        # With a third distinct asset, the identical pair has distance 0.
        fmap = _feature_map()
        fmap["BBB"] = dict(fmap["AAA"])
        report = similarity_report(fmap)
        pair = [p for p in report["pairs"] if set(p["pair"]) == {"AAA", "BBB"}][0]
        self.assertEqual(pair["distance"], 0.0)
        self.assertEqual(pair["similarity"], 1.0)

    def test_ranking_and_contributions(self):
        fmap = _feature_map()
        result = neighbours(fmap, "AAA", k=3)
        self.assertEqual(result["status"], "ok")
        # BBB is the near-twin of AAA by construction.
        self.assertEqual(result["neighbours"][0]["asset_id"], "BBB")
        for n in result["neighbours"]:
            self.assertAlmostEqual(sum(n["feature_contributions"].values()), 1.0, places=9)

    def test_deterministic(self):
        a = similarity_report(_feature_map())
        b = similarity_report(_feature_map())
        self.assertEqual(a["pairs"], b["pairs"])

    def test_constant_feature_dropped_and_reported(self):
        std = standardize(_feature_map())
        self.assertIn("mean_return", std["dropped_constant_features"])  # same mean for all

    def test_insufficient_feature_vector(self):
        self.assertIsNone(asset_feature_vector({"sample_count": 10}))
        fmap = _feature_map()
        fmap["ZZZ"] = None
        report = similarity_report(fmap)
        self.assertIn("ZZZ", report["missing_assets"])
        solo = neighbours({"AAA": _feature_map()["AAA"]}, "AAA")
        self.assertEqual(solo["status"], "insufficient_data")


class TestClustering(unittest.TestCase):
    def test_deterministic_partition(self):
        fmap = _feature_map()
        r1 = cluster_report(fmap, k=2)
        r2 = cluster_report(fmap, k=2)
        self.assertEqual(r1["clusters"], r2["clusters"])
        self.assertEqual(r1["status"], "ok")
        members = sorted(m for c in r1["clusters"] for m in c["members"])
        self.assertEqual(members, ["AAA", "BBB", "CCC", "DDD"])
        # Constructed twins should land together.
        groups = [set(c["members"]) for c in r1["clusters"]]
        self.assertTrue(any({"AAA", "BBB"} <= g for g in groups))
        self.assertTrue(any({"CCC", "DDD"} <= g for g in groups))

    def test_silhouette_range(self):
        report = cluster_report(_feature_map(), k=2)
        sil = report["quality"]["mean_silhouette"]
        self.assertIsNotNone(sil)
        self.assertGreaterEqual(sil, -1.0)
        self.assertLessEqual(sil, 1.0)
        for v in report["quality"]["per_asset"].values():
            self.assertGreaterEqual(v, -1.0)
            self.assertLessEqual(v, 1.0)

    def test_k_too_large_insufficient(self):
        report = cluster_report(_feature_map(), k=9)
        self.assertEqual(report["status"], "insufficient_data")

    def test_single_cluster_silhouette_note(self):
        report = cluster_report(_feature_map(), k=1)
        self.assertIsNone(report["quality"]["mean_silhouette"])

    def test_ward_merges_count(self):
        # 4 assets -> 3 merges to a single cluster.
        from cross_asset_intelligence.similarity import standardize as std_fn
        std = std_fn(_feature_map())
        ward = ward_clustering(std["matrix"], std["assets"])
        self.assertEqual(len(ward["merges"]), 3)


if __name__ == "__main__":
    unittest.main()
