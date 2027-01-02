"""V1.9: the adversarial validation suite itself (historical_data.validation).

Runs every scenario once and asserts the full contract: 31 scenarios,
all passed, evidence-bearing, classified synthetic. Individual stage
behaviours are asserted with independent numbers in the sibling files.
"""

import unittest

from historical_data.validation import run_validation_suite, scenario_catalog

EXPECTED_IDS = {
    "S1.1", "S1.2", "S1.3", "S1.4", "S1.5", "S1.6",
    "S2.1", "S2.2", "S2.3", "S2.4",
    "S3.1", "S3.2", "S3.3", "S3.4",
    "S4.1", "S4.2", "S4.3", "S4.4",
    "S5.1", "S5.2", "S5.3", "S5.4",
    "S6.1", "S6.2", "S6.3", "S6.4", "S6.5",
    "S7.1", "S7.2",
    "S8.1", "S8.2",
}


class TestValidationSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = run_validation_suite()

    def test_catalog_matches_suite(self):
        self.assertEqual({c["id"] for c in scenario_catalog()}, EXPECTED_IDS)
        self.assertEqual({s["id"] for s in self.result["scenarios"]}, EXPECTED_IDS)

    def test_all_scenarios_pass(self):
        failed = [s["id"] for s in self.result["scenarios"] if s["status"] != "passed"]
        self.assertEqual(failed, [], f"failed scenarios: {failed}")
        self.assertEqual(self.result["summary"]["passed"], 31)
        self.assertEqual(self.result["summary"]["failed"], 0)

    def test_every_scenario_carries_evidence(self):
        for s in self.result["scenarios"]:
            self.assertTrue(s["expected"], s["id"])
            self.assertTrue(s["actual"], s["id"])
            self.assertIsInstance(s["evidence"], dict, s["id"])
            self.assertTrue(s["evidence"], f"{s['id']} must record numeric evidence")
            self.assertEqual(s["classification"], "synthetic_validation")

    def test_category_coverage(self):
        by_cat = self.result["summary"]["by_category"]
        for cat, n in (("raw_vs_adjusted", 6), ("corporate_actions_replay", 4),
                       ("missing_5m", 4), ("provider_conflicts", 4),
                       ("late_out_of_order", 4), ("leakage_audit", 5),
                       ("e2e_adversarial", 2), ("performance_reproducibility", 2)):
            self.assertEqual(by_cat[cat]["total"], n, cat)
            self.assertEqual(by_cat[cat]["failed"], 0, cat)

    def test_labelled_synthetic_never_real(self):
        self.assertEqual(self.result["classification"], "synthetic_validation")
        self.assertIn("SYNTHETIC", self.result["label"])


if __name__ == "__main__":
    unittest.main()
