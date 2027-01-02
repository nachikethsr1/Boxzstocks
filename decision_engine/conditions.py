"""MarketConditionClassifier (V1.6 §5, Stage 2).

Rule-defined regime labels from a feature snapshot, evaluated in a fixed
priority order. Labels are descriptive heuristics on stored data — not
verified real regimes, and never trained on the collapsed V1.2 head.
"""

from __future__ import annotations


def classify_condition(snapshot: dict) -> dict:
    v = snapshot.get("values") or {}
    if not snapshot.get("warmup_complete"):
        return {"label": "insufficient_data", "evidence": {
            "missing_required": snapshot.get("required_missing")},
            "note": "warm-up incomplete — no condition asserted"}
    vol_pct = v.get("vol_percentile_250")
    adx = v.get("adx_14")
    dist50 = v.get("sma_distance_50")
    mom50 = v.get("momentum_50")
    rsi = v.get("rsi_14")
    dd = v.get("drawdown_from_peak_252")

    def lab(label, note):
        return {"label": label, "evidence": {
            "vol_percentile_250": vol_pct, "adx_14": adx, "sma_distance_50": dist50,
            "momentum_50": mom50, "rsi_14": rsi, "drawdown_from_peak_252": dd}, "note": note}

    if vol_pct is not None and vol_pct >= 0.90:
        return lab("high_volatility_stress", "trailing vol in top decile of its own 250-bar history")
    if vol_pct is not None and vol_pct <= 0.10:
        return lab("low_volatility", "trailing vol in bottom decile of its own 250-bar history")
    if dist50 is not None and mom50 is not None and rsi is not None:
        if dist50 > 0.15 or rsi > 75:
            return lab("overextended_up", "price far above long average and/or RSI extreme — chasing risk")
        if dist50 < -0.15 or rsi < 25:
            return lab("overextended_down", "price far below long average and/or RSI extreme")
    if adx is not None and adx >= 25 and dist50 is not None and mom50 is not None:
        if dist50 > 0 and mom50 > 0:
            return lab("trending_up", "ADX≥25 with price above SMA50 and positive 50-bar momentum")
        if dist50 < 0 and mom50 < 0:
            return lab("trending_down", "ADX≥25 with price below SMA50 and negative 50-bar momentum")
    if adx is not None and adx < 20:
        return lab("ranging", "ADX<20 — no dominant trend strength")
    return lab("mixed", "trend/momentum evidence does not align into a single regime")
