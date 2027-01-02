"""Decision analyst intents (V1.6 §12, Stage 8).

Extends the V1.5 evidence-based analyst pattern: answers are composed only
from stored decision records, replay evaluations and model evaluations,
with citations. Missing evidence → explicit inconclusive/unavailable.
"""

from __future__ import annotations


def _pct(x, digits=2):
    return f"{x * 100:.{digits}f}%" if isinstance(x, (int, float)) and x is not None else "n/a"


def answer_decision_question(question: str, context: dict) -> dict | None:
    """Return an answer dict if the question matches a decision intent,
    else None (caller falls back to the general research analyst)."""
    q = question.lower()
    decisions = context.get("decisions") or []
    replays = context.get("replays") or []
    latest = decisions[0] if decisions else None
    citations: list[dict] = []
    evidence: list[str] = []

    def cite(kind, cid, detail=""):
        citations.append({"kind": kind, "id": cid, "detail": detail})

    def result(status, answer):
        return {"status": status, "question": question, "answer": answer,
                "evidence": evidence, "citations": citations,
                "limitations": ["Hypothetical research labels on stored data — not transactions or advice.",
                                "Answers cite only stored decision/replay/model records."],
                "data_origin_note": "All numbers from stored V1.6 decision records with dataset hashes."}

    if "why" in q and ("wait" in q or "hold" in q or "sell" in q or "buy" in q or "decision" in q):
        if not latest:
            return result("unavailable", "No stored decisions yet — run a replay or a live evaluation first; "
                                         "the analyst will not invent a rationale.")
        cite("decision", latest["decision_id"], f"{latest['decision']} at ts {latest['ts']}")
        exp = latest.get("explanation") or {}
        why = exp.get("why") or {}
        reasons = "; ".join(why.get("policy_reasons") or []) or "see stored explanation"
        return result("answered",
                      f"The latest stored decision is {latest['decision']} (score {latest.get('score'):+.3f}, "
                      f"uncertainty {latest.get('uncertainty'):.3f}, condition {latest.get('condition')}). "
                      f"Policy reasons: {reasons}. "
                      f"Supporting votes: {len(why.get('supporting_votes') or [])}, "
                      f"conflicting votes: {len(why.get('conflicting_votes') or [])}.")
    if "changed" in q or "change" in q:
        if len(decisions) < 2:
            return result("inconclusive", "Fewer than two stored decisions — a decision change cannot be analysed yet.")
        cur, prev = decisions[0], decisions[1]
        cite("decision", cur["decision_id"], f"{cur['decision']} at {cur['ts']}")
        cite("decision", prev["decision_id"], f"{prev['decision']} at {prev['ts']}")
        exp = cur.get("explanation") or {}
        changes = exp.get("changed_vs_previous") or []
        top = ", ".join(f"{c['feature']} {c['from']}→{c['to']}" for c in changes[:3]) or "no snapshot delta stored"
        return result("answered",
                      f"The decision changed from {prev['decision']} (ts {prev['ts']}) to {cur['decision']} "
                      f"(ts {cur['ts']}). Largest feature changes since the previous snapshot: {top}. "
                      f"Reasons: {'; '.join((exp.get('why') or {}).get('policy_reasons') or [])}.")
    if "disagree" in q or "conflict" in q:
        if not latest:
            return result("unavailable", "No stored decisions to inspect for indicator disagreement.")
        cite("decision", latest["decision_id"], latest["decision"])
        why = (latest.get("explanation") or {}).get("why") or {}
        conf = why.get("conflicting_votes") or []
        if not conf:
            return result("answered", f"In the latest decision ({latest['decision']}), no vote opposed the outcome "
                                      f"(conflict share {latest.get('uncertainty')}).")
        names = ", ".join(f"{v['source']} ({v['vote']:+.2f})" for v in conf)
        return result("answered", f"Indicators that disagreed with the latest {latest['decision']} decision: {names}. "
                                  "Their weight is included in the uncertainty estimate.")
    if "outperform" in q or "baseline" in q:
        if not replays:
            return result("inconclusive", "No completed replay is stored, so no baseline comparison can be quoted.")
        r = replays[0]
        cite("replay", r["replay_id"], f"{r.get('symbol')} {r.get('timeframe')}")
        acct = (r.get("metrics") or {}).get("accounting") or {}
        ev = (r.get("metrics") or {}).get("evaluation") or {}
        return result("answered",
                      f"Latest replay ({r['replay_id']}): simulated decision-position return "
                      f"{_pct(acct.get('total_return'))} vs buy-and-hold benchmark "
                      f"{_pct(acct.get('benchmark_buy_and_hold_return'))} under identical costs; "
                      f"directional accuracy {ev.get('directional_accuracy')} over {ev.get('directional_n')} "
                      f"BUY/SELL decisions. Directional accuracy is not profitability — judge by the "
                      f"accounting line, and remember this is synthetic-data simulation.")
    if "poor" in q or "worst" in q or "condition" in q:
        if not replays:
            return result("inconclusive", "No replay evaluation is stored; per-condition accuracy is unavailable.")
        r = replays[0]
        cite("replay", r["replay_id"], "per-condition accuracy")
        ev = (r.get("metrics") or {}).get("evaluation") or {}
        by = ev.get("accuracy_by_condition") or {}
        if not by:
            return result("inconclusive", "The latest replay has no per-condition directional samples.")
        worst = min(by.items(), key=lambda kv: kv[1]["accuracy"])
        best = max(by.items(), key=lambda kv: kv[1]["accuracy"])
        return result("answered",
                      f"By market condition (latest replay): worst directional accuracy in "
                      f"{worst[0]} ({best[1]['accuracy'] if False else worst[1]['accuracy']}, n={worst[1]['n_directional']}); "
                      f"best in {best[0]} ({best[1]['accuracy']}, n={best[1]['n_directional']}). "
                      "Treat small-n conditions as unproven.")
    if "uncertain" in q or "reliab" in q or "calibrat" in q:
        if not replays:
            return result("inconclusive", "No replay is stored; calibration cannot be assessed from evidence.")
        r = replays[0]
        cite("replay", r["replay_id"], "calibration")
        ev = (r.get("metrics") or {}).get("evaluation") or {}
        bins = ev.get("confidence_calibration") or []
        scen = ev.get("scenario_calibration") or {}
        bin_txt = "; ".join(f"conf {b['mean_confidence']}→acc {b['accuracy']} (n={b['n']})" for b in bins[:4]) or "no bins"
        scen_txt = "; ".join(f"{k}: predicted {v['mean_predicted']} vs realized {v['realized_frequency']}"
                             for k, v in list(scen.items())[:4]) or "no scenario samples"
        return result("answered",
                      f"Confidence calibration (latest replay): {bin_txt}. Scenario calibration: {scen_txt}. "
                      f"Mean scenario Brier: {ev.get('scenario_brier_mean')}. "
                      "Where predicted and realized diverge, the uncertainty estimates are not reliable — "
                      "that is the measured answer, not a defect to hide.")
    if "perform" in q:
        if not replays:
            return result("inconclusive", "No completed replay is stored yet — run one from the Policy Laboratory.")
        r = replays[0]
        cite("replay", r["replay_id"], f"{r.get('symbol')} {r.get('timeframe')}")
        ev = (r.get("metrics") or {}).get("evaluation") or {}
        acct = (r.get("metrics") or {}).get("accounting") or {}
        return result("answered",
                      f"Latest replay ({r['replay_id']}): decisions {ev.get('decision_counts')}, "
                      f"directional accuracy {ev.get('directional_accuracy')} (n={ev.get('directional_n')}), "
                      f"buy precision {ev.get('buy_precision')}, simulated-position return "
                      f"{_pct(acct.get('total_return'))} vs benchmark {_pct(acct.get('benchmark_buy_and_hold_return'))}, "
                      f"max drawdown {_pct(acct.get('max_drawdown'))}. Historical simulated performance does not "
                      "imply future results.")
    return None
