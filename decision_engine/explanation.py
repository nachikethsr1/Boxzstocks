"""DecisionExplanationBuilder (V1.6 §5, Stage 3).

Builds the structured, human-readable rationale for one decision from the
snapshot, votes, condition, scenarios and (optionally) the previous
snapshot. Deterministic templates over measured values only — the builder
cannot invent numbers, and invalidation statements are computed by
counterfactual vote removal, not prose invention.
"""

from __future__ import annotations


def _top_changes(prev: dict | None, cur: dict) -> list[dict]:
    if not prev:
        return []
    pv, cv = prev.get("values") or {}, cur.get("values") or {}
    changes = []
    for k in cv:
        a, b = pv.get(k), cv.get(k)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            changes.append({"feature": k, "from": round(float(a), 6), "to": round(float(b), 6),
                            "delta": round(float(b) - float(a), 6)})
    changes.sort(key=lambda c: abs(c["delta"]), reverse=True)
    return changes[:5]


def _counterfactuals(scored: dict, policy: dict) -> list[str]:
    """Which single vote removals would flip the threshold outcome?"""
    score = float(scored["score"])
    votes = scored.get("votes") or []
    total_w = sum(v["weight"] for v in votes if v["vote"] is not None) or 1.0
    out = []
    buy_t = float(policy.get("buy_threshold", 0.45))
    sell_t = float(policy.get("sell_threshold", 0.45))
    for v in votes:
        if v["vote"] is None:
            continue
        rest = [x for x in votes if x is not v and x["vote"] is not None]
        wsum = sum(x["weight"] for x in rest) or 1.0
        s_wo = sum(x["weight"] * x["vote"] for x in rest) / wsum
        if score >= buy_t and s_wo < buy_t:
            out.append(f"without the {v['source']} vote ({v['vote']:+.2f}) the score would fall "
                       f"to {s_wo:+.3f} < buy threshold {buy_t} — that evidence is load-bearing")
        elif score <= -sell_t and s_wo > -sell_t:
            out.append(f"without the {v['source']} vote ({v['vote']:+.2f}) the score would rise "
                       f"to {s_wo:+.3f} > −sell threshold — that evidence is load-bearing")
    return out


def build_explanation(decision: str, snapshot: dict, scored: dict, condition: dict,
                      scenarios: dict | None, policy_reasons: list[str],
                      previous_snapshot: dict | None = None, policy: dict | None = None) -> dict:
    v = snapshot.get("values") or {}
    votes = scored.get("votes") or []
    supporting = [x for x in votes if x["vote"] is not None and
                  ((decision in ("BUY", "HOLD") and x["vote"] > 0) or (decision == "SELL" and x["vote"] < 0))]
    conflicting = [x for x in votes if x["vote"] is not None and
                   ((decision in ("BUY", "HOLD") and x["vote"] < 0) or (decision == "SELL" and x["vote"] > 0))]
    observed = {
        "close": v.get("close"), "ts": snapshot.get("ts"),
        "momentum_50": v.get("momentum_50"), "sma_distance_50": v.get("sma_distance_50"),
        "rsi_14": v.get("rsi_14"), "adx_14": v.get("adx_14"),
        "vol_annualised_50": v.get("vol_annualised_50"),
        "vol_percentile_250": v.get("vol_percentile_250"),
        "drawdown_from_peak_252": v.get("drawdown_from_peak_252"),
        "condition": condition.get("label"),
    }
    scen_text = "unavailable (insufficient conditioned history)"
    if scenarios and scenarios.get("status") == "ok":
        parts = [f"{s['scenario']} {s['probability'] * 100:.1f}%" for s in scenarios["scenarios"]]
        scen_text = (f"over {scenarios['horizon']} bars (empirical, same-vol-tercile, "
                     f"n={scenarios['conditioned_windows']}): " + ", ".join(parts))
    invalidation = _counterfactuals(scored, policy or {})
    if decision == "BUY":
        invalidation.append("a score falling below the buy threshold (e.g. momentum/trend reversal) invalidates entry")
    elif decision == "SELL":
        invalidation.append("a score rising above −sell threshold (trend/momentum recovery) invalidates exit")
    elif decision == "WAIT":
        invalidation.append("fresh complete data plus a score crossing the relevant threshold would change this WAIT")
    text = (
        f"Decision {decision} at {snapshot.get('ts')} for {snapshot.get('instrument')}: "
        f"score {scored.get('score'):+.3f}, confidence {scored.get('confidence'):.3f}, "
        f"uncertainty {scored.get('uncertainty'):.3f} (conflict share {scored.get('conflict_share'):.2f}). "
        f"Condition: {condition.get('label')}. "
        + " ".join(policy_reasons)
        + f" Scenarios: {scen_text}."
    )
    return {
        "observed": observed,
        "changed_vs_previous": _top_changes(previous_snapshot, snapshot),
        "why": {
            "policy_reasons": policy_reasons,
            "supporting_votes": supporting,
            "conflicting_votes": conflicting,
            "condition_evidence": condition.get("evidence"),
            "condition_note": condition.get("note"),
        },
        "alternatives": scenarios,
        "uncertainty_rationale": scored.get("method"),
        "invalidation": invalidation,
        "text": text,
        "disclaimer": "Hypothetical research label on stored data — not a transaction, not advice, no profit claim.",
    }
