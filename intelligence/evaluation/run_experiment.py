"""Reproducible walk-forward experiment runner (V1.2).

Trains the Transformer per walk-forward fold on fictional data, evaluates
it against persistence / moving-average / linear-regression baselines on
unseen future test folds, measures uncertainty calibration and regime
classification, registers the final fold's model, and writes the
intelligence-report v1 JSON (artifacts + dashboard public/).

  python3 -m intelligence.evaluation.run_experiment [--quick]
      [--epochs N] [--folds N] [--n-bars N] [--seed S] [--small-config]

Nothing here claims the Transformer beats the baselines — the report
shows the measured numbers either way, on fictional data only.
"""

from __future__ import annotations

import argparse
import json
import os
import time

import numpy as np
import torch

from intelligence.architecture.features import FEATURE_SCHEMA_VERSION
from intelligence.architecture.model import (
    DEFAULT_CONFIG,
    ModelConfig,
    StockMindTransformer,
    count_parameters,
)
from intelligence.datasets.fictional import dataset_fingerprint, generate_universe
from intelligence.evaluation.reports import (
    REPORT_SCHEMA_VERSION,
    aggregate_models,
    evaluate_fold,
    fold_datasets,
    validate_report,
)
from intelligence.evaluation.walk_forward import assert_fold_integrity, make_walk_forward_folds
from intelligence.registry import ModelRegistry
from intelligence.training.train import save_checkpoint, set_seed, train_model

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def small_config() -> ModelConfig:
    return ModelConfig(
        input_dim=12, d_model=128, nhead=4, num_layers=2,
        dim_feedforward=384, seq_len=32, horizons=(5, 20, 60), dropout=0.0,
    )


def run_experiment(
    seed: int = 42,
    epochs: int = 2,
    n_folds: int = 3,
    n_bars: int = 1500,
    config: ModelConfig = DEFAULT_CONFIG,
    device: torch.device | None = None,
    lr: float = 3e-4,
    batch_size: int = 64,
) -> tuple[dict, StockMindTransformer, dict]:
    """Run the full walk-forward experiment; return (report, final_model, meta)."""
    device = device or torch.device("cuda" if torch.cuda.is_available() else "cpu")
    bars_by_symbol = generate_universe(seed=seed, n_bars=n_bars)
    fingerprint = dataset_fingerprint(bars_by_symbol)
    dataset_id = f"fictional-synthetic-v1-seed{seed}-bars{n_bars}"
    max_horizon = max(config.horizons)
    n_windows = n_bars - 1 - max_horizon - (config.seq_len - 1)
    # V1.9 D7: label/input disjointness bound (see walk_forward docstring).
    purge = config.seq_len + max_horizon - 1
    specs = make_walk_forward_folds(
        n_windows, n_folds=n_folds, purge=purge,
        seq_len=config.seq_len, max_horizon=max_horizon,
    )
    for spec in specs:
        assert_fold_integrity(spec)

    fold_reports = []
    final_model: StockMindTransformer | None = None
    final_fold_result: dict | None = None
    final_duration = 0.0
    for spec in specs:
        fold = fold_datasets(bars_by_symbol, spec, config.seq_len, config.horizons)
        # Seed model init per fold so identical runs reproduce exactly.
        set_seed(seed + spec.fold)
        model = StockMindTransformer(config)
        started = time.perf_counter()
        history = train_model(
            model,
            torch.utils.data.ConcatDataset(fold["train"]),
            torch.utils.data.ConcatDataset(fold["val"]),
            epochs=epochs, lr=lr, batch_size=batch_size,
            seed=seed + spec.fold, device=device,
        )
        duration = time.perf_counter() - started
        result = evaluate_fold(model, fold, device=device)
        result["duration_s"] = duration
        result["history_last"] = history[-1] if history else {}
        fold_reports.append({"spec": spec.to_dict(), **result})
        final_model = model
        final_fold_result = result
        final_duration = duration
        print(
            f"[fold {spec.fold}] train={result['n_train']} val={result['n_val']} "
            f"test={result['n_test']} transformer_mae="
            f"{result['models']['transformer']['overall']['mae']:.5f} "
            f"persistence_mae={result['models']['persistence']['overall']['mae']:.5f} "
            f"({duration:.1f}s)",
            flush=True,
        )

    assert final_model is not None and final_fold_result is not None
    aggregate = aggregate_models(fold_reports)
    report = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "generated_by": "stockmind run_experiment (fictional simulation)",
        "disclaimer": (
            "All results measured on deterministic fictional synthetic data. "
            "Baselines may match or beat the Transformer; no real-market "
            "performance is implied or claimed."
        ),
        "dataset": {
            "dataset_id": dataset_id,
            "dataset_hash": fingerprint,
            "seed": seed,
            "n_bars_per_symbol": n_bars,
            "symbols": sorted(bars_by_symbol.keys()),
            "source": "fictional-synthetic-v1",
        },
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "model": {
            "family": "stockmind-transformer",
            "parameters": count_parameters(final_model),
            "config": {
                "d_model": config.d_model, "nhead": config.nhead,
                "num_layers": config.num_layers, "seq_len": config.seq_len,
                "horizons": list(config.horizons), "num_regimes": config.num_regimes,
            },
        },
        "walk_forward": {
            "n_folds": n_folds,
            "purge_windows": purge,
            "folds": [
                {
                    "fold": fr["spec"]["fold"],
                    "train": fr["spec"]["train"],
                    "validation": fr["spec"]["validation"],
                    "test": fr["spec"]["test"],
                    "purge_windows": fr["spec"]["purge_windows"],
                    "n_train": fr["n_train"], "n_val": fr["n_val"], "n_test": fr["n_test"],
                    "models": {
                        name: {
                            "overall": fr["models"][name]["overall"],
                            "per_horizon": fr["models"][name]["per_horizon"],
                        }
                        for name in fr["models"]
                    },
                }
                for fr in fold_reports
            ],
            "aggregate": aggregate,
        },
        "uncertainty": final_fold_result["uncertainty"],
        "regime": final_fold_result["regime"],
        "seed": seed,
    }
    errors = validate_report(report)
    if errors:
        raise RuntimeError(f"generated report failed validation: {errors}")

    meta = {
        "dataset_id": dataset_id,
        "dataset_hash": fingerprint,
        "seed": seed,
        "n_bars_per_symbol": n_bars,
        "epochs": epochs,
        "folds": n_folds,
        "final_fold_duration_s": final_duration,
        "final_fold_result": final_fold_result,
        "fold_reports": fold_reports,
    }
    return report, final_model, meta


def register_experiment_model(registry: ModelRegistry, report: dict, meta: dict, checkpoint_rel_path: str) -> dict:
    aggregate = report["walk_forward"]["aggregate"]["transformer"]
    final = meta["final_fold_result"]
    entry = {
        "model_family": "stockmind-transformer",
        "parameters": report["model"]["parameters"],
        "dataset_id": meta["dataset_id"],
        "dataset_hash": meta["dataset_hash"],
        "training_config": {
            "epochs": meta["epochs"],
            "n_folds": meta["folds"],
            "n_bars_per_symbol": meta["n_bars_per_symbol"],
            "model_config": report["model"]["config"],
            "protocol": "walk-forward expanding window with purge=seq_len+max_horizon-1 (V1.9 D7 label/input disjointness)",
        },
        "seed": meta["seed"],
        "training_duration_s": meta["final_fold_duration_s"],
        "validation_metrics": final["validation_transformer"],
        "test_metrics": {
            "overall": {k: v["mean"] for k, v in aggregate["overall"].items()},
            "per_horizon": {
                h: {k: v["mean"] for k, v in per_h.items()}
                for h, per_h in aggregate["per_horizon"].items()
            },
            "aggregate_std": {k: v["std"] for k, v in aggregate["overall"].items()},
            "note": "walk-forward aggregate across folds (fictional data)",
        },
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "checkpoint_path": checkpoint_rel_path,
        "status": "registered",
        "evaluation": {
            "baselines_aggregate": report["walk_forward"]["aggregate"],
            "uncertainty": final["uncertainty"],
            "regime": final["regime"],
        },
    }
    return registry.register(entry)


def main() -> int:
    parser = argparse.ArgumentParser(description="Walk-forward intelligence experiment (fictional data)")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--epochs", type=int, default=2)
    parser.add_argument("--folds", type=int, default=3)
    parser.add_argument("--n-bars", type=int, default=1500)
    parser.add_argument("--quick", action="store_true", help="1 epoch, 2 folds, 900 bars (CI smoke scale)")
    parser.add_argument("--small-config", action="store_true", help="smaller Transformer sibling (tests/dev speed)")
    parser.add_argument("--out", default="intelligence/artifacts/intelligence_report.json")
    parser.add_argument("--checkpoint", default="intelligence/artifacts/walk_forward_final.pt")
    parser.add_argument("--registry", default=None, help="registry path (default: intelligence/registry/registry.json)")
    parser.add_argument("--dashboard-out", default="apps/dashboard/public/intelligence.json")
    parser.add_argument("--no-dashboard-copy", action="store_true")
    parser.add_argument("--no-register", action="store_true")
    args = parser.parse_args()

    epochs = 1 if args.quick else args.epochs
    folds = 2 if args.quick else args.folds
    n_bars = 900 if args.quick else args.n_bars
    config = small_config() if args.small_config else DEFAULT_CONFIG
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    report, model, meta = run_experiment(
        seed=args.seed, epochs=epochs, n_folds=folds, n_bars=n_bars, config=config, device=device
    )

    os.makedirs(os.path.dirname(os.path.abspath(args.checkpoint)), exist_ok=True)
    save_checkpoint(
        model, args.checkpoint,
        {"trained_on": meta["dataset_id"], "seed": args.seed},
        {"aggregate": report["walk_forward"]["aggregate"]},
    )

    registered = None
    if not args.no_register:
        registry = ModelRegistry(args.registry) if args.registry else ModelRegistry()
        checkpoint_rel = os.path.relpath(os.path.abspath(args.checkpoint), ROOT)
        registered = register_experiment_model(registry, report, meta, checkpoint_rel)
        report["model"]["registered_version"] = registered["model_version"]
        report["model"]["model_id"] = registered["model_id"]

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
    if not args.no_dashboard_copy:
        os.makedirs(os.path.dirname(os.path.abspath(args.dashboard_out)), exist_ok=True)
        with open(args.dashboard_out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2)

    agg = report["walk_forward"]["aggregate"]
    summary = {
        "report": args.out,
        "dashboard_copy": None if args.no_dashboard_copy else args.dashboard_out,
        "checkpoint": args.checkpoint,
        "registered_model_id": registered["model_id"] if registered else None,
        "dataset_hash": meta["dataset_hash"][:16] + "…",
        "aggregate_overall": {
            name: {
                "directional_accuracy": round(v["overall"]["directional_accuracy"]["mean"], 4),
                "mae": round(v["overall"]["mae"]["mean"], 5),
                "rmse": round(v["overall"]["rmse"]["mean"], 5),
                "bias": round(v["overall"]["bias"]["mean"], 5),
            }
            for name, v in agg.items()
        },
        "calibration_error_final_fold": round(report["uncertainty"]["calibration_error"], 4),
        "regime_macro_f1_final_fold": round(report["regime"]["macro_f1"], 4),
        "disclaimer": report["disclaimer"],
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
