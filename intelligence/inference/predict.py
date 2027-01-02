"""Common inference interface: PyTorch and ONNX Runtime predictors.

Both backends produce the same predictions-bundle v1 document
(data/schemas/predictions.schema.json) consumed by the C++ engine's
IPredictionProvider and displayed by the dashboard:

  expected_returns   per-horizon expected log-returns (estimates!)
  volatility         predicted future realized volatility
  regime             argmax regime + probabilities
  signal             BUY/SELL/HOLD head argmax + probabilities
  confidence         max signal probability in [0, 1]
  uncertainty        mean predictive sigma mapped through sigma/(sigma+0.10)
                     per horizon, clamped to [0, 1] — higher = less certain

These are model estimates under uncertainty on fictional/replay data. They
are never certain forecasts.
"""

from __future__ import annotations

import argparse
import json

import numpy as np
import torch

from intelligence.architecture.features import build_features
from intelligence.architecture.model import (
    REGIME_CLASSES,
    SIGNAL_CLASSES,
    ModelConfig,
    StockMindTransformer,
    decode_prediction_vector,
    prediction_vector_size,
)
from intelligence.training.train import load_checkpoint

_UNCERTAINTY_SCALE = 0.10  # return scale at which uncertainty saturates


def prediction_from_outputs(outputs: dict[str, torch.Tensor], config: ModelConfig) -> dict:
    """Convert a batched-size-1 model output dict to a prediction record."""
    with torch.no_grad():
        regime_probs = torch.softmax(outputs["regime_logits"][0], dim=-1)
        signal_probs = torch.softmax(outputs["signal_logits"][0], dim=-1)
        sigma = torch.sqrt(torch.exp(outputs["log_variance"][0].clamp(-20.0, 5.0)))
        uncertainty = float(torch.mean(sigma / (sigma + _UNCERTAINTY_SCALE)).clamp(0.0, 1.0))
        return {
            "horizons_ticks": list(config.horizons),
            "expected_returns": [float(v) for v in outputs["expected_returns"][0]],
            "volatility": float(outputs["volatility"][0]),
            "regime": REGIME_CLASSES[int(torch.argmax(regime_probs))],
            "regime_probabilities": [float(v) for v in regime_probs],
            "signal": SIGNAL_CLASSES[int(torch.argmax(signal_probs))],
            "signal_probabilities": [float(v) for v in signal_probs],
            "confidence": float(torch.max(signal_probs)),
            "uncertainty": uncertainty,
        }


class TorchPredictor:
    """In-process PyTorch predictor."""

    def __init__(self, model: StockMindTransformer, device: torch.device | None = None) -> None:
        self.model = model
        self.config = model.config
        self.device = device or next(model.parameters()).device
        self.model.eval()

    @property
    def backend_name(self) -> str:
        return "pytorch"

    def predict(self, symbol: str, bars: dict[str, np.ndarray]) -> dict:
        features = build_features(bars)
        window = features[-self.config.seq_len :]
        if len(window) < self.config.seq_len:
            raise ValueError(
                f"{symbol}: need at least {self.config.seq_len} bars, got {len(window)}"
            )
        x = torch.from_numpy(np.ascontiguousarray(window)).unsqueeze(0).to(self.device)
        with torch.no_grad():
            outputs = self.model(x)
        record = prediction_from_outputs(outputs, self.config)
        return {"symbol": symbol, **record}


class OnnxPredictor:
    """ONNX Runtime predictor over the exported prediction-vector graph."""

    def __init__(self, onnx_path: str, config: ModelConfig) -> None:
        try:
            import onnxruntime as ort
        except ImportError as exc:  # pragma: no cover - environment dependent
            raise RuntimeError("onnxruntime is not installed; pip install onnxruntime") from exc
        self.config = config
        self.session = ort.InferenceSession(onnx_path, providers=["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name

    @property
    def backend_name(self) -> str:
        return "onnxruntime"

    def predict(self, symbol: str, bars: dict[str, np.ndarray]) -> dict:
        features = build_features(bars)
        window = features[-self.config.seq_len :]
        if len(window) < self.config.seq_len:
            raise ValueError(
                f"{symbol}: need at least {self.config.seq_len} bars, got {len(window)}"
            )
        x = np.ascontiguousarray(window, dtype=np.float32)[None, :, :]
        vector = self.session.run(None, {self.input_name: x})[0]
        outputs = decode_prediction_vector(torch.from_numpy(vector), self.config)
        record = prediction_from_outputs(outputs, self.config)
        return {"symbol": symbol, **record}


def load_torch_predictor(checkpoint_path: str, device: torch.device | None = None):
    model, payload = load_checkpoint(checkpoint_path, device=device)
    return TorchPredictor(model), payload


def predict_universe(
    predictor,
    bars_by_symbol: dict[str, dict[str, np.ndarray]],
    model_name: str,
    parameters: int,
    trained_on: str,
    checkpoint: str | None = None,
) -> dict:
    """Build a predictions bundle v1 for every symbol."""
    predictions = [predictor.predict(symbol, bars) for symbol, bars in bars_by_symbol.items()]
    model_info = {"name": model_name, "parameters": int(parameters), "trained_on": trained_on}
    if checkpoint:
        model_info["checkpoint"] = checkpoint
    return {"schema_version": 1, "model": model_info, "predictions": predictions}


def validate_bundle(bundle: dict) -> list[str]:
    """Lightweight structural validation mirroring predictions.schema.json."""
    errors: list[str] = []
    if bundle.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    expected = prediction_vector_size(3)
    del expected  # horizons count comes from the records themselves
    for record in bundle.get("predictions", []):
        for key in (
            "symbol",
            "expected_returns",
            "volatility",
            "regime",
            "regime_probabilities",
            "signal",
            "confidence",
            "uncertainty",
        ):
            if key not in record:
                errors.append(f"prediction for {record.get('symbol')} missing '{key}'")
        if record.get("regime") not in REGIME_CLASSES:
            errors.append(f"unknown regime {record.get('regime')!r}")
        if record.get("signal") not in SIGNAL_CLASSES:
            errors.append(f"unknown signal {record.get('signal')!r}")
        if not (0.0 <= float(record.get("confidence", -1)) <= 1.0):
            errors.append("confidence out of [0,1]")
        if not (0.0 <= float(record.get("uncertainty", -1)) <= 1.0):
            errors.append("uncertainty out of [0,1]")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate predictions bundle from fictional bars")
    parser.add_argument("--checkpoint", help="PyTorch checkpoint (.pt)")
    parser.add_argument("--onnx", help="ONNX model path (requires --seq-len/--horizons if non-default)")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--n-bars", type=int, default=2000)
    parser.add_argument("--out", default="predictions.json")
    args = parser.parse_args()

    from intelligence.datasets.fictional import generate_universe

    bars_by_symbol = generate_universe(seed=args.seed, n_bars=args.n_bars)
    if args.onnx and not args.checkpoint:
        raise SystemExit(
            "ONNX-only prediction needs the model config; pass --checkpoint for config "
            "metadata or extend this CLI with --seq-len/--horizons."
        )
    if args.checkpoint:
        predictor, payload = load_torch_predictor(args.checkpoint)
        if args.onnx:
            predictor = OnnxPredictor(args.onnx, predictor.config)
        bundle = predict_universe(
            predictor,
            bars_by_symbol,
            model_name=f"StockMindTransformer ({predictor.backend_name})",
            parameters=payload.get("parameters", 0),
            trained_on=payload.get("meta", {}).get("trained_on", "unknown"),
            checkpoint=args.checkpoint,
        )
    else:
        raise SystemExit("pass --checkpoint (optionally with --onnx)")

    errors = validate_bundle(bundle)
    if errors:
        raise SystemExit(f"invalid bundle: {errors}")
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(bundle, fh, indent=2)
    print(json.dumps({"out": args.out, "predictions": len(bundle["predictions"]),
                      "backend": predictor.backend_name}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
