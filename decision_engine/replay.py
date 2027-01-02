"""Historical replay + evaluation (V1.6 §9, Stage 6).

Strictly chronological: bar *i* is ingested as an observation, classified,
and (for fresh observations) decided upon using only snapshot features at
bar *i*. The future outcome (bar *i+H*) is attached afterwards as a
separate evaluation record — the decision record itself is immutable.
Reproducible: identical inputs + policy ⇒ identical decision IDs and
identical aggregate metrics (asserted in tests).

Simulated-position accounting reuses the V1.5 backtest core (`_run`) with
weights derived from decisions (BUY→1 until SELL→0; HOLD/WAIT keep state),
so costs/delay/band assumptions match V1.5 exactly.
"""

from __future__ import annotations

import hashlib
import json

import numpy as np

from decision_engine import MODEL_VERSION
from decision_engine.conditions import classify_condition
from decision_engine.explanation import build_explanation
from decision_engine.observations import ObservationProcessor, observation_from_candle
from decision_engine.scenarios import SCENARIO_NAMES, ScenarioEvaluator
from decision_engine.scoring import decide, score_snapshot, validate_policy
from decision_engine.snapshots import FeatureSnapshotBuilder
from decision_engine.store import decision_id
from research_engine.backtest import _run, validate_config
from research_engine.features import compute_features
from research_engine.risk import compute_risk_metrics
from research_engine.store import dataset_hash


def _scenario_brier(scenarios: dict | None, realized_bucket: str | None) -> float | None:
    if not scenarios or scenarios.get("status") != "ok" or realized_bucket is None:
        return None
    total = 0.0
    for s in scenarios["scenarios"]:
        y = 1.0 if s["scenario"] == realized_bucket else 0.0
        total += (float(s["probability"]) - y) ** 2
    return round(total, 6)


def evaluate_decisions(records: list[dict], horizon: int) -> dict:
    """Pure aggregation over decision+evaluation dicts (no persistence)."""
    counts: dict[str, int] = {}
    for r in records:
        counts[r["decision"]] = counts.get(r["decision"], 0) + 1
    directional = [r for r in records if r["decision"] in ("BUY", "SELL")
                   and r.get("realized_log_return") is not None]
    correct = []
    for r in directional:
        want_up = r["decision"] == "BUY"
        got_up = float(r["realized_log_return"]) > 0
        correct.append(want_up == got_up)
    tp = sum(1 for r, c in zip(directional, correct) if r["decision"] == "BUY" and c)
    fp = sum(1 for r, c in zip(directional, correct) if r["decision"] == "BUY" and not c)
    fn = sum(1 for r in records if r["decision"] != "BUY" and r.get("realized_log_return") is not None
             and float(r["realized_log_return"]) > 0)
    precision_buy = (tp / (tp + fp)) if (tp + fp) else None
    recall_buy = (tp / (tp + fn)) if (tp + fn) else None
    # Calibration: confidence deciles vs directional accuracy (BUY/SELL only).
    calib_bins = []
    edges = [i / 10 for i in range(11)]
    for lo, hi in zip(edges[:-1], edges[1:]):
        grp = [(r, c) for r, c in zip(directional, correct)
               if r.get("confidence") is not None and lo <= float(r["confidence"]) < hi]
        if grp:
            calib_bins.append({"bin": [lo, hi], "n": len(grp),
                               "mean_confidence": round(float(np.mean([r["confidence"] for r, _ in grp])), 4),
                               "accuracy": round(float(np.mean([1.0 if c else 0.0 for _, c in grp])), 4)})
    briers = [r["scenario_brier"] for r in records if r.get("scenario_brier") is not None]
    # Scenario calibration: mean predicted vs realized frequency per scenario.
    scen_calib = {}
    evald = [r for r in records if r.get("scenarios") and r["scenarios"].get("status") == "ok"
             and r.get("realized_bucket")]
    for name in SCENARIO_NAMES:
        preds, hits = [], []
        for r in evald:
            for s in r["scenarios"]["scenarios"]:
                if s["scenario"] == name:
                    preds.append(float(s["probability"]))
                    hits.append(1.0 if r["realized_bucket"] == name else 0.0)
        if preds:
            scen_calib[name] = {"n": len(preds), "mean_predicted": round(float(np.mean(preds)), 4),
                                "realized_frequency": round(float(np.mean(hits)), 4)}
    by_decision_returns = {}
    for dec in ("BUY", "SELL", "HOLD", "WAIT"):
        vals = [float(r["realized_log_return"]) for r in records
                if r["decision"] == dec and r.get("realized_log_return") is not None]
        if vals:
            by_decision_returns[dec] = {"n": len(vals), "mean_log_return": round(float(np.mean(vals)), 6),
                                        "median_log_return": round(float(np.median(vals)), 6)}
    by_condition: dict[str, dict] = {}
    for cond in sorted({str(r.get("condition")) for r in records if r.get("condition")}):
        grp = [r for r in directional if r.get("condition") == cond]
        if grp:
            accs = [(r["decision"] == "BUY") == (float(r["realized_log_return"]) > 0) for r in grp]
            by_condition[cond] = {"n_directional": len(grp), "accuracy": round(float(np.mean(accs)), 4)}
    return {
        "horizon": horizon,
        "decision_counts": counts,
        "total_decisions": len(records),
        "directional_n": len(directional),
        "directional_accuracy": round(float(np.mean(correct)), 4) if correct else None,
        "buy_precision": round(precision_buy, 4) if precision_buy is not None else None,
        "buy_recall_vs_up_moves": round(recall_buy, 4) if recall_buy is not None else None,
        "confidence_calibration": calib_bins,
        "scenario_brier_mean": round(float(np.mean(briers)), 6) if briers else None,
        "scenario_calibration": scen_calib,
        "subsequent_returns_by_decision": by_decision_returns,
        "accuracy_by_condition": by_condition,
        "note": "Directional accuracy is NOT profitability: costs, exposure and drawdown are accounted "
                "separately (simulated-position metrics).",
    }


class ReplayEngine:
    def evaluator_step(self) -> int:
        from data.timeframes import timeframe_seconds

        return timeframe_seconds(self.timeframe)

    def __init__(self, candles: list[dict], timeframe: str = "5m",
                 cross_context: dict[int, dict] | None = None) -> None:
        self.rows = sorted(candles, key=lambda c: int(c["ts"]))
        self.timeframe = timeframe
        self.feature_payload = compute_features(self.rows, timeframe)
        self.builder = FeatureSnapshotBuilder(self.rows, self.feature_payload, timeframe, cross_context)
        self.evaluator = ScenarioEvaluator(self.rows, horizon=12)  # rebuilt per horizon below if needed

    def run(self, symbol: str, horizon: int = 12, policy: dict | None = None,
            backtest_config: dict | None = None, processor_config: dict | None = None,
            store=None, experiment_id: str | None = None, receive_delay_bars: int = 0) -> dict:
        cfg_policy = validate_policy({**(policy or {}), "horizon": horizon})
        evaluator = ScenarioEvaluator(self.rows, horizon=horizon)
        processor = ObservationProcessor(self.timeframe, processor_config)
        cfg_bt = validate_config(backtest_config)
        n = len(self.rows)
        symbol = symbol or (self.rows[0]["symbol"] if self.rows else "?")
        dhash = dataset_hash(self.rows, symbol, self.timeframe)
        replay_id = "RPL_" + hashlib.sha256(json.dumps(
            {"s": symbol, "tf": self.timeframe, "h": horizon, "dh": dhash,
             "p": cfg_policy}, sort_keys=True, default=str).encode()).hexdigest()[:16].upper()

        state = "OBSERVATION_ONLY" if cfg_policy.get("observation_only") else "NO_POSITION"
        if store is not None and not cfg_policy.get("observation_only"):
            state = store.get_state(symbol, default="NO_POSITION")
        records: list[dict] = []
        weights = [0.0] * n
        current_weight = 1.0 if state == "SIMULATED_POSITION_OPEN" else 0.0
        prev_snapshot = None
        skipped_not_fresh = 0
        created = 0
        for i, candle in enumerate(self.rows):
            obs_raw = observation_from_candle(
                candle, seq=i,
                receive_ts=int(candle["ts"]) + int(receive_delay_bars) * self.evaluator_step())
            obs = processor.classify(obs_raw)
            if store is not None:
                store.record_observation({**obs, "classification": obs["classification"]})
            if not obs["evaluate"]:
                skipped_not_fresh += 1
                weights[i] = current_weight
                continue
            snap = self.builder.build(i)
            if store is not None:
                store.record_snapshot(snap)
            condition = classify_condition(snap)
            scored = score_snapshot(snap)
            # Freshness gate: stale/missing/closed observations never decide.
            quality_ok = obs["classification"] in ("new", "unchanged_price")
            outcome = decide(state, scored, snap, condition, cfg_policy, quality_ok)
            scenarios = evaluator.evaluate_at(i, snap["values"].get("rolling_vol_50"))
            explanation = build_explanation(
                outcome["decision"], snap, scored, condition, scenarios,
                outcome["reasons"], previous_snapshot=prev_snapshot, policy=cfg_policy)
            prev_snapshot = snap
            did = decision_id(symbol, int(candle["ts"]), snap["snapshot_id"],
                              outcome["state_before"], str(cfg_policy["policy_version"]),
                              str(cfg_policy["model_version"]))
            bucket, fwd = evaluator.realized_bucket(i)
            rec = {
                "decision_id": did, "instrument": symbol, "ts": int(candle["ts"]),
                "observation_id": obs["observation_id"], "snapshot_id": snap["snapshot_id"],
                "decision": outcome["decision"], "state_before": outcome["state_before"],
                "state_after": outcome["state_after"], "score": scored["score"],
                "confidence": scored["confidence"], "uncertainty": scored["uncertainty"],
                "condition": condition["label"], "scenarios": scenarios,
                "votes": scored["votes"], "explanation": explanation,
                "model_version": str(cfg_policy["model_version"]),
                "policy_version": str(cfg_policy["policy_version"]),
                "policy": cfg_policy, "source": obs["source"], "quality": obs["quality"],
                "experiment_id": experiment_id,
                "realized_bucket": bucket, "realized_log_return": fwd,
                "scenario_brier": _scenario_brier(scenarios, bucket),
                "bar_index": i,
            }
            records.append(rec)
            if outcome["decision"] == "BUY":
                current_weight = float(cfg_policy.get("max_exposure", 0.95)) if "max_exposure" in cfg_policy else 1.0
            elif outcome["decision"] == "SELL":
                current_weight = 0.0
            state = outcome["state_after"]
            weights[i] = current_weight
            if store is not None:
                if store.record_decision(rec):
                    created += 1
                    brier = rec["scenario_brier"]
                    directional = None
                    if outcome["decision"] in ("BUY", "SELL") and fwd is not None:
                        directional = (outcome["decision"] == "BUY") == (fwd > 0)
                    store.record_evaluation(did, horizon, bucket, fwd, directional, brier)
                    rec["evaluation_status"] = "evaluated" if fwd is not None else "pending"
        # Fill trailing weights for bars after last decision (state persists).
        last_w = weights[-1] if weights else 0.0
        for i in range(n):
            if weights[i] == 0.0 and records and i > records[-1]["bar_index"]:
                weights[i] = last_w
        accounting = _run(weights, self.rows, cfg_bt) if n >= 3 else {"status": "insufficient_data"}
        bench = _run([1.0] * n, self.rows, cfg_bt) if n >= 3 else {}
        metrics = {}
        if accounting.get("equity_curve"):
            metrics = compute_risk_metrics(
                accounting["equity_curve"], accounting["trades"], self.timeframe,
                benchmark_curve=bench.get("equity_curve"))
        evaluation = evaluate_decisions(records, horizon)
        counts = {"decisions_created": created, "decisions_total": len(records),
                  "skipped_not_fresh": skipped_not_fresh}
        result = {
            "replay_id": replay_id, "status": "ok", "symbol": symbol,
            "timeframe": self.timeframe, "horizon": horizon, "dataset_hash": dhash,
            "policy": cfg_policy, "config": cfg_bt,
            "final_state": state,
            "evaluation": evaluation,
            "accounting": {
                "total_return": accounting.get("total_return"),
                "final_equity": accounting.get("final_equity"),
                "trade_count": accounting.get("trade_count"),
                "benchmark_buy_and_hold_return": bench.get("total_return"),
                "max_drawdown": (metrics.get("risk") or {}).get("max_drawdown"),
                "sharpe": (metrics.get("risk") or {}).get("sharpe"),
            },
            "metrics": metrics,
            "counts": counts,
            "label": "SIMULATED replay on stored historical data — decisions are hypothetical research labels",
        }
        if store is not None:
            store.set_state(symbol, state, records[-1]["decision_id"] if records else None)
            store.record_replay({
                "replay_id": replay_id, "symbol": symbol, "timeframe": self.timeframe,
                "horizon": horizon, "dataset_hash": dhash, "policy": cfg_policy,
                "counts": counts, "metrics": {"evaluation": evaluation, "accounting": result["accounting"]},
                "status": "ok"})
        return {**result, "records_sample": records[:5], "n_records": len(records)}
