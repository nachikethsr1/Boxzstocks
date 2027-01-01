"""Intelligence MCP tools over a temp registry + real (tiny) checkpoint."""

import os
import tempfile
import unittest

import torch

from intelligence.architecture.model import ModelConfig, StockMindTransformer, count_parameters
from intelligence.registry import ModelRegistry
from intelligence.training.train import save_checkpoint
from mcp_server.intelligence_tools import IntelligenceTools


def _entry(checkpoint_rel: str, **kw):
    base = {
        "model_family": "stockmind-transformer",
        "parameters": 999,
        "dataset_id": "fictional-synthetic-v1-seed3-bars800",
        "dataset_hash": "deadbeef",
        "training_config": {"epochs": 1, "n_bars_per_symbol": 800},
        "seed": 3,
        "training_duration_s": 1.0,
        "validation_metrics": {"overall": {"mae": 0.05}},
        "test_metrics": {"overall": {"mae": 0.06, "directional_accuracy": 0.5}},
        "feature_schema_version": 1,
        "checkpoint_path": checkpoint_rel,
        "status": "registered",
    }
    base.update(kw)
    return base


class TestIntelligenceTools(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        # Registry lives at <root>/intelligence/registry/registry.json so
        # repo_root resolution finds <root>/intelligence/artifacts/test.pt
        reg_dir = os.path.join(root, "intelligence", "registry")
        os.makedirs(reg_dir)
        self.registry = ModelRegistry(os.path.join(reg_dir, "registry.json"))

        cfg = ModelConfig(
            input_dim=12, d_model=64, nhead=4, num_layers=1, dim_feedforward=128,
            seq_len=32, horizons=(5, 20, 60), dropout=0.0,
        )
        model = StockMindTransformer(cfg)
        ckpt_abs = os.path.join(root, "intelligence", "artifacts", "test.pt")
        os.makedirs(os.path.dirname(ckpt_abs))
        save_checkpoint(model, ckpt_abs, {"trained_on": "test"}, {})
        self.entry = self.registry.register(
            _entry("intelligence/artifacts/test.pt", parameters=count_parameters(model))
        )
        self.tools = IntelligenceTools(self.registry)

    def tearDown(self):
        self.tmp.cleanup()

    def test_model_info_and_compare(self):
        info = self.tools.get_model_info()
        self.assertEqual(info["model"]["model_id"], self.entry["model_id"])
        self.assertTrue(info["checkpoint_available"])
        self.assertEqual(info["available_versions"], [self.entry["model_id"]])
        compared = self.tools.compare_model_versions()
        self.assertEqual(compared["count"], 1)
        metrics = self.tools.get_evaluation_metrics()
        self.assertEqual(metrics["test_metrics"]["overall"]["mae"], 0.06)

    def test_prediction_report(self):
        report = self.tools.get_prediction_report(symbol="ACME")
        self.assertEqual(len(report["predictions"]), 1)
        pred = report["predictions"][0]
        self.assertEqual(pred["symbol"], "ACME")
        self.assertIn(pred["signal"], ("BUY", "SELL", "HOLD"))
        all_preds = self.tools.get_prediction_report()
        self.assertEqual(len(all_preds["predictions"]), 6)

    def test_uncertainty_and_regime_computed_path(self):
        unc = self.tools.get_uncertainty_report()
        self.assertIn("coverage_by_level", unc)
        self.assertIn("calibration_error", unc)
        regime = self.tools.get_regime_analysis()
        self.assertIn("confusion_matrix", regime)
        self.assertIn("per_class", regime)

    def test_stored_evaluation_path(self):
        stored_unc = {"calibration_error": 0.123, "marker": "stored"}
        stored_regime = {"macro_f1": 0.5, "marker": "stored"}
        self.registry.register(
            _entry(
                "intelligence/artifacts/test.pt",
                evaluation={"uncertainty": stored_unc, "regime": stored_regime},
            )
        )
        unc = self.tools.get_uncertainty_report()
        self.assertEqual(unc["calibration_error"], 0.123)
        self.assertIn("stored", unc["source"])

    def test_errors_are_structured(self):
        self.assertIn("error", self.tools.get_model_info("no-such-model"))
        self.assertIn("error", self.tools.compare_model_versions(["nope"]))
        self.assertIn("error", self.tools.get_prediction_report(symbol="NOPE"))


if __name__ == "__main__":
    unittest.main()
