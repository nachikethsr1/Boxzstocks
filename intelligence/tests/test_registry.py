"""Model registry persistence + legacy checkpoint compatibility tests."""

import os
import tempfile
import unittest

import torch

from intelligence.architecture.model import ModelConfig, StockMindTransformer, count_parameters
from intelligence.datasets.fictional import dataset_fingerprint, generate_universe
from intelligence.registry import ModelRegistry
from intelligence.training.train import load_checkpoint, save_checkpoint


def entry(**overrides):
    base = {
        "model_family": "stockmind-transformer",
        "parameters": 12345,
        "dataset_id": "fictional-synthetic-v1-seed42-bars1500",
        "dataset_hash": "abc123",
        "training_config": {"epochs": 2, "n_bars_per_symbol": 1500},
        "seed": 42,
        "training_duration_s": 12.5,
        "validation_metrics": {"overall": {"mae": 0.05, "directional_accuracy": 0.55}},
        "test_metrics": {"overall": {"mae": 0.06, "directional_accuracy": 0.52}},
        "feature_schema_version": 1,
        "checkpoint_path": "intelligence/artifacts/test.pt",
        "status": "registered",
    }
    base.update(overrides)
    return base


class TestRegistry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "registry.json")
        self.registry = ModelRegistry(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_register_assigns_versions_and_persists(self):
        r1 = self.registry.register(entry(), created_at="2027-01-01T00:00:00+00:00")
        r2 = self.registry.register(entry(seed=7))
        self.assertEqual(r1["model_version"], "1.0.0")
        self.assertEqual(r2["model_version"], "1.1.0")
        self.assertIn("stockmind-transformer-v1.0.0", r1["model_id"])
        reloaded = ModelRegistry(self.path)
        self.assertEqual(len(reloaded.list_models()), 2)
        self.assertEqual(reloaded.latest()["model_id"], r2["model_id"])
        self.assertEqual(reloaded.get(r1["model_version"])["seed"], 42)
        self.assertIsNone(reloaded.get("nope"))

    def test_required_fields_enforced(self):
        bad = entry()
        del bad["dataset_hash"]
        with self.assertRaises(ValueError):
            self.registry.register(bad)

    def test_compare_shape(self):
        self.registry.register(entry())
        self.registry.register(entry(seed=9, parameters=999))
        compared = self.registry.compare()
        self.assertEqual(compared["count"], 2)
        self.assertEqual(compared["models"][0]["test_overall"]["mae"], 0.06)
        subset = self.registry.compare(["1.1.0"])
        self.assertEqual(subset["count"], 1)
        with self.assertRaises(ValueError):
            self.registry.compare(["missing"])


class TestFingerprint(unittest.TestCase):
    def test_stable_and_seed_sensitive(self):
        a = dataset_fingerprint(generate_universe(seed=5, n_bars=100))
        b = dataset_fingerprint(generate_universe(seed=5, n_bars=100))
        c = dataset_fingerprint(generate_universe(seed=6, n_bars=100))
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertEqual(len(a), 64)


class TestLegacyCheckpoint(unittest.TestCase):
    def test_four_regime_checkpoint_loads(self):
        # Simulate a pre-V1.2 checkpoint: config without num_regimes, 4-class head.
        cfg4 = ModelConfig(
            input_dim=12, d_model=32, nhead=2, num_layers=1, dim_feedforward=64,
            seq_len=16, horizons=(5, 20, 60), dropout=0.0, num_regimes=4,
        )
        model = StockMindTransformer(cfg4)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "legacy.pt")
            legacy_cfg = {
                "input_dim": 12, "d_model": 32, "nhead": 2, "num_layers": 1,
                "dim_feedforward": 64, "seq_len": 16, "horizons": [5, 20, 60],
                "dropout": 0.0,
            }
            torch.save(
                {"state_dict": model.state_dict(), "config": legacy_cfg,
                 "parameters": count_parameters(model), "meta": {}, "metrics": {}},
                path,
            )
            loaded, payload = load_checkpoint(path)
            self.assertEqual(loaded.config.num_regimes, 4)
            self.assertEqual(count_parameters(loaded), payload["parameters"])

    def test_new_checkpoint_roundtrips_num_regimes(self):
        cfg = ModelConfig(
            input_dim=12, d_model=32, nhead=2, num_layers=1, dim_feedforward=64,
            seq_len=16, horizons=(5, 20, 60), dropout=0.0, num_regimes=5,
        )
        model = StockMindTransformer(cfg)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "new.pt")
            save_checkpoint(model, path, {"trained_on": "test"}, {})
            loaded, _ = load_checkpoint(path)
            self.assertEqual(loaded.config.num_regimes, 5)


if __name__ == "__main__":
    unittest.main()
