#!/usr/bin/env python3
"""Vertical-slice orchestrator.

  fictional feed (Rust binary if available, else Python mirror)
    -> validation (same rule sets)
    -> Python Transformer inference (quick-trained checkpoint; ONNX export
       attempted when the toolchain is present)
    -> C++ simulation engine -> state.json (out/ + dashboard public/)

Usage:
  python3 scripts/run_pipeline.py [--mode low|balanced|high|prime]
      [--ticks N] [--seed S] [--epochs N] [--skip-train] [--no-dashboard-state]

Every stage is real: ticks are generated and validated, the model is
trained (unless --skip-train reuses a checkpoint), predictions are produced
by the actual model, and the state is written by the compiled C++ engine.
If a stage's toolchain is missing the script fails loudly with instructions
rather than fabricating output.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

MODES = ("low", "balanced", "high", "prime")


def run(cmd, **kwargs) -> subprocess.CompletedProcess:
    print(f"+ {' '.join(cmd)}", flush=True)
    return subprocess.run(cmd, cwd=ROOT, check=True, **kwargs)


def rust_binary() -> str | None:
    env = os.environ.get("STOCKMIND_RUST_BIN")
    if env and os.path.isfile(env):
        return env
    candidates = [
        os.path.join(ROOT, "core/rust-infrastructure/target/release/stockmind-infra"),
        os.path.join(ROOT, "core/rust-infrastructure/target/debug/stockmind-infra"),
        shutil.which("stockmind-infra") or "",
    ]
    return next((c for c in candidates if c and os.path.isfile(c)), None)


def cpp_engine_binary() -> str:
    path = os.path.join(ROOT, "core/cpp-engine/build/stockmind-engine")
    if not os.path.isfile(path):
        run(["make", "-C", "core/cpp-engine"])
    return path


def stage_feed_and_validate(out_dir: str, n_ticks: int, seed: int) -> str:
    raw_path = os.path.join(out_dir, "ticks.raw.jsonl")
    valid_path = os.path.join(out_dir, "ticks.validated.jsonl")
    binary = rust_binary()
    if binary:
        print(f"[feed] using Rust infrastructure binary: {binary}")
        with open(raw_path, "w", encoding="utf-8") as fh:
            run([binary, "generate", "--ticks", str(n_ticks), "--seed", str(seed)], stdout=fh)
        with open(valid_path, "w", encoding="utf-8") as fh:
            run([binary, "validate", raw_path], stdout=fh)
    else:
        print("[feed] Rust binary unavailable; using Python mirrors "
              "(data/ingestion + data/validation, same rules)")
        from data.ingestion.feed_generator import generate_ticks
        from data.validation.validate import validate_lines

        ticks = generate_ticks(n_ticks, seed=seed)
        lines = [json.dumps(t) for t in ticks]
        accepted, errors = validate_lines(lines)
        if errors:
            raise SystemExit(f"generated ticks failed validation: {errors[:3]}")
        with open(raw_path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        with open(valid_path, "w", encoding="utf-8") as fh:
            for tick in accepted:
                fh.write(json.dumps(tick) + "\n")
        print(f"[feed] generated+validated {len(accepted)} fictional ticks (python mirror)")
    return valid_path


def stage_train_and_predict(out_dir: str, seed: int, epochs: int, skip_train: bool) -> str:
    import torch  # noqa: F401  (fail early with a clear error if missing)

    artifacts = os.path.join(ROOT, "intelligence/artifacts")
    checkpoint = os.path.join(artifacts, "stockmind_transformer.pt")
    predictions_path = os.path.join(out_dir, "predictions.json")

    if skip_train and os.path.isfile(checkpoint):
        print(f"[ml] reusing checkpoint {checkpoint}")
    else:
        from intelligence.training.train import run_training, save_checkpoint

        print("[ml] training StockMindTransformer on fictional data (quick smoke scale)")
        model, metrics, meta = run_training(seed=seed, epochs=epochs, n_bars=1500)
        save_checkpoint(model, checkpoint, meta, metrics)
        print(f"[ml] checkpoint saved ({meta['parameters']} parameters)")

    # ONNX export is best-effort: report honestly if the toolchain is absent.
    onnx_path = os.path.join(artifacts, "stockmind_transformer.onnx")
    try:
        from intelligence.inference.export_onnx import export_onnx
        from intelligence.training.train import load_checkpoint

        model, _ = load_checkpoint(checkpoint)
        result = export_onnx(model, onnx_path)
        print(f"[ml] ONNX exported: parity_max_abs_diff={result.get('parity_max_abs_diff')}")
    except Exception as exc:  # noqa: BLE001 - surfaced in the summary, not hidden
        print(f"[ml] ONNX export skipped/failed: {exc}")

    from intelligence.datasets.fictional import generate_universe
    from intelligence.inference.predict import load_torch_predictor, predict_universe, validate_bundle

    predictor, payload = load_torch_predictor(checkpoint)
    bars = generate_universe(seed=seed, n_bars=1500)
    bundle = predict_universe(
        predictor,
        bars,
        model_name=f"StockMindTransformer ({predictor.backend_name})",
        parameters=payload.get("parameters", 0),
        trained_on=payload.get("meta", {}).get("trained_on", "unknown"),
        checkpoint=checkpoint,
    )
    errors = validate_bundle(bundle)
    if errors:
        raise SystemExit(f"prediction bundle invalid: {errors}")
    with open(predictions_path, "w", encoding="utf-8") as fh:
        json.dump(bundle, fh, indent=2)
    print(f"[ml] predictions written for {len(bundle['predictions'])} symbols")
    return predictions_path


def stage_simulate(valid_ticks: str, predictions_path: str, mode: str, out_dir: str) -> str:
    engine = cpp_engine_binary()
    state_path = os.path.join(out_dir, "state.json")
    run(
        [
            engine,
            "--ticks", valid_ticks,
            "--mode", os.path.join(ROOT, f"configs/modes/{mode}.json"),
            "--global", os.path.join(ROOT, "configs/global.json"),
            "--predictions", predictions_path,
            "--out", state_path,
        ]
    )
    return state_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the STOCKMIND vertical slice")
    parser.add_argument("--mode", choices=MODES, default="balanced")
    parser.add_argument("--ticks", type=int, default=6000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--epochs", type=int, default=2, help="quick-training epochs")
    parser.add_argument("--skip-train", action="store_true")
    parser.add_argument("--out-dir", default=os.path.join(ROOT, "out"))
    parser.add_argument("--no-dashboard-state", action="store_true")
    args = parser.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    valid_ticks = stage_feed_and_validate(args.out_dir, args.ticks, args.seed)
    predictions_path = stage_train_and_predict(args.out_dir, args.seed, args.epochs, args.skip_train)
    state_path = stage_simulate(valid_ticks, predictions_path, args.mode, args.out_dir)

    if not args.no_dashboard_state:
        dashboard_public = os.path.join(ROOT, "apps/dashboard/public")
        os.makedirs(dashboard_public, exist_ok=True)
        shutil.copyfile(state_path, os.path.join(dashboard_public, "state.json"))
        print(f"[dashboard] state copied to {dashboard_public}/state.json")

    with open(state_path, encoding="utf-8") as fh:
        state = json.load(fh)
    summary = {
        "mode": args.mode,
        "ticks_processed": state["ticks_processed"],
        "cash": state["cash"],
        "equity": state["equity"],
        "realized_pnl": state["realized_pnl"],
        "positions": len(state["positions"]),
        "trades": len(state["trades"]),
        "state_path": state_path,
        "note": "Fictional simulation. Past simulated results do not predict future anything.",
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
