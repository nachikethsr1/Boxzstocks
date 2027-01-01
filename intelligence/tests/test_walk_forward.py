"""Walk-forward integrity + reproducible experiment tests.

Leakage checks are structural: fold specs must be chronological with
purge gaps, test segments disjoint, and a tiny end-to-end experiment run
twice must reproduce identical aggregate metrics.
"""

import unittest

import numpy as np

from intelligence.evaluation.reports import validate_report
from intelligence.evaluation.run_experiment import run_experiment, small_config
from intelligence.evaluation.walk_forward import (
    assert_fold_integrity,
    make_walk_forward_folds,
)


class TestFoldIntegrity(unittest.TestCase):
    def test_chronology_and_purge(self):
        folds = make_walk_forward_folds(2000, n_folds=3, purge=60)
        for spec in folds:
            assert_fold_integrity(spec)  # raises if violated
            (tr_s, tr_e), (va_s, va_e), (te_s, te_e) = spec.train_range, spec.val_range, spec.test_range
            self.assertEqual(tr_s, 0)
            self.assertLess(tr_e, va_s)
            self.assertLess(va_e, te_s)
            self.assertGreaterEqual(va_s - tr_e, 60)
            self.assertGreaterEqual(te_s - va_e, 60)

    def test_expanding_train_and_disjoint_tests(self):
        folds = make_walk_forward_folds(2000, n_folds=3, purge=60)
        train_ends = [f.train_range[1] for f in folds]
        self.assertEqual(train_ends, sorted(train_ends))
        self.assertLess(train_ends[0], train_ends[-1])
        tests = [(f.test_range[0], f.test_range[1]) for f in folds]
        for i in range(len(tests)):
            for j in range(i + 1, len(tests)):
                self.assertTrue(tests[i][1] <= tests[j][0] or tests[j][1] <= tests[i][0])
        # Last test fold ends exactly at the final window.
        self.assertEqual(tests[-1][1], 2000)

    def test_too_small_dataset_raises(self):
        with self.assertRaises(ValueError):
            make_walk_forward_folds(300, n_folds=3, purge=60, min_train_windows=1000)

    def test_assert_fold_integrity_catches_leakage(self):
        from intelligence.evaluation.walk_forward import FoldSpec

        bad = FoldSpec(fold=0, train_range=(0, 500), val_range=(550, 700),
                       test_range=(720, 900), purge=60)  # gaps 50 and 20 < 60
        with self.assertRaises(AssertionError):
            assert_fold_integrity(bad)


class TestReproducibleExperiment(unittest.TestCase):
    def test_tiny_experiment_reproduces_and_validates(self):
        cfg = small_config()
        report1, _, _ = run_experiment(
            seed=11, epochs=1, n_folds=2, n_bars=600, config=cfg,
            device=None,
        )
        report2, _, _ = run_experiment(
            seed=11, epochs=1, n_folds=2, n_bars=600, config=cfg,
            device=None,
        )
        self.assertEqual(validate_report(report1), [])
        agg1 = report1["walk_forward"]["aggregate"]
        agg2 = report2["walk_forward"]["aggregate"]
        for model_name in agg1:
            for key in ("mae", "rmse", "directional_accuracy"):
                v1 = agg1[model_name]["overall"][key]["mean"]
                v2 = agg2[model_name]["overall"][key]["mean"]
                self.assertAlmostEqual(v1, v2, places=6, msg=f"{model_name}.{key}")
        # All four competitors must be present and finite — no model is
        # presumed better; the test only checks the machinery + honesty.
        for model_name in ("transformer", "persistence", "moving_average", "linear_regression"):
            self.assertIn(model_name, agg1)
            self.assertTrue(np.isfinite(agg1[model_name]["overall"]["mae"]["mean"]))


if __name__ == "__main__":
    unittest.main()
