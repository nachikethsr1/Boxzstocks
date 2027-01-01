"""Forecast evaluation: accuracy, Brier score, calibration — reported honestly.

Probabilities are only scored when they were actually issued
(non-null). Calibration uses confidence bins over the predicted
(argmax) class probability; the ECE is the count-weighted mean
|bin accuracy - bin mean confidence|. A climatology baseline
(constant overall outcome frequencies) provides the Brier reference.
Insufficient-evidence forecasts are counted, never scored as correct.
"""

from __future__ import annotations

import numpy as np

from event_intelligence.event_memory.store import EventStore

OUTCOMES = ("upward", "downward", "sideways")


def _evaluate_events(events: list[dict]) -> dict:
    scored = []
    for e in events:
        probs = e["forecast"].get("direction_probabilities")
        outcome = e["resolution"].get("actual_outcome")
        if probs and outcome in OUTCOMES:
            scored.append((probs, outcome))
    n_insufficient = sum(
        1 for e in events if not e["forecast"].get("direction_probabilities")
    )
    if not scored:
        return {
            "resolved_events": len(events),
            "scored_events": 0,
            "insufficient_evidence_events": n_insufficient,
            "accuracy": None,
            "brier_score": None,
            "climatology_brier_score": None,
            "calibration_error": None,
            "reliability_bins": [],
            "note": "No scored (probability-bearing, resolved) events in this slice.",
        }
    correct = 0
    brier_sum = 0.0
    outcome_counts = {o: 0 for o in OUTCOMES}
    bins: dict[int, dict] = {}
    for probs, outcome in scored:
        outcome_counts[outcome] += 1
        pred = max(probs.items(), key=lambda kv: kv[1])
        is_correct = pred[0] == outcome
        correct += int(is_correct)
        brier_sum += sum((probs.get(o, 0.0) - (1.0 if o == outcome else 0.0)) ** 2 for o in OUTCOMES)
        conf = float(pred[1])
        b = min(int(conf * 10), 9)
        bucket = bins.setdefault(b, {"count": 0, "correct": 0, "confidence_sum": 0.0})
        bucket["count"] += 1
        bucket["correct"] += int(is_correct)
        bucket["confidence_sum"] += conf
    n = len(scored)
    total = sum(outcome_counts.values())
    clim = {o: outcome_counts[o] / total for o in OUTCOMES} if total else {}
    clim_brier = 0.0
    for _, outcome in scored:
        clim_brier += sum((clim.get(o, 0.0) - (1.0 if o == outcome else 0.0)) ** 2 for o in OUTCOMES)
    reliability = []
    ece = 0.0
    for b in sorted(bins):
        bucket = bins[b]
        acc = bucket["correct"] / bucket["count"]
        mean_conf = bucket["confidence_sum"] / bucket["count"]
        ece += bucket["count"] * abs(acc - mean_conf)
        reliability.append({
            "confidence_bin": f"{b / 10:.1f}-{(b + 1) / 10:.1f}",
            "count": bucket["count"],
            "mean_confidence": float(mean_conf),
            "accuracy": float(acc),
        })
    return {
        "resolved_events": len(events),
        "scored_events": n,
        "insufficient_evidence_events": n_insufficient,
        "accuracy": float(correct / n),
        "brier_score": float(brier_sum / n),
        "climatology_brier_score": float(clim_brier / n),
        "calibration_error": float(ece / n),
        "reliability_bins": reliability,
        "outcome_distribution": outcome_counts,
        "note": (
            "Measured on synthetic data. Brier < climatology would indicate skill "
            "over constant frequencies; higher means the probabilities are worse than climatology."
        ),
    }


def evaluate_events(store: EventStore, asset_id: str | None = None, horizon: str | None = None) -> dict:
    events = store.list_events(asset_id=asset_id, status="resolved", horizon=horizon, limit=1000000)
    overall = _evaluate_events(events)
    per_horizon = {}
    for h in ("1h", "4h", "24h", "1w"):
        h_events = [e for e in events if e["forecast"].get("horizon") == h]
        per_horizon[h] = _evaluate_events(h_events)
    active = store.list_events(asset_id=asset_id, status="monitoring", limit=1000000) + \
        store.list_events(asset_id=asset_id, status="developing", limit=1000000)
    return {
        "asset_id": asset_id,
        "horizon_filter": horizon,
        "overall": overall,
        "per_horizon": per_horizon,
        "active_events": len(active),
        "data_origin": "synthetic",
        "notice": "Event probabilities are empirical bucket frequencies from synthetic data — not reliable real-world probabilities.",
    }


def evaluate_and_store(store: EventStore, asset_id: str | None = None) -> dict:
    report = evaluate_events(store, asset_id=asset_id)
    scope = f"asset:{asset_id}" if asset_id else "all_assets"
    store.save_evaluation_summary(scope, asset_id, None, report)
    return report
