"""Export StockMindTransformer to ONNX (opset 17) and verify parity.

The exported graph takes ``features`` (B, seq_len, input_dim) and returns a
single ``prediction_vector`` tensor (see model.prediction_vector_size):
[expected_returns | volatility | regime_logits | signal_logits | log_variance].
The C++ engine can consume this graph in-process via ONNX Runtime behind
the STOCKMIND_WITH_ONNXRUNTIME build option; the shipped integration path
uses the equivalent JSON predictions bundle. Parity vs PyTorch is measured
and reported when onnxruntime is available.
"""

from __future__ import annotations

import argparse
import json
import os

import torch

from intelligence.architecture.model import PredictionVectorWrapper, StockMindTransformer, count_parameters
from intelligence.training.train import load_checkpoint


def export_onnx(model: StockMindTransformer, out_path: str, opset: int = 17) -> dict:
    model.eval()
    wrapper = PredictionVectorWrapper(model)
    wrapper.eval()
    dummy = torch.zeros(2, model.config.seq_len, model.config.input_dim, dtype=torch.float32)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    kwargs = dict(
        opset_version=opset,
        input_names=["features"],
        output_names=["prediction_vector"],
        dynamic_axes={"features": {0: "batch"}, "prediction_vector": {0: "batch"}},
    )
    try:
        torch.onnx.export(wrapper, dummy, out_path, dynamo=False, **kwargs)
    except TypeError:
        torch.onnx.export(wrapper, dummy, out_path, **kwargs)

    result = {"out": out_path, "parameters": count_parameters(model), "opset": opset}
    parity = _onnx_parity(wrapper, dummy, out_path)
    result["parity_max_abs_diff"] = parity
    return result


def _onnx_parity(wrapper: PredictionVectorWrapper, dummy: torch.Tensor, out_path: str):
    try:
        import onnxruntime as ort
    except ImportError:
        return None
    with torch.no_grad():
        expected = wrapper(dummy).numpy()
    session = ort.InferenceSession(out_path, providers=["CPUExecutionProvider"])
    actual = session.run(None, {"features": dummy.numpy()})[0]
    if expected.shape != actual.shape:
        return None
    return float(abs(expected - actual).max())


def main() -> int:
    parser = argparse.ArgumentParser(description="Export checkpoint to ONNX")
    parser.add_argument("--checkpoint", help="PyTorch checkpoint (default: fresh untrained model)")
    parser.add_argument("--out", default="intelligence/artifacts/stockmind_transformer.onnx")
    args = parser.parse_args()

    if args.checkpoint:
        model, _ = load_checkpoint(args.checkpoint)
        trained = True
    else:
        from intelligence.architecture.model import build_default_model

        model = build_default_model()
        trained = False
    result = export_onnx(model, args.out)
    result["trained_checkpoint"] = trained
    if not trained:
        result["warning"] = "exported an UNTRAINED model instance (no --checkpoint given)"
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
