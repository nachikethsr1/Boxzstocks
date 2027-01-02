"""Custom financial time-series Transformer (~10M parameters, default config).

Architecture:
  causal features -> linear input projection -> learned positional embedding
  -> Transformer encoder (pre-norm, GELU) -> mean+last pooling -> MLP fusion
  -> modular prediction heads:
      * expected log-returns at multiple horizons + Gaussian log-variance
        (prediction uncertainty)
      * future realized volatility
      * market-regime classification (4 classes)
      * BUY/SELL/HOLD signal classification (simulation research only)

The default configuration has approximately ten million trainable
parameters (exact count is enforced by unit tests and printed by training).
Outputs are probabilistic estimates under uncertainty — the model does not
and cannot predict the future with certainty.
"""

from __future__ import annotations

from dataclasses import dataclass

import torch
import torch.nn as nn

REGIME_CLASSES: tuple[str, ...] = (
    "TRENDING_UP",
    "TRENDING_DOWN",
    "MEAN_REVERTING",  # sideways / range-bound conditions
    "HIGH_VOLATILITY",
    "LOW_VOLATILITY",
)
SIGNAL_CLASSES: tuple[str, ...] = ("BUY", "SELL", "HOLD")

# Width of the flat vector produced by PredictionVectorWrapper (ONNX path):
# [expected_returns (H)] [volatility (1)] [regime_logits (R)]
# [signal_logits (3)] [log_variance (H)]
def prediction_vector_size(num_horizons: int, num_regimes: int | None = None) -> int:
    regimes = len(REGIME_CLASSES) if num_regimes is None else int(num_regimes)
    return 2 * num_horizons + 1 + regimes + len(SIGNAL_CLASSES)


@dataclass(frozen=True)
class ModelConfig:
    input_dim: int = 12
    d_model: int = 384
    nhead: int = 8
    num_layers: int = 6
    dim_feedforward: int = 1536
    seq_len: int = 64
    horizons: tuple[int, ...] = (5, 20, 60)
    dropout: float = 0.10
    # Regime head width. V1.2 default is 5 (adds LOW_VOLATILITY); older
    # 4-class checkpoints load with num_regimes inferred from their weights.
    num_regimes: int = len(REGIME_CLASSES)

    @property
    def num_horizons(self) -> int:
        return len(self.horizons)


DEFAULT_CONFIG = ModelConfig()


def count_parameters(model: nn.Module) -> int:
    return sum(p.numel() for p in model.parameters() if p.requires_grad)


class StockMindTransformer(nn.Module):
    """Multi-task financial time-series Transformer (see module docstring)."""

    def __init__(self, config: ModelConfig = DEFAULT_CONFIG) -> None:
        super().__init__()
        self.config = config
        self.input_proj = nn.Linear(config.input_dim, config.d_model)
        self.positional = nn.Parameter(torch.empty(1, config.seq_len, config.d_model))
        nn.init.trunc_normal_(self.positional, std=0.02)

        layer = nn.TransformerEncoderLayer(
            d_model=config.d_model,
            nhead=config.nhead,
            dim_feedforward=config.dim_feedforward,
            dropout=config.dropout,
            activation="gelu",
            batch_first=True,
            norm_first=True,
        )
        self.encoder = nn.TransformerEncoder(
            layer, num_layers=config.num_layers, enable_nested_tensor=False
        )
        self.final_norm = nn.LayerNorm(config.d_model)
        self.pool_proj = nn.Linear(2 * config.d_model, config.d_model)
        self.fusion_dropout = nn.Dropout(config.dropout)

        h = config.num_horizons
        self.return_head = nn.Linear(config.d_model, h)
        self.logvar_head = nn.Linear(config.d_model, h)
        self.volatility_head = nn.Linear(config.d_model, 1)
        self.regime_head = nn.Linear(config.d_model, config.num_regimes)
        self.signal_head = nn.Linear(config.d_model, len(SIGNAL_CLASSES))
        self._init_heads()

    def _init_heads(self) -> None:
        for head in (
            self.return_head,
            self.logvar_head,
            self.volatility_head,
            self.regime_head,
            self.signal_head,
        ):
            nn.init.trunc_normal_(head.weight, std=0.02)
            nn.init.zeros_(head.bias)
        # Start log-variance near log(typical squared 20-bar return scale).
        with torch.no_grad():
            self.logvar_head.bias.fill_(-9.0)

    def forward(self, x: torch.Tensor) -> dict[str, torch.Tensor]:
        """x: (batch, seq_len, input_dim) -> multi-head prediction dict."""
        if x.dim() != 3 or x.size(1) != self.config.seq_len:
            raise ValueError(
                f"expected input (B, {self.config.seq_len}, {self.config.input_dim}), "
                f"got shape {tuple(x.shape)}"
            )
        h = self.input_proj(x) + self.positional
        encoded = self.final_norm(self.encoder(h))
        pooled = torch.cat([encoded.mean(dim=1), encoded[:, -1, :]], dim=-1)
        fused = self.fusion_dropout(torch.nn.functional.gelu(self.pool_proj(pooled)))
        return {
            "expected_returns": self.return_head(fused),
            "log_variance": self.logvar_head(fused).clamp(-20.0, 5.0),
            "volatility": torch.nn.functional.softplus(self.volatility_head(fused)).squeeze(-1),
            "regime_logits": self.regime_head(fused),
            "signal_logits": self.signal_head(fused),
        }


class PredictionVectorWrapper(nn.Module):
    """Flattens the multi-head dict into one tensor for ONNX export."""

    def __init__(self, model: StockMindTransformer) -> None:
        super().__init__()
        self.model = model

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out = self.model(x)
        return torch.cat(
            [
                out["expected_returns"],
                out["volatility"].unsqueeze(-1),
                out["regime_logits"],
                out["signal_logits"],
                out["log_variance"],
            ],
            dim=1,
        )


def decode_prediction_vector(
    vector: torch.Tensor, config: ModelConfig
) -> dict[str, torch.Tensor]:
    """Inverse of PredictionVectorWrapper for a (..., V) tensor."""
    h = config.num_horizons
    r = config.num_regimes
    expected = vector[..., :h]
    volatility = vector[..., h]
    regime_logits = vector[..., h + 1 : h + 1 + r]
    signal_logits = vector[..., h + 1 + r : h + 1 + r + len(SIGNAL_CLASSES)]
    log_variance = vector[..., h + 1 + r + len(SIGNAL_CLASSES) : 2 * h + 1 + r + len(SIGNAL_CLASSES)]
    return {
        "expected_returns": expected,
        "volatility": volatility,
        "regime_logits": regime_logits,
        "signal_logits": signal_logits,
        "log_variance": log_variance,
    }


def build_default_model() -> StockMindTransformer:
    return StockMindTransformer(DEFAULT_CONFIG)
