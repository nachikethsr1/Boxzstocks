"""Held-out evaluation of a checkpoint on the fictional *test* split.

Reports directional accuracy per horizon, return MAE, regime/signal
accuracy and a simple confidence calibration error (ECE over confidence
deciles) for the signal head. Every number describes performance on
deterministic fictional synthetic data only — it is not evidence about
real markets and must not be presented as such.
"""

from __future__ import annotations

import argparse
import json

import numpy as np
import torch
from torch.utils.data import ConcatDataset, DataLoader

from intelligence.architecture.model import ModelConfig
from intelligence.datasets.fictional import generate_universe
from intelligence.datasets.sequence_dataset import build_symbol_splits
from intelligence.training.train import load_checkpoint


def _expected_calibration_error(confidences: np.ndarray, correct: np.ndarray, bins: int = 10) -> float:
    ece = 0.0
    edges = np.linspace(0.0, 1.0, bins + 1)
    for i in range(bins):
        mask = (confidences >= edges[i]) & (confidences < edges[i + 1] if i < bins - 1 else confidences <= edges[i + 1])
        if mask.sum() == 0:
            continue
        ece += (mask.sum() / len(confidences)) * abs(float(correct[mask].mean()) - float(confidences[mask].mean()))
    return float(ece)


def evaluate_model(model, test_datasets, batch_size: int = 256, device=None) -> dict:
    config: ModelConfig = model.config
    device = device or torch.device("cpu")
    loader = DataLoader(ConcatDataset(test_datasets), batch_size=batch_size, shuffle=False)
    model.to(device)
    model.eval()

    returns_true, returns_pred = [], []
    regime_true, regime_pred = [], []
    signal_true, signal_pred, signal_conf = [], [], []
    with torch.no_grad():
        for batch in loader:
            out = model(batch["x"].to(device))
            returns_true.append(batch["y_returns"].numpy())
            returns_pred.append(out["expected_returns"].cpu().numpy())
            regime_true.append(batch["y_regime"].numpy())
            regime_pred.append(out["regime_logits"].argmax(dim=-1).cpu().numpy())
            probs = torch.softmax(out["signal_logits"], dim=-1).cpu()
            conf, pred = probs.max(dim=-1)
            signal_true.append(batch["y_signal"].numpy())
            signal_pred.append(pred.numpy())
            signal_conf.append(conf.numpy())

    y = np.concatenate(returns_true)
    mu = np.concatenate(returns_pred)
    n_horizons = y.shape[1]
    directional = {
        str(h): float(np.mean(np.sign(mu[:, i]) == np.sign(y[:, i])))
        for i, h in enumerate(config.horizons)
    }
    mae = {str(h): float(np.mean(np.abs(mu[:, i] - y[:, i]))) for i, h in enumerate(config.horizons)}
    rmse = {str(h): float(np.sqrt(np.mean((mu[:, i] - y[:, i]) ** 2))) for i, h in enumerate(config.horizons)}
    bias = {str(h): float(np.mean(mu[:, i] - y[:, i])) for i, h in enumerate(config.horizons)}
    # Naive reference: predict zero return -> MAE equals mean |y|.
    naive_mae = {str(h): float(np.mean(np.abs(y[:, i]))) for i, h in enumerate(config.horizons)}

    sig_true = np.concatenate(signal_true)
    sig_pred = np.concatenate(signal_pred)
    sig_conf = np.concatenate(signal_conf)
    signal_correct = (sig_true == sig_pred).astype(np.float64)

    return {
        "n_test_windows": int(len(y)),
        "directional_accuracy_by_horizon": directional,
        "return_mae_by_horizon": mae,
        "return_rmse_by_horizon": rmse,
        "return_bias_by_horizon": bias,
        "naive_zero_return_mae_by_horizon": naive_mae,
        "regime_accuracy": float(np.mean(np.concatenate(regime_true) == np.concatenate(regime_pred))),
        "signal_accuracy": float(np.mean(signal_correct)),
        "signal_confidence_ece": _expected_calibration_error(sig_conf, signal_correct),
        "positive_return_rate_by_horizon": {
            str(h): float(np.mean(y[:, i] > 0)) for i, h in enumerate(config.horizons)
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate checkpoint on fictional test split")
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--n-bars", type=int, default=2000)
    args = parser.parse_args()

    model, payload = load_checkpoint(args.checkpoint)
    bars_by_symbol = generate_universe(seed=args.seed, n_bars=args.n_bars)
    splits = build_symbol_splits(
        bars_by_symbol, seq_len=model.config.seq_len, horizons=model.config.horizons
    )
    metrics = evaluate_model(model, splits["test"])
    summary = {
        **metrics,
        "parameters": payload.get("parameters"),
        "trained_on": payload.get("meta", {}).get("trained_on"),
        "disclaimer": (
            "Measured on deterministic fictional synthetic data only; "
            "not indicative of real-market performance."
        ),
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
