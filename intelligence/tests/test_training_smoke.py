"""Training smoke test: losses finite, checkpoint round-trips.

This proves the pipeline mechanics only. It makes no performance claim:
one epoch on a small fictional subset.
"""

import math
import os
import tempfile
import unittest

import torch
from torch.utils.data import ConcatDataset

from intelligence.architecture.model import ModelConfig, StockMindTransformer, count_parameters
from intelligence.datasets.fictional import generate_universe
from intelligence.datasets.sequence_dataset import build_symbol_splits
from intelligence.training.train import load_checkpoint, save_checkpoint, train_model


def _small_config() -> ModelConfig:
    # Smaller sibling of the default config so the smoke test stays fast;
    # architecture (heads, fusion) is identical.
    return ModelConfig(
        input_dim=12, d_model=128, nhead=4, num_layers=2,
        dim_feedforward=384, seq_len=32, horizons=(5, 20, 60), dropout=0.0,
    )


class TestTrainingSmoke(unittest.TestCase):
    def test_one_epoch_finite_losses_and_checkpoint(self):
        cfg = _small_config()
        bars = generate_universe(seed=21, symbols=("ACME", "NOVQ"), n_bars=700)
        splits = build_symbol_splits(bars, seq_len=cfg.seq_len, horizons=cfg.horizons)
        model = StockMindTransformer(cfg)
        history = train_model(
            model,
            ConcatDataset(splits["train"]),
            ConcatDataset(splits["val"]),
            epochs=1,
            batch_size=32,
            seed=21,
            device=torch.device("cpu"),
        )
        self.assertEqual(len(history), 1)
        for value in history[0].values():
            self.assertTrue(math.isfinite(value), f"non-finite metric {value}")

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "model.pt")
            save_checkpoint(model, path, {"trained_on": "test"}, {"history": history})
            loaded, payload = load_checkpoint(path)
            self.assertEqual(payload["parameters"], count_parameters(model))
            self.assertEqual(loaded.config.seq_len, cfg.seq_len)
            self.assertEqual(loaded.config.d_model, cfg.d_model)


if __name__ == "__main__":
    unittest.main()
