"""Empirical probability engine with volatility-scaled outcome thresholds.

Outcome definitions (fixed at forecast time, never revised afterwards):
with threshold ``tau = K * sigma_h(t)`` (sigma over trailing 1-bar returns
scaled to horizon h), the realised h-bar return R is:
  upward   if R >  tau
  downward if R < -tau
  sideways otherwise

Probabilities are empirical frequencies of past, already-resolved windows
in the same causal momentum bucket — windows whose outcome was known by
forecast time ``t`` (j + h <= t). Below ``MIN_SAMPLES`` resolved windows
the engine returns ``insufficient_evidence`` with null probabilities
rather than inventing numbers.
"""

from __future__ import annotations

import numpy as np

from event_intelligence.event_detector.detector import momentum_bucket

HORIZONS = {
    "1h": 12,
    "4h": 48,
    "24h": 234,   # 3 trading sessions × 78 bars (trading-time horizon)
    "1w": 390,    # 5 trading sessions × 78 bars
}
THRESHOLD_K = 0.5
MIN_SAMPLES = 40
OUTCOMES = ("upward", "downward", "sideways")


class ProbabilityEngine:
    """Precomputed causal bucket outcomes per horizon with prefix counts."""

    def __init__(self, closes: np.ndarray, bars_per_session: int = 78) -> None:
        self.closes = closes
        self.n = len(closes)
        scale = bars_per_session
        self.horizons = {
            "1h": 12,
            "4h": 48,
            "24h": 3 * scale,
            "1w": 5 * scale,
        }
        log_ret = np.concatenate([[0.0], np.diff(np.log(closes))])
        self._log_ret = log_ret
        # Causal bucket per bar (uses only data <= j).
        self._buckets = np.array([momentum_bucket(closes, j) for j in range(self.n)], dtype=object)
        self._by_horizon: dict[str, dict] = {}
        for label, h in self.horizons.items():
            per_bucket: dict[str, dict] = {}
            for bucket in ("strong_up", "up", "flat", "down", "strong_down"):
                js = np.array([j for j in range(60, self.n - h) if self._buckets[j] == bucket], dtype=np.int64)
                if len(js) == 0:
                    per_bucket[bucket] = {
                        "resolution_idx": np.array([], dtype=np.int64),
                        "prefix_counts": np.zeros((1, 3), dtype=np.int64),
                        "forward": np.array([]),
                    }
                    continue
                taus = np.array([THRESHOLD_K * self._sigma_at(j, h) for j in js])
                fwds = np.log(closes[js + h] / closes[js])
                outcome_idx = np.where(fwds > taus, 0, np.where(fwds < -taus, 1, 2))
                counts = np.zeros((len(js), 3), dtype=np.int64)
                counts[np.arange(len(js)), outcome_idx] = 1
                prefix = np.vstack([[0, 0, 0], np.cumsum(counts, axis=0)])
                per_bucket[bucket] = {
                    "resolution_idx": js + h,
                    "prefix_counts": prefix,
                    "forward_sorted_by_resolution": fwds,  # js ascending => resolution ascending
                    "js": js,
                }
            self._by_horizon[label] = per_bucket

    def _sigma_at(self, t: int, horizon: int) -> float:
        window = self._log_ret[max(1, t - 249) : t + 1]
        if len(window) < 20:
            return 0.0
        return float(window.std()) * float(np.sqrt(horizon))

    def sigma_horizon(self, t: int, horizon_label: str) -> float:
        return self._sigma_at(t, self.horizons[horizon_label])

    def bucket_at(self, t: int) -> str:
        return str(self._buckets[t])

    def query(self, t: int, horizon_label: str) -> dict:
        """Empirical probabilities at forecast bar t for the bucket at t."""
        h = self.horizons[horizon_label]
        bucket = self.bucket_at(t)
        tau = THRESHOLD_K * self._sigma_at(t, h)
        data = self._by_horizon[horizon_label][bucket]
        resolution_idx = data["resolution_idx"]
        # Only outcomes resolved by t (resolution_idx <= t): no leakage.
        k = int(np.searchsorted(resolution_idx, t, side="right"))
        counts = data["prefix_counts"][k] if k > 0 else np.array([0, 0, 0])
        n = int(counts.sum())
        if n < MIN_SAMPLES or tau <= 0:
            return {
                "status": "insufficient_evidence",
                "bucket": bucket,
                "sample_count": n,
                "min_samples_required": MIN_SAMPLES,
                "threshold_percent": float(tau * 100.0) if tau > 0 else None,
                "probabilities": None,
            }
        probs = (counts + 1.0) / (n + 3.0)  # Laplace smoothing
        fwds = data["forward_sorted_by_resolution"][:k] if len(data["forward_sorted_by_resolution"]) else np.array([])
        return {
            "status": "ok",
            "bucket": bucket,
            "sample_count": n,
            "threshold_percent": float(tau * 100.0),
            "probabilities": {
                "upward": float(probs[0]),
                "downward": float(probs[1]),
                "sideways": float(probs[2]),
            },
            "expected_change_percent": float(np.mean(fwds) * 100.0) if len(fwds) else None,
            "change_range_percent": {
                "lower": float(np.quantile(fwds, 0.10) * 100.0) if len(fwds) else None,
                "upper": float(np.quantile(fwds, 0.90) * 100.0) if len(fwds) else None,
            },
            "counts": {"upward": int(counts[0]), "downward": int(counts[1]), "sideways": int(counts[2])},
        }
