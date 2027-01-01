"""Model architecture tests: parameter budget, head shapes, determinism."""

import unittest

import torch

from intelligence.architecture.model import (
    DEFAULT_CONFIG,
    REGIME_CLASSES,
    SIGNAL_CLASSES,
    StockMindTransformer,
    build_default_model,
    count_parameters,
    decode_prediction_vector,
    prediction_vector_size,
    PredictionVectorWrapper,
)
from intelligence.datasets.fictional import generate_universe
from intelligence.architecture.features import FEATURE_DIM, build_features
from intelligence.inference.predict import TorchPredictor, prediction_from_outputs


class TestModelArchitecture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.manual_seed(0)
        cls.model = build_default_model()
        cls.model.eval()

    def test_parameter_count_is_approximately_10m(self):
        n = count_parameters(self.model)
        self.assertGreater(n, 9_000_000, f"expected ~10M params, got {n}")
        self.assertLess(n, 12_000_000, f"expected ~10M params, got {n}")

    def test_forward_shapes(self):
        cfg = DEFAULT_CONFIG
        x = torch.randn(3, cfg.seq_len, cfg.input_dim)
        with torch.no_grad():
            out = self.model(x)
        self.assertEqual(out["expected_returns"].shape, (3, cfg.num_horizons))
        self.assertEqual(out["log_variance"].shape, (3, cfg.num_horizons))
        self.assertEqual(out["volatility"].shape, (3,))
        self.assertEqual(out["regime_logits"].shape, (3, len(REGIME_CLASSES)))
        self.assertEqual(out["signal_logits"].shape, (3, len(SIGNAL_CLASSES)))
        self.assertTrue(torch.all(out["volatility"] >= 0))
        self.assertTrue(torch.all(out["log_variance"] >= -20.0))
        self.assertTrue(torch.all(out["log_variance"] <= 5.0))

    def test_deterministic_in_eval(self):
        x = torch.randn(2, DEFAULT_CONFIG.seq_len, DEFAULT_CONFIG.input_dim)
        with torch.no_grad():
            a = self.model(x)["expected_returns"]
            b = self.model(x)["expected_returns"]
        self.assertTrue(torch.allclose(a, b))

    def test_wrong_sequence_length_rejected(self):
        x = torch.randn(1, 10, DEFAULT_CONFIG.input_dim)
        with self.assertRaises(ValueError):
            self.model(x)

    def test_prediction_vector_round_trip(self):
        cfg = DEFAULT_CONFIG
        wrapper = PredictionVectorWrapper(self.model)
        x = torch.randn(2, cfg.seq_len, cfg.input_dim)
        with torch.no_grad():
            vector = wrapper(x)
            direct = self.model(x)
        self.assertEqual(vector.shape[1], prediction_vector_size(cfg.num_horizons))
        decoded = decode_prediction_vector(vector, cfg)
        self.assertTrue(torch.allclose(decoded["expected_returns"], direct["expected_returns"]))
        self.assertTrue(torch.allclose(decoded["volatility"], direct["volatility"]))
        self.assertTrue(torch.allclose(decoded["log_variance"], direct["log_variance"]))

    def test_prediction_record_ranges(self):
        bars = generate_universe(seed=3, n_bars=300)["ACME"]
        predictor = TorchPredictor(self.model)
        record = predictor.predict("ACME", bars)
        self.assertIn(record["regime"], REGIME_CLASSES)
        self.assertIn(record["signal"], SIGNAL_CLASSES)
        self.assertGreaterEqual(record["confidence"], 0.0)
        self.assertLessEqual(record["confidence"], 1.0)
        self.assertGreaterEqual(record["uncertainty"], 0.0)
        self.assertLessEqual(record["uncertainty"], 1.0)
        self.assertAlmostEqual(sum(record["signal_probabilities"]), 1.0, places=5)

    def test_prediction_from_outputs_direct(self):
        cfg = DEFAULT_CONFIG
        out = self.model(torch.randn(1, cfg.seq_len, cfg.input_dim))
        record = prediction_from_outputs(out, cfg)
        self.assertEqual(len(record["expected_returns"]), cfg.num_horizons)


class TestFeatures(unittest.TestCase):
    def test_feature_shape_and_finiteness(self):
        bars = generate_universe(seed=1, n_bars=200)["HELX"]
        feats = build_features(bars)
        self.assertEqual(feats.shape, (200, FEATURE_DIM))
        self.assertTrue(torch.isfinite(torch.from_numpy(feats)).all())

    def test_causal_no_lookahead(self):
        # Perturbing bar t+1 onward must not change features at bar t..t (prefix invariant
        # for features computed from data up to each index): recompute on a truncated
        # series and compare the shared prefix.
        bars = generate_universe(seed=5, n_bars=300)["PINE"]
        full = build_features(bars)
        truncated = {k: v[:150] for k, v in bars.items()}
        head = build_features(truncated)
        # Rolling features at the boundary use windows; interior rows must match exactly.
        import numpy as np

        self.assertTrue(np.allclose(full[:140], head[:140], atol=1e-6))


if __name__ == "__main__":
    unittest.main()
