"""ScenarioEvaluator (V1.6 §6, Stage 4).

Four mutually exclusive scenarios over horizon *H* bars, defined by
multiples of σ_H = trailing_vol_50 × √H:

- ``further_decline``: forward log return < −0.5σ_H
- ``sideways``:          −0.5σ_H … +0.5σ_H
- ``recovery``:          +0.5σ_H … +1.5σ_H
- ``strong_upward``:     > +1.5σ_H

Probabilities are **empirical conditioned frequencies** over historical
windows in the same trailing-volatility tercile whose outcomes are fully
realized by decision time. Implementation uses prefix counts/sums per
tercile, so evaluation at bar *i* sums only windows j ≤ i−H (strictly
causal). Vol-tercile thresholds are expanding quantiles refreshed every
250 bars (past data only). Below 200 conditioned windows → insufficient.
Probabilities sum to 1 by construction; out-of-sample calibration is
measured by the replay evaluator, not asserted.
"""

from __future__ import annotations

import numpy as np

SCENARIO_NAMES = ["further_decline", "sideways", "recovery", "strong_upward"]
MIN_WINDOWS = 200
_REFRESH = 250


def bucket_index(fwd: float, sigma_h: float) -> int:
    if sigma_h <= 0:
        return 1
    z = fwd / sigma_h
    if z < -0.5:
        return 0
    if z <= 0.5:
        return 1
    if z <= 1.5:
        return 2
    return 3


class ScenarioEvaluator:
    def __init__(self, candles: list[dict], horizon: int = 12) -> None:
        self.rows = sorted(candles, key=lambda c: int(c["ts"]))
        self.horizon = int(horizon)
        close = np.array([float(r["close"]) for r in self.rows])
        n = len(close)
        self.close = close
        logret = np.full(n, np.nan)
        if n > 1:
            logret[1:] = np.log(close[1:] / close[:-1])
        vol = np.full(n, np.nan)
        if n > 50:
            filled = np.where(np.isnan(logret), 0.0, logret)
            win = np.lib.stride_tricks.sliding_window_view(filled, 51)
            vol[50:] = win.std(axis=1)
        self.vol = vol
        H = self.horizon
        # Per-window bucket + tercile (tercile from expanding quantiles).
        self._bucket = np.full(n, -1, dtype=int)
        self._terc = np.full(n, -1, dtype=int)
        self._fwd = np.full(n, np.nan)
        q1 = q2 = None
        for j in range(n):
            if j % _REFRESH == 0 or q1 is None:
                hist = vol[:j + 1]
                hist = hist[np.isfinite(hist)]
                if len(hist) >= 60:
                    q1, q2 = np.quantile(hist, [1 / 3, 2 / 3])
            if np.isfinite(vol[j]) and vol[j] > 0 and q1 is not None:
                self._terc[j] = 0 if vol[j] <= q1 else (1 if vol[j] <= q2 else 2)
            if j + H < n and np.isfinite(vol[j]) and vol[j] > 0:
                fwd = float(np.log(close[j + H] / close[j]))
                self._fwd[j] = fwd
                self._bucket[j] = bucket_index(fwd, vol[j] * np.sqrt(H))
        # Prefix counts/sums per tercile: pref[m] covers windows j < m.
        self._pref_count = np.zeros((n + 1, 3, 4), dtype=np.int64)
        self._pref_sum = np.zeros((n + 1, 3, 4))
        self._pref_sumsq = np.zeros((n + 1, 3, 4))
        for j in range(n):
            self._pref_count[j + 1] = self._pref_count[j]
            self._pref_sum[j + 1] = self._pref_sum[j]
            self._pref_sumsq[j + 1] = self._pref_sumsq[j]
            if self._bucket[j] >= 0 and self._terc[j] >= 0:
                t, b = int(self._terc[j]), int(self._bucket[j])
                self._pref_count[j + 1, t, b] += 1
                self._pref_sum[j + 1, t, b] += self._fwd[j]
                self._pref_sumsq[j + 1, t, b] += self._fwd[j] ** 2

    def _tercile_of(self, v: float, idx: int) -> int | None:
        hist = self.vol[:idx + 1]
        hist = hist[np.isfinite(hist)]
        if len(hist) < 60:
            return None
        q1, q2 = np.quantile(hist, [1 / 3, 2 / 3])
        return 0 if v <= q1 else (1 if v <= q2 else 2)

    def evaluate_at(self, index: int, current_vol: float | None) -> dict:
        H = self.horizon
        if current_vol is None or current_vol <= 0 or not np.isfinite(current_vol):
            return {"status": "insufficient_data", "reason": "current trailing volatility unavailable",
                    "horizon": H, "scenarios": None}
        terc = self._tercile_of(float(current_vol), index)
        if terc is None:
            return {"status": "insufficient_data", "reason": "insufficient vol history for tercile",
                    "horizon": H, "scenarios": None}
        m = max(0, index - H + 1)  # windows j < m all realized by index
        counts = self._pref_count[m, terc]
        total = int(counts.sum())
        if total < MIN_WINDOWS:
            return {"status": "insufficient_data",
                    "reason": f"only {total} conditioned realized windows (need ≥{MIN_WINDOWS})",
                    "horizon": H, "conditioned_windows": total, "scenarios": None}
        sums = self._pref_sum[m, terc]
        sumsqs = self._pref_sumsq[m, terc]
        scenarios = []
        for b, name in enumerate(SCENARIO_NAMES):
            c = int(counts[b])
            mean = float(sums[b] / c) if c else None
            var = float(sumsqs[b] / c - mean ** 2) if c and mean is not None else None
            scenarios.append({
                "scenario": name,
                "probability": round(c / total, 6),
                "count": c,
                "expected_log_return": round(mean, 6) if mean is not None else None,
                "std_log_return": round(float(np.sqrt(max(var, 0.0))), 6) if var is not None else None,
            })
        return {
            "status": "ok",
            "horizon": H,
            "sigma_h": round(float(current_vol * np.sqrt(H)), 6),
            "vol_tercile": int(terc),
            "conditioned_windows": total,
            "method": "empirical conditioned bucket frequencies (same vol tercile, outcomes realized ≤ decision bar)",
            "scenarios": scenarios,
        }

    def realized_bucket(self, index: int) -> tuple[str | None, float | None]:
        """Bucket of the forward-H outcome starting at index (evaluation only)."""
        if index < 0 or index >= len(self.rows) or self._bucket[index] < 0:
            return None, None
        return SCENARIO_NAMES[int(self._bucket[index])], float(self._fwd[index])
