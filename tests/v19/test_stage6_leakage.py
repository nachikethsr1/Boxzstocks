"""V1.9 Stage 6 — ML data-leakage audit (the critical stage).

Detectors here are demonstrated to FAIL when future information is
intentionally introduced (mutated-feature wrapper), not just to pass on
honest code. Synthetic fixtures only; no market-skill claims.
"""

import math
import unittest

import numpy as np

from research_engine.features import FEATURE_CATALOG, compute_features
from research_engine.ml_research import _fit_logistic, _fit_ridge, compare_models


def _rows(n=2400):
    out = []
    price = 100.0
    for i in range(n):
        price *= math.exp(0.0002 + 0.01 * math.sin(i / 50.0))
        out.append({"symbol": "T", "timeframe": "5m", "source": "simulated",
                    "quality": "simulated", "ts": 1700000000 + 300 * i,
                    "open": price * 0.999, "high": price * 1.002,
                    "low": price * 0.998, "close": price,
                    "volume": 1000.0 + (i % 89)})
    return out


def _prefix_invariant(payload_fn, rows, cut=400):
    """True iff features for bars < cut are identical when computed on the
    full series, on the prefix alone, and on a future-mutated series."""
    full = payload_fn(rows)
    pref = payload_fn(rows[:cut])
    mutated = [dict(r) for r in rows]
    for r in mutated[cut:]:
        for k in ("open", "high", "low", "close"):
            r[k] *= 4.0
    mut = payload_fn(mutated)
    return all(
        full["features"][name][:cut] == pref["features"][name] == mut["features"][name][:cut]
        for name in full["features"]
    )


def _leaky_payload(rows):
    """Deliberately leaky feature fn: sma_distance_20 replaced by a
    next-bar-return feature (future information)."""
    payload = compute_features(rows, "5m")
    closes = [r["close"] for r in rows]
    payload["features"]["sma_distance_20"] = [
        (closes[i + 1] / closes[i] - 1.0) if i + 1 < len(closes) else None
        for i in range(len(rows))
    ]
    return payload


class TestPrefixInvariance(unittest.TestCase):
    def test_honest_features_are_prefix_invariant(self):
        self.assertTrue(_prefix_invariant(lambda r: compute_features(r, "5m"), _rows()))

    def test_detector_catches_intentional_leakage(self):
        # The SAME detector must fail on the leaky variant — this is what
        # makes the honest-path pass meaningful.
        self.assertFalse(_prefix_invariant(_leaky_payload, _rows()))

    def test_intelligence_features_prefix_invariant(self):
        from intelligence.architecture.features import build_features

        rows = _rows(600)
        bars = {k: np.array([r[k] for r in rows], dtype=float)
                for k in ("open", "high", "low", "close", "volume")}
        full = build_features(bars)
        pref = build_features({k: v[:400] for k, v in bars.items()})
        self.assertTrue(np.array_equal(full[:400], pref))

    def test_decision_snapshots_prefix_invariant(self):
        from decision_engine.snapshots import FeatureSnapshotBuilder

        rows = _rows(500)
        full = compute_features(rows, "5m")
        pref = compute_features(rows[:300], "5m")
        b_full = FeatureSnapshotBuilder(rows, full, "5m")
        b_pref = FeatureSnapshotBuilder(rows[:300], pref, "5m")
        for i in (100, 200, 299):
            self.assertEqual(b_full.build(i)["values"], b_pref.build(i)["values"])


class TestSplitDisjointness(unittest.TestCase):
    def _overlap(self, n_windows, seq_len, max_horizon, purge):
        from intelligence.datasets.sequence_dataset import chronological_window_split

        tr, va, te = chronological_window_split(
            n_windows, seq_len=seq_len, max_horizon=max_horizon, purge=purge)

        def label_end(idx):
            return seq_len - 1 + int(idx) + max_horizon

        def input_start(idx):
            return int(idx)

        ov = []
        if len(va):
            ov.append(max(0, label_end(tr.max()) - input_start(va.min()) + 1))
        if len(te):
            ov.append(max(0, label_end(va.max()) - input_start(te.min()) + 1))
        return ov, (tr, va, te)

    def test_old_purge_would_overlap_63_bars(self):
        ov, _ = self._overlap(5000, 64, 60, purge=60)
        self.assertEqual(ov, [63, 63])  # documents the D7 defect magnitude

    def test_default_purge_is_disjoint(self):
        ov, (tr, va, te) = self._overlap(5000, 64, 60, purge=None)
        self.assertEqual(ov, [0, 0])
        self.assertGreater(len(tr), 0)
        self.assertGreater(len(va), 0)
        self.assertGreater(len(te), 0)
        # strict chronology, no shuffling possible
        for arr in (tr, va, te):
            self.assertTrue(np.all(np.diff(arr) == 1))

    def test_walk_forward_folds_disjoint(self):
        from intelligence.evaluation.walk_forward import (
            assert_fold_integrity, make_walk_forward_folds)

        specs = make_walk_forward_folds(20000, n_folds=3, seq_len=64, max_horizon=60)
        self.assertEqual(specs[0].purge, 123)
        for spec in specs:
            assert_fold_integrity(spec)
            # numeric bar-space disjointness at the default seq/horizon
            tr_end_bar = spec.train_range[1] - 1 + 63 + 60
            va_start_bar = spec.val_range[0]
            self.assertLess(tr_end_bar, va_start_bar)

    def test_sequence_dataset_windows_disjoint(self):
        from intelligence.datasets.fictional import generate_universe
        from intelligence.datasets.sequence_dataset import build_symbol_splits

        splits = build_symbol_splits(generate_universe(seed=3, n_bars=1500),
                                     seq_len=64, horizons=(5, 20, 60))
        for name in ("train", "val", "test"):
            self.assertTrue(len(splits[name]) > 0, name)
        for tr_ds, va_ds in zip(splits["train"], splits["val"]):
            # last train label bar < first val input bar
            self.assertLess(int(tr_ds.window_ends.max()) + 60,
                            int(va_ds.window_ends.min()) - 64 + 1)
        for va_ds, te_ds in zip(splits["val"], splits["test"]):
            self.assertLess(int(va_ds.window_ends.max()) + 60,
                            int(te_ds.window_ends.min()) - 64 + 1)


class TestCompareModelsGuards(unittest.TestCase):
    def setUp(self):
        self.rows = _rows()
        self.payload = compute_features(self.rows, "5m")

    def test_default_features_are_catalog_whitelist(self):
        res = compare_models(self.rows, self.payload, horizon=12)
        self.assertEqual(res["status"], "ok")
        for nm in res["feature_names"]:
            self.assertIn(nm, FEATURE_CATALOG)
        self.assertNotIn("log_return", res["feature_names"])
        self.assertNotIn("simple_return", res["feature_names"])

    def test_smuggled_label_columns_rejected_by_default(self):
        payload = {"features": dict(self.payload["features"])}
        payload["features"]["future_close"] = [r["close"] for r in self.rows]
        payload["features"]["y_regime"] = [0] * len(self.rows)
        payload["features"]["regime_label"] = [1] * len(self.rows)
        payload["features"]["dataset_synthetic_flag"] = [1] * len(self.rows)
        res = compare_models(self.rows, payload, horizon=12)
        for bad in ("future_close", "y_regime", "regime_label", "dataset_synthetic_flag"):
            self.assertNotIn(bad, res["feature_names"])

    def test_explicit_feature_names_are_callers_choice_but_filtered(self):
        # Explicit opt-in is documented caller responsibility; unknown names
        # are dropped rather than crashing or being invented.
        res = compare_models(self.rows, self.payload, horizon=12,
                             feature_names=["rsi_14", "does_not_exist"])
        self.assertEqual(res["feature_names"], ["rsi_14"])
        self.assertEqual(res["status"], "ok")

    def test_purge_covers_horizon_plus_lookback(self):
        res = compare_models(self.rows, self.payload, horizon=12)
        names = res["feature_names"]
        max_lb = max(FEATURE_CATALOG[n]["lookback"] for n in names
                     if isinstance(FEATURE_CATALOG[n]["lookback"], int))
        self.assertEqual(res["max_lookback_bars"], max_lb)
        self.assertEqual(res["purge_rows"], 12 + max_lb)
        self.assertGreaterEqual(res["purge_rows"], 62)  # momentum_50/vol_50 included

    def test_train_validation_test_chronological_in_bar_space(self):
        # Independent recomputation of the row space + disjointness check.
        res = compare_models(self.rows, self.payload, horizon=12)
        names = res["feature_names"]
        feats = self.payload["features"]
        close = [r["close"] for r in self.rows]
        keep = []
        for i in range(len(self.rows) - 12):
            if any(feats[nm][i] is None for nm in names):
                continue
            keep.append(i)
        n = len(keep)
        split1, split2 = int(0.6 * n), int(0.8 * n)
        purge = res["purge_rows"]
        tr_last = split1 - purge - 1
        va_first = split1 + purge
        va_last = split2 - purge - 1
        te_first = split2 + purge
        max_lb = res["max_lookback_bars"]
        # train label period must end before val feature window begins
        self.assertLess(keep[tr_last] + 12, keep[va_first] - max_lb)
        self.assertLess(keep[va_last] + 12, keep[te_first] - max_lb)
        self.assertEqual(res["split_counts"]["train"], tr_last + 1)
        self.assertEqual(res["split_counts"]["test"], n - te_first)

    def test_no_scaler_leakage_logistic_whitebox(self):
        rng = np.random.default_rng(11)
        Xtr = rng.standard_normal((300, 4)) * [1.0, 20.0, 0.05, 3.0]
        ytr = (rng.standard_normal(300) > 0).astype(float)
        w, b = _fit_logistic(Xtr, ytr, seed=7)
        mu, sd = Xtr.mean(axis=0), Xtr.std(axis=0)
        sd = np.where(sd > 0, sd, 1.0)
        Xs = (Xtr - mu) / sd
        rng2 = np.random.default_rng(7)
        w2 = rng2.standard_normal(4) * 0.01
        b2 = 0.0
        for _ in range(300):
            p = 1.0 / (1.0 + np.exp(-np.clip(Xs @ w2 + b2, -30, 30)))
            g = p - ytr
            w2 -= 0.1 * (Xs.T @ g / len(ytr) + 1e-3 * w2)
            b2 -= 0.1 * g.mean()
        self.assertTrue(np.allclose(w, w2, atol=1e-12))
        self.assertAlmostEqual(b, b2, places=12)

    def test_ridge_uses_supplied_train_standardisation(self):
        rng = np.random.default_rng(5)
        X = rng.standard_normal((200, 3))
        y = X @ np.array([1.0, -2.0, 0.5]) + 0.1 * rng.standard_normal(200)
        w, b = _fit_ridge(X, y, lam=1.0)
        xm, ym = X.mean(axis=0), y.mean()
        Xc = X - xm
        w_exp = np.linalg.solve(Xc.T @ Xc + np.eye(3), Xc.T @ (y - ym))
        self.assertTrue(np.allclose(w, w_exp, atol=1e-12))
        self.assertAlmostEqual(b, float(ym - xm @ w_exp), places=12)


class TestSyntheticLabelsNotFeatures(unittest.TestCase):
    def test_catalog_has_no_label_columns(self):
        labelish = {"regime", "regime_label", "y_regime", "label", "target",
                    "synthetic_flag", "dataset_id", "scenario_id"}
        self.assertFalse(set(FEATURE_CATALOG) & labelish)

    def test_compute_features_output_keys_exactly_catalog(self):
        payload = compute_features(_rows(300), "5m")
        self.assertEqual(set(payload["features"]), set(FEATURE_CATALOG))

    def test_dataset_b_regimes_not_consumed_by_ml_code(self):
        # Structural guard: the ML/feature modules must not read the
        # prepared Dataset B regime-label file as inputs.
        import pathlib

        for mod in ("research_engine/features.py", "research_engine/ml_research.py",
                    "intelligence/architecture/features.py",
                    "intelligence/datasets/sequence_dataset.py"):
            text = pathlib.Path(mod).read_text(encoding="utf-8")
            self.assertNotIn("regimes_b", text, mod)
            self.assertNotIn("regimes_prepared", text, mod)


if __name__ == "__main__":
    unittest.main()
