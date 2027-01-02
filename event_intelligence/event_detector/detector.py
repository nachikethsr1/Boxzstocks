"""Event detector: causal evidence extraction from the observation prefix.

At bar t the detector sees only bars <= t. Every detection carries the
triggering evidence (metric, value, threshold). Interpretations are
possibilities, never certainties — a sharp decline is NOT automatically a
"recovery" unless stabilisation evidence exists.
"""

from __future__ import annotations

import numpy as np

from asset_intelligence.historical_analyzer.analyzer import REGIME_CLASSES, regime_label

MIN_BARS = 120
VOL_WINDOW = 20
BASELINE_WINDOW = 250


def _trailing_sigma(log_ret_prefix: np.ndarray, horizon: int) -> float:
    window = log_ret_prefix[-BASELINE_WINDOW:]
    sigma1 = float(window.std()) if len(window) >= 20 else 0.0
    return sigma1 * float(np.sqrt(horizon))


class EventDetector:
    def detect_at(self, closes: np.ndarray, highs: np.ndarray, lows: np.ndarray,
                  volumes: np.ndarray, t: int) -> list[dict]:
        """Detections at bar ``t`` using only data[:t+1]."""
        if t + 1 < MIN_BARS:
            return [{
                "event_type": "insufficient_evidence",
                "direction_hint": "neutral",
                "strength": 0.0,
                "evidence": [{
                    "metric": "bars_available",
                    "value": float(t + 1),
                    "threshold": float(MIN_BARS),
                    "description": f"Only {t + 1} bars available (< {MIN_BARS} required).",
                }],
            }]
        c = closes[: t + 1]
        v = volumes[: t + 1]
        log_ret = np.diff(np.log(c))
        def ret(bars: int) -> float:
            return float(np.log(c[-1] / c[-1 - bars])) if len(c) > bars else 0.0

        r6, r12, r48, r240 = ret(6), ret(12), ret(48), ret(240)
        sigma12 = _trailing_sigma(log_ret, 12)
        sigma48 = _trailing_sigma(log_ret, 48)
        # Rolling 20-bar volatility over the trailing baseline window only
        # (vectorised via cumulative sums; identical values to a full series).
        tail = log_ret[-(BASELINE_WINDOW + VOL_WINDOW) :]
        if len(tail) >= VOL_WINDOW:
            cs = np.concatenate([[0.0], np.cumsum(tail)])
            cs2 = np.concatenate([[0.0], np.cumsum(tail**2)])
            w = VOL_WINDOW
            m = (cs[w:] - cs[:-w]) / w
            var = (cs2[w:] - cs2[:-w]) / w - m**2
            vol20_series = np.sqrt(np.maximum(var, 0.0))
        else:
            vol20_series = np.array([])
        vol20_now = float(vol20_series[-1]) if len(vol20_series) else 0.0
        vol_baseline = float(np.median(vol20_series)) if len(vol20_series) >= 30 else 0.0
        sma50 = float(c[-50:].mean())
        vol_med100 = float(np.median(v[-100:])) if len(v) >= 100 else 0.0
        vol_ratio = float(v[-1] / vol_med100) if vol_med100 > 0 else 0.0
        range_now = float((highs[t] - lows[t]) / closes[t])
        # Prefix-relative slice ONLY (bars <= t). Never index from the end of
        # the full arrays — that would peek at future bars (leakage).
        lo = max(0, t - 99)
        rng_med = float(np.median((highs[lo : t + 1] - lows[lo : t + 1]) / closes[lo : t + 1])) if t >= 100 else 0.0

        detections: list[dict] = []

        def add(event_type, hint, strength, evidence):
            detections.append({
                "event_type": event_type,
                "direction_hint": hint,
                "strength": float(min(abs(strength), 10.0)),
                "evidence": evidence,
            })

        if vol_baseline > 0 and vol20_now > 2.2 * vol_baseline:
            add("unusual_volatility", "neutral", vol20_now / vol_baseline, [{
                "metric": "rolling_volatility_ratio", "value": vol20_now / vol_baseline,
                "threshold": 2.2, "description": "20-bar volatility > 2.2× trailing median volatility.",
            }])
        if vol_ratio > 3.0:
            add("unusual_volume", "neutral", vol_ratio, [{
                "metric": "volume_ratio_to_median100", "value": vol_ratio,
                "threshold": 3.0, "description": "Volume > 3× trailing 100-bar median volume.",
            }])
        if sigma12 > 0 and r12 > 1.8 * sigma12 and c[-1] > sma50:
            add("possible_upward_movement", "upward", r12 / sigma12, [
                {"metric": "return_12bar_z", "value": r12 / sigma12, "threshold": 1.8,
                 "description": "12-bar return exceeds 1.8× trailing 12-bar sigma and price is above SMA50."},
                {"metric": "price_vs_sma50_pct", "value": float(c[-1] / sma50 - 1.0), "threshold": 0.0,
                 "description": "Price above 50-bar moving average."},
            ])
        if sigma12 > 0 and r12 < -1.8 * sigma12 and c[-1] < sma50:
            add("possible_downward_movement", "downward", r12 / sigma12, [
                {"metric": "return_12bar_z", "value": r12 / sigma12, "threshold": -1.8,
                 "description": "12-bar return below -1.8× trailing sigma and price below SMA50."},
            ])
            if sigma48 > 0 and r48 < -2.0 * sigma48 and r12 < 0:
                add("possible_continuation_decline", "downward", r48 / sigma48, [
                    {"metric": "return_48bar_z", "value": r48 / sigma48, "threshold": -2.0,
                     "description": "48-bar decline also exceeds 2× sigma48 and the last 12 bars remain negative."},
                ])
        # Recovery requires decline THEN stabilisation evidence.
        stabilising = bool(len(c) >= 4 and c[-1] > c[-4])
        if sigma48 > 0 and r48 < -1.5 * sigma48 and sigma12 > 0 and r12 > 0.8 * sigma12 and stabilising:
            add("possible_recovery", "upward", r12 / sigma12, [
                {"metric": "return_48bar_z", "value": r48 / sigma48, "threshold": -1.5,
                 "description": "Preceding 48-bar decline exceeds 1.5× sigma48."},
                {"metric": "return_12bar_z", "value": r12 / sigma12, "threshold": 0.8,
                 "description": "Last 12 bars rebounding > 0.8× sigma12 with rising last closes (stabilisation)."},
            ])
        if sigma48 > 0 and abs(r48) < 0.35 * sigma48 and vol_baseline > 0 and vol20_now < 0.7 * vol_baseline:
            add("possible_sideways_movement", "sideways", 1.0, [
                {"metric": "return_48bar_z", "value": r48 / sigma48, "threshold": 0.35,
                 "description": "|48-bar return| small relative to sigma48 and volatility contracting."},
            ])
        # Regime change vs 48 bars ago (same documented heuristic).
        if len(c) > 80:
            def label_at(end_idx: int) -> int:
                r20 = float(np.log(c[end_idx] / c[end_idx - 20]))
                seg = np.diff(np.log(c[max(0, end_idx - 20) : end_idx + 1]))
                return regime_label(r20, float(seg.std()) * 5.0 if len(seg) else 0.0)
            now_label = label_at(t)
            then_label = label_at(t - 48)
            if now_label != then_label and REGIME_CLASSES[now_label] in (
                "TRENDING_UP", "TRENDING_DOWN", "HIGH_VOLATILITY",
            ):
                add("regime_change", "neutral", 1.0, [
                    {"metric": "synthetic_heuristic_regime", "value": REGIME_CLASSES[now_label],
                     "threshold": REGIME_CLASSES[then_label],
                     "description": f"Heuristic regime changed {REGIME_CLASSES[then_label]} -> {REGIME_CLASSES[now_label]}."},
                ])
        if rng_med > 0 and range_now > 2.5 * rng_med:
            add("unusual_volatility", "neutral", range_now / rng_med, [
                {"metric": "candle_range_ratio", "value": range_now / rng_med, "threshold": 2.5,
                 "description": "Latest candle range > 2.5× trailing median range."},
            ])
        if not detections:
            detections.append({
                "event_type": "insufficient_evidence",
                "direction_hint": "neutral",
                "strength": 0.0,
                "evidence": [{
                    "metric": "detector_rules", "value": 0.0, "threshold": 1.0,
                    "description": "No causal rule fired at this bar; evidence is insufficient for a directional interpretation.",
                }],
            })
        return detections


def momentum_bucket(closes: np.ndarray, t: int) -> str:
    """Causal context bucket for empirical probability lookup (data <= t)."""
    if t < 48:
        return "flat"
    c = closes[max(0, t - 299) : t + 1]  # trailing window only; still causal
    log_ret = np.diff(np.log(c))[-250:]
    sigma48 = float(log_ret.std()) * float(np.sqrt(48)) if len(log_ret) >= 20 else 0.0
    r48 = float(np.log(c[-1] / c[-49]))
    if sigma48 <= 0:
        return "flat"
    z = r48 / sigma48
    if z > 1.0:
        return "strong_up"
    if z > 0.25:
        return "up"
    if z < -1.0:
        return "strong_down"
    if z < -0.25:
        return "down"
    return "flat"
