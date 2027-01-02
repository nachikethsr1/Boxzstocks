"""DecisionScorer + DecisionPolicy + explanation inputs (V1.6 §5, Stage 3).

The scorer combines seven independent evidence votes (trend, momentum,
MACD, RSI, breakout, volume confirmation, cross-asset context) into a
score in [-1, 1] with explicit disagreement/uncertainty accounting. No
single indicator decides. The policy maps (state, score, guards) to a
decision label under an explicit state machine:

    NO_POSITION ──BUY──▶ SIMULATED_POSITION_OPEN ──SELL──▶ NO_POSITION
    errors/incomplete warm-up ──▶ INSUFFICIENT_DATA (exits to NO_POSITION when warm)
    configured observation-only mode ──▶ OBSERVATION_ONLY (never proposes entries)

Guards (documented): BUY is suppressed when overextended_up (chasing),
SELL suppressed when overextended_down (capitulation), entries suppressed
in extreme-volatility percentiles. Price falling alone never triggers BUY:
the RSI contrarian vote is deliberately weak (weight 0.10, vote ≤ +0.3)
and cannot cross the buy threshold by itself.
"""

from __future__ import annotations

import math

STATES = ("NO_POSITION", "SIMULATED_POSITION_OPEN", "INSUFFICIENT_DATA", "OBSERVATION_ONLY")
DECISIONS = ("BUY", "SELL", "HOLD", "WAIT")

DEFAULT_POLICY = {
    "buy_threshold": 0.45,
    "sell_threshold": 0.45,
    "horizon": 12,
    "observation_only": False,
    "max_vol_percentile_for_entry": 0.95,
    "overextension_distance": 0.15,
    "model_version": "rule-policy-1.6.0",
    "policy_version": "1.6.0",
}


def _clamp(x, lo=-1.0, hi=1.0):
    return max(lo, min(hi, float(x)))


def _sign(x):
    return 1.0 if x > 0 else (-1.0 if x < 0 else 0.0)


def score_snapshot(snapshot: dict) -> dict:
    v = snapshot.get("values") or {}
    vol = v.get("rolling_vol_50")
    votes: list[dict] = []

    def add(name, weight, vote, detail):
        votes.append({"source": name, "weight": weight,
                      "vote": None if vote is None else round(float(vote), 4), "detail": detail})

    # Trend
    adx, dist50 = v.get("adx_14"), v.get("sma_distance_50")
    if adx is None or dist50 is None or adx < 15:
        add("trend", 0.25, 0.0, f"ADX {adx} too weak to assert trend" if adx is not None else "missing")
    else:
        add("trend", 0.25, _sign(dist50) * min(1.0, adx / 25.0),
            f"SMA50 distance {dist50:+.3f}, ADX {adx:.1f}")
    # Momentum
    mom20 = v.get("momentum_20")
    if mom20 is None or not vol:
        add("momentum", 0.20, 0.0, "momentum/vol unavailable")
    else:
        add("momentum", 0.20, _clamp(mom20 / (2.0 * vol * math.sqrt(20))),
            f"20-bar momentum {mom20:+.3f} vs 2σ band {2.0 * vol * math.sqrt(20):.3f}")
    # MACD
    macd, msig, atr = v.get("macd"), v.get("macd_signal"), v.get("atr_14")
    if macd is None or msig is None:
        add("macd", 0.15, 0.0, "MACD unavailable (warm-up)")
    else:
        scale = atr if atr and atr > 0 else (abs(macd) + 1e-9)
        add("macd", 0.15, _clamp((macd - msig) / scale) * 0.8 + _sign(macd) * 0.2,
            f"MACD {macd:+.4f} vs signal {msig:+.4f}")
    # RSI (deliberately weak contrarian component)
    rsi = v.get("rsi_14")
    if rsi is None:
        add("rsi", 0.10, 0.0, "RSI unavailable")
    elif rsi > 80:
        add("rsi", 0.10, -1.0, f"RSI {rsi:.0f} extreme overbought")
    elif rsi > 70:
        add("rsi", 0.10, -0.6, f"RSI {rsi:.0f} overbought")
    elif rsi >= 55:
        add("rsi", 0.10, 0.6, f"RSI {rsi:.0f} in healthy up momentum zone")
    elif rsi >= 45:
        add("rsi", 0.10, 0.2 * _sign(dist50 or 0), f"RSI {rsi:.0f} neutral, follows trend sign")
    elif rsi >= 30:
        add("rsi", 0.10, -0.3, f"RSI {rsi:.0f} soft")
    else:
        add("rsi", 0.10, 0.3, f"RSI {rsi:.0f} oversold — weak contrarian vote only (cannot trigger BUY alone)")
    # Breakout
    dhi, dlo = v.get("distance_to_high_20"), v.get("distance_to_low_20")
    if dhi is not None and dhi >= 0:
        add("breakout", 0.15, 1.0, "close at/above trailing 20-bar high")
    elif dlo is not None and dlo <= 0:
        add("breakout", 0.15, -1.0, "close at/below trailing 20-bar low")
    else:
        add("breakout", 0.15, 0.0, "inside trailing 20-bar range")
    # Volume confirmation
    relvol = v.get("relative_volume_20")
    if relvol is not None and relvol >= 1.5 and mom20 is not None:
        add("volume", 0.05, _sign(mom20) * 0.8, f"relative volume {relvol:.2f} confirms momentum direction")
    else:
        add("volume", 0.05, 0.0, f"relative volume {relvol} does not confirm")
    # Cross-asset context
    cross = snapshot.get("cross_context") or {}
    ew = cross.get("ew_return_12")
    if ew is None or not vol:
        add("cross_asset", 0.10, 0.0, "no cross-asset context available")
    else:
        add("cross_asset", 0.10, _clamp(ew / (2.0 * vol * math.sqrt(12))),
            f"equal-weighted universe 12-bar return {ew:+.4f}")

    usable = [x for x in votes if x["vote"] is not None]
    wsum = sum(x["weight"] for x in usable) or 1.0
    score = sum(x["weight"] * x["vote"] for x in usable) / wsum
    # Disagreement: share of weight opposing the final sign.
    opposing = sum(x["weight"] for x in usable
                   if (score > 0 and x["vote"] < 0) or (score < 0 and x["vote"] > 0))
    conflict_share = opposing / wsum
    vol_pct = v.get("vol_percentile_250")
    uncertainty = 0.15 + 0.50 * conflict_share
    if vol_pct is not None and vol_pct >= 0.90:
        uncertainty += 0.20
    uncertainty = max(0.05, min(0.95, uncertainty))
    confidence = max(0.0, min(1.0, abs(score) * (1.0 - 0.5 * uncertainty)))
    return {
        "score": round(float(score), 4),
        "confidence": round(float(confidence), 4),
        "uncertainty": round(float(uncertainty), 4),
        "conflict_share": round(float(conflict_share), 4),
        "votes": votes,
        "method": "weighted vote average over 7 independent evidence sources; "
                  "uncertainty = 0.15 + 0.5×conflict share (+0.20 in top-decile vol)",
    }


def validate_policy(policy: dict | None) -> dict:
    cfg = dict(DEFAULT_POLICY)
    for k, val in (policy or {}).items():
        if k not in cfg:
            raise ValueError(f"unknown policy key {k!r}; allowed: {sorted(cfg)}")
        cfg[k] = val
    for k in ("buy_threshold", "sell_threshold"):
        if not (0 < float(cfg[k]) <= 1.0):
            raise ValueError(f"{k} must be in (0, 1]")
    if int(cfg["horizon"]) < 1:
        raise ValueError("horizon must be >= 1")
    if not (0 < float(cfg["max_vol_percentile_for_entry"]) <= 1.0):
        raise ValueError("max_vol_percentile_for_entry must be in (0, 1]")
    return cfg


def decide(state_before: str, scored: dict, snapshot: dict, condition: dict,
           policy: dict, observation_quality_ok: bool = True) -> dict:
    """Pure state-machine transition. Returns decision + state_after + reasons.
    Contradictory transitions are impossible by construction: SELL only from
    OPEN, BUY only from NO_POSITION/INSUFFICIENT_DATA, HOLD only from OPEN."""
    if state_before not in STATES:
        raise ValueError(f"unknown state {state_before!r}")
    cfg = validate_policy(policy)
    score = float(scored["score"])
    v = snapshot.get("values") or {}
    reasons: list[str] = []

    if cfg.get("observation_only"):
        return {"decision": "WAIT", "state_before": state_before,
                "state_after": "OBSERVATION_ONLY",
                "reasons": ["observation-only policy mode: entries/exits are never proposed"]}

    if not snapshot.get("warmup_complete") or not observation_quality_ok:
        why = []
        if not snapshot.get("warmup_complete"):
            why.append(f"feature warm-up incomplete (missing {snapshot.get('required_missing')})")
        if not observation_quality_ok:
            why.append("observation is stale/missing/closed — not fresh evidence")
        after = "SIMULATED_POSITION_OPEN" if state_before == "SIMULATED_POSITION_OPEN" else "INSUFFICIENT_DATA"
        return {"decision": "WAIT", "state_before": state_before, "state_after": after,
                "reasons": ["insufficient evidence: " + "; ".join(why)]}

    cond = condition.get("label")
    vol_pct = v.get("vol_percentile_250")
    dist50 = v.get("sma_distance_50") or 0.0
    rsi = v.get("rsi_14") or 50.0
    over_up = cond == "overextended_up" or dist50 > float(cfg["overextension_distance"]) or rsi > 80
    over_down = cond == "overextended_down" or dist50 < -float(cfg["overextension_distance"]) or rsi < 20
    vol_block = vol_pct is not None and vol_pct > float(cfg["max_vol_percentile_for_entry"])

    if state_before in ("NO_POSITION", "INSUFFICIENT_DATA"):
        if score >= float(cfg["buy_threshold"]):
            if over_up:
                reasons.append("BUY suppressed: overextended_up guard (do not chase extremes)")
                return {"decision": "WAIT", "state_before": state_before, "state_after": "NO_POSITION", "reasons": reasons}
            if vol_block:
                reasons.append("BUY suppressed: volatility percentile above policy limit (conditions unsuitable)")
                return {"decision": "WAIT", "state_before": state_before, "state_after": "NO_POSITION", "reasons": reasons}
            reasons.append(f"score {score:+.3f} ≥ buy threshold {cfg['buy_threshold']} from {state_before}")
            return {"decision": "BUY", "state_before": state_before,
                    "state_after": "SIMULATED_POSITION_OPEN", "reasons": reasons}
        reasons.append(f"score {score:+.3f} below buy threshold {cfg['buy_threshold']} — no entry evidence")
        return {"decision": "WAIT", "state_before": state_before, "state_after": "NO_POSITION", "reasons": reasons}

    # SIMULATED_POSITION_OPEN
    if score <= -float(cfg["sell_threshold"]):
        if over_down:
            reasons.append("SELL suppressed: overextended_down guard (do not capitulate into extremes)")
            return {"decision": "HOLD", "state_before": state_before,
                    "state_after": "SIMULATED_POSITION_OPEN", "reasons": reasons}
        reasons.append(f"score {score:+.3f} ≤ −sell threshold {cfg['sell_threshold']}")
        return {"decision": "SELL", "state_before": state_before, "state_after": "NO_POSITION", "reasons": reasons}
    if score < 0:
        reasons.append(f"score {score:+.3f} negative but above −sell threshold — evidence weakening, position maintained")
    else:
        reasons.append(f"score {score:+.3f} supports maintaining the simulated position")
    return {"decision": "HOLD", "state_before": state_before,
            "state_after": "SIMULATED_POSITION_OPEN", "reasons": reasons}
