"""STOCKMIND AI intelligence layer (Python/PyTorch).

Subpackages:
  architecture  custom Transformer model + causal feature engineering
  datasets      deterministic *fictional* OHLCV generation + sequence datasets
  training      reproducible training pipeline
  inference     PyTorch / ONNX Runtime prediction interfaces
  evaluation    honest held-out evaluation on fictional data

All data handled here is fictional (generated) or explicitly historical
replay input. Nothing in this package connects to a broker or trades live.
"""
