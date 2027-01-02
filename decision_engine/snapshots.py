"""FeatureSnapshotBuilder (V1.6 §4, Stage 2).

A snapshot freezes the causal feature values available at one decision
timestamp. It is built by slicing the V1.5 causal feature engine's output
(`research_engine.features.compute_features`) at bar index *i* — every
value used only candles with timestamp ≤ ts_i (leakage-invariance is
inherited from the feature engine and re-tested here), plus trailing
extras computed within the prefix: recent 20/50-bar highs/lows, drawdown
from the trailing 252-bar peak, range expansion vs ATR, and the trailing
percentile of current volatility. Optional cross-asset context (e.g.
equal-weighted universe trailing return, supplied by the service from the
V1.4 alignment) is attached verbatim with its provenance.
"""

from __future__ import annotations

import hashlib
import json

import numpy as np

SNAPSHOT_FEATURES = [
    "log_return", "rolling_return_12", "momentum_20", "momentum_50",
    "sma_distance_20", "sma_distance_50", "ema_distance_26",
    "rolling_vol_50", "vol_annualised_50", "rsi_14", "macd", "macd_signal",
    "bollinger_pctb_20", "bollinger_bandwidth_20", "atr_14", "adx_14",
    "relative_volume_20", "volume_change", "gap", "stochastic_k_14",
]

# Features that must be present for a snapshot to be decision-grade.
REQUIRED_FEATURES = ["momentum_50", "rolling_vol_50", "rsi_14", "sma_distance_50", "adx_14"]


def snapshot_id(instrument: str, ts: int, values: dict) -> str:
    canonical = json.dumps(
        {k: (round(v, 10) if isinstance(v, float) else v) for k, v in sorted(values.items())},
        sort_keys=True, default=str)
    return "SNAP_" + hashlib.sha256(f"{instrument}|{ts}|{canonical}".encode()).hexdigest()[:16].upper()


class FeatureSnapshotBuilder:
    def __init__(self, candles: list[dict], feature_payload: dict, timeframe: str,
                 cross_context: dict[int, dict] | None = None) -> None:
        self.rows = sorted(candles, key=lambda c: int(c["ts"]))
        self.features = feature_payload["features"]
        self.timeframe = timeframe
        self.cross_context = cross_context or {}
        self.close = np.array([float(r["close"]) for r in self.rows])
        self.high = np.array([float(r["high"]) for r in self.rows])
        self.low = np.array([float(r["low"]) for r in self.rows])
        self.ts_list = [int(r["ts"]) for r in self.rows]

    def _vol_percentile(self, i: int) -> float | None:
        vol = self.features.get("rolling_vol_50") or []
        cur = vol[i] if i < len(vol) else None
        if cur is None:
            return None
        hist = [v for v in vol[max(0, i - 250):i] if v is not None]
        if len(hist) < 20:
            return None
        return float(np.mean([h <= cur for h in hist]))

    def build(self, index: int) -> dict:
        if index < 0 or index >= len(self.rows):
            raise ValueError(f"snapshot index {index} out of range (0..{len(self.rows) - 1})")
        ts = self.ts_list[index]
        values: dict[str, float | None] = {}
        for name in SNAPSHOT_FEATURES:
            series = self.features.get(name)
            values[name] = series[index] if series and index < len(series) else None
        # Trailing extras (prefix only).
        lo20 = max(0, index - 19)
        lo50 = max(0, index - 49)
        lo252 = max(0, index - 251)
        values["recent_high_20"] = float(self.high[lo20:index + 1].max())
        values["recent_low_20"] = float(self.low[lo20:index + 1].min())
        values["recent_high_50"] = float(self.high[lo50:index + 1].max())
        values["recent_low_50"] = float(self.low[lo50:index + 1].min())
        peak252 = float(self.close[lo252:index + 1].max())
        values["drawdown_from_peak_252"] = float(self.close[index] / peak252 - 1.0) if peak252 > 0 else None
        atr = values.get("atr_14")
        values["range_expansion"] = (
            float((self.high[index] - self.low[index]) / atr)
            if atr and atr > 0 else None)
        values["vol_percentile_250"] = self._vol_percentile(index)
        values["close"] = float(self.close[index])
        values["distance_to_high_20"] = float(
            self.close[index] / values["recent_high_20"] - 1.0) if values["recent_high_20"] > 0 else None
        values["distance_to_low_20"] = float(
            self.close[index] / values["recent_low_20"] - 1.0) if values["recent_low_20"] > 0 else None

        cross = self.cross_context.get(ts)
        present = {k: v for k, v in values.items() if v is not None}
        warm = all(values.get(k) is not None for k in REQUIRED_FEATURES)
        return {
            "snapshot_id": snapshot_id(self.rows[index].get("symbol", "?"), ts, values),
            "instrument": self.rows[index].get("symbol"),
            "ts": ts,
            "bar_index": index,
            "timeframe": self.timeframe,
            "values": values,
            "present_feature_count": len(present),
            "warmup_complete": warm,
            "required_missing": [k for k in REQUIRED_FEATURES if values.get(k) is None],
            "cross_context": cross,
            "causality": "trailing windows only; value at bar i uses candles ≤ i (prefix-invariant, tested)",
        }

    def build_at_ts(self, ts: int) -> dict:
        try:
            idx = self.ts_list.index(int(ts))
        except ValueError:
            raise ValueError(f"timestamp {ts} not in series") from None
        return self.build(idx)
