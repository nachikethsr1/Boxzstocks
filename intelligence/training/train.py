"""Reproducible training pipeline.

Trains StockMindTransformer on *fictional synthetic* bars with a
chronological train/validation/test split (see datasets/sequence_dataset).
Loss = Gaussian negative log-likelihood for multi-horizon returns (learns
the uncertainty head) + regime and signal cross-entropy + volatility Huber.

Run:
  python -m intelligence.training.train [--epochs N] [--quick] [--seed S]
      [--n-bars N] [--out DIR]

The default (non-quick) run is still a smoke-scale experiment on generated
data; it exists to prove the pipeline end-to-end reproducibly, NOT to claim
market performance. Metrics are written next to the checkpoint.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import time

import numpy as np
import torch
import torch.nn.functional as F
from torch.utils.data import ConcatDataset, DataLoader, Dataset

from intelligence.architecture.model import (
    DEFAULT_CONFIG,
    ModelConfig,
    StockMindTransformer,
    count_parameters,
)
from intelligence.datasets.fictional import generate_universe
from intelligence.datasets.sequence_dataset import build_symbol_splits


def set_seed(seed: int) -> torch.Generator:
    np.random.seed(seed)
    torch.manual_seed(seed)
    return torch.Generator().manual_seed(seed)


def multi_task_loss(outputs: dict[str, torch.Tensor], batch: dict[str, torch.Tensor]) -> dict[str, torch.Tensor]:
    y_ret = batch["y_returns"]
    mu = outputs["expected_returns"]
    logvar = outputs["log_variance"].clamp(-20.0, 5.0)
    nll = 0.5 * (torch.exp(-logvar) * (y_ret - mu) ** 2 + logvar).mean()
    regime_ce = F.cross_entropy(outputs["regime_logits"], batch["y_regime"])
    signal_ce = F.cross_entropy(outputs["signal_logits"], batch["y_signal"])
    vol_loss = F.smooth_l1_loss(outputs["volatility"], batch["y_volatility"])
    total = nll + 0.5 * regime_ce + 0.5 * signal_ce + 5.0 * vol_loss
    return {
        "total": total,
        "returns_nll": nll.detach(),
        "regime_ce": regime_ce.detach(),
        "signal_ce": signal_ce.detach(),
        "volatility_huber": vol_loss.detach(),
    }


def _run_epoch(model, loader, device, optimizer=None):
    training = optimizer is not None
    model.train(training)
    totals: dict[str, float] = {}
    count = 0
    for batch in loader:
        batch = {k: v.to(device) for k, v in batch.items()}
        with torch.set_grad_enabled(training):
            outputs = model(batch["x"])
            losses = multi_task_loss(outputs, batch)
            if training:
                optimizer.zero_grad()
                losses["total"].backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                optimizer.step()
        for key, value in losses.items():
            totals[key] = totals.get(key, 0.0) + float(value) * len(batch["x"])
        count += len(batch["x"])
    return {k: v / max(count, 1) for k, v in totals.items()}


def train_model(
    model: StockMindTransformer,
    train_dataset: Dataset,
    val_dataset: Dataset,
    epochs: int = 3,
    lr: float = 3e-4,
    batch_size: int = 64,
    seed: int = 42,
    device: torch.device | None = None,
) -> list[dict[str, float]]:
    generator = set_seed(seed)
    device = device or torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device)
    train_loader = DataLoader(
        train_dataset, batch_size=batch_size, shuffle=True, generator=generator, num_workers=0
    )
    val_loader = DataLoader(val_dataset, batch_size=batch_size, shuffle=False, num_workers=0)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(epochs, 1))

    history: list[dict[str, float]] = []
    for epoch in range(epochs):
        train_losses = _run_epoch(model, train_loader, device, optimizer)
        scheduler.step()
        val_losses = _run_epoch(model, val_loader, device, None)
        row = {"epoch": float(epoch + 1)}
        row.update({f"train_{k}": v for k, v in train_losses.items()})
        row.update({f"val_{k}": v for k, v in val_losses.items()})
        history.append(row)
    return history


def run_training(
    seed: int = 42,
    epochs: int = 5,
    n_bars: int = 2000,
    config: ModelConfig = DEFAULT_CONFIG,
    device: torch.device | None = None,
) -> tuple[StockMindTransformer, dict, dict]:
    """Train on the fictional universe; return (model, history_metrics, meta)."""
    bars_by_symbol = generate_universe(seed=seed, n_bars=n_bars)
    splits = build_symbol_splits(bars_by_symbol, seq_len=config.seq_len, horizons=config.horizons)
    train_ds = ConcatDataset(splits["train"])
    val_ds = ConcatDataset(splits["val"])
    model = StockMindTransformer(config)
    started = time.perf_counter()
    history = train_model(model, train_ds, val_ds, epochs=epochs, seed=seed, device=device)
    elapsed = time.perf_counter() - started
    meta = {
        "seed": seed,
        "n_bars_per_symbol": n_bars,
        "train_windows": len(train_ds),
        "val_windows": len(val_ds),
        "test_windows": sum(len(ds) for ds in splits["test"]),
        "parameters": count_parameters(model),
        "training_seconds": elapsed,
        "trained_on": f"fictional-synthetic-v1 (seed {seed})",
    }
    return model, {"history": history}, meta


def save_checkpoint(model, path: str, meta: dict, metrics: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    config = model.config
    torch.save(
        {
            "state_dict": {k: v.cpu() for k, v in model.state_dict().items()},
            "config": {
                "input_dim": config.input_dim,
                "d_model": config.d_model,
                "nhead": config.nhead,
                "num_layers": config.num_layers,
                "dim_feedforward": config.dim_feedforward,
                "seq_len": config.seq_len,
                "horizons": list(config.horizons),
                "dropout": config.dropout,
                "num_regimes": config.num_regimes,
            },
            "parameters": count_parameters(model),
            "meta": meta,
            "metrics": metrics,
        },
        path,
    )


def load_checkpoint(path: str, device: torch.device | None = None):
    device = device or torch.device("cpu")
    payload = torch.load(path, map_location=device, weights_only=True)
    cfg = payload["config"]
    # Backward compatibility: pre-V1.2 checkpoints have no num_regimes;
    # infer it from the regime head weight shape (4-class legacy models).
    num_regimes = cfg.get("num_regimes")
    if num_regimes is None:
        num_regimes = int(payload["state_dict"]["regime_head.weight"].shape[0])
    config = ModelConfig(
        input_dim=cfg["input_dim"],
        d_model=cfg["d_model"],
        nhead=cfg["nhead"],
        num_layers=cfg["num_layers"],
        dim_feedforward=cfg["dim_feedforward"],
        seq_len=cfg["seq_len"],
        horizons=tuple(cfg["horizons"]),
        dropout=cfg["dropout"],
        num_regimes=int(num_regimes),
    )
    model = StockMindTransformer(config)
    model.load_state_dict(payload["state_dict"])
    model.to(device)
    model.eval()
    return model, payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Train StockMindTransformer on fictional data")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument("--n-bars", type=int, default=2000)
    parser.add_argument("--quick", action="store_true", help="smoke-scale run (1200 bars, 2 epochs)")
    parser.add_argument("--out", default="intelligence/artifacts/stockmind_transformer.pt")
    args = parser.parse_args()

    epochs = 2 if args.quick else args.epochs
    n_bars = 1200 if args.quick else args.n_bars
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model, metrics, meta = run_training(seed=args.seed, epochs=epochs, n_bars=n_bars, device=device)
    save_checkpoint(model, args.out, meta, metrics)

    metrics_path = os.path.join(os.path.dirname(os.path.abspath(args.out)), "training_metrics.json")
    summary = {
        "checkpoint": args.out,
        "parameters": meta["parameters"],
        "trained_on": meta["trained_on"],
        "seed": args.seed,
        "epochs": epochs,
        "train_windows": meta["train_windows"],
        "val_last_total_loss": metrics["history"][-1]["val_total"] if metrics["history"] else None,
        "disclaimer": (
            "Trained and measured on deterministic fictional synthetic data "
            f"(seed {args.seed}). No real-market performance is implied."
        ),
    }
    with open(metrics_path, "w", encoding="utf-8") as fh:
        json.dump({**summary, "history": metrics["history"], "meta": meta}, fh, indent=2)
    print(json.dumps(summary, indent=2))
    assert all(math.isfinite(v) for row in metrics["history"] for v in row.values())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
