"""DecisionIntelligenceService — shared V1.6 backend for REST + MCP.

Live "preview" evaluations compute a decision from the latest stored bars
without persisting (read-only surfaces). Persisting evaluations happen via
REST live-evaluate and replay runs. No transaction execution exists.
"""

from __future__ import annotations

import time

from data.store import CandleStore
from decision_engine import ALGORITHM_VERSION, MODEL_VERSION, POLICY_VERSION
from decision_engine.analyst import answer_decision_question
from decision_engine.conditions import classify_condition
from decision_engine.explanation import build_explanation
from decision_engine.observations import ObservationProcessor, observation_from_candle
from decision_engine.replay import ReplayEngine
from decision_engine.scenarios import ScenarioEvaluator
from decision_engine.scoring import decide, score_snapshot, validate_policy
from decision_engine.snapshots import FeatureSnapshotBuilder
from decision_engine.store import DecisionStore, decision_id
from research_engine.features import compute_features
from research_engine.store import dataset_hash


class DecisionIntelligenceService:
    def __init__(self, db_path: str = "data/store/market.db", cross_service=None) -> None:
        self.db_path = db_path
        self.store = CandleStore(db_path)
        self.decisions = DecisionStore(db_path)
        self._cross_service = cross_service
        self._engine_cache: dict = {}
        self._cross_cache: dict = {}

    # ---------- helpers ----------
    def _resolve_symbol(self, symbol: str) -> str:
        if not symbol:
            raise ValueError("symbol is required")
        sym = str(symbol).upper()
        for candidate in (sym, f"SYNTH_{sym}"):
            if self.store.timeframes_for(candidate):
                return candidate
        raise ValueError(f"no stored candles for {symbol!r}; available: {self.store.symbols()}")

    def _load(self, symbol: str, timeframe: str) -> tuple[str, list[dict]]:
        resolved = self._resolve_symbol(symbol)
        candles = self.store.query_candles(resolved, timeframe, limit=200000)
        if not candles:
            raise ValueError(f"no {timeframe} candles stored for {resolved}")
        return resolved, candles

    def cross_context(self, timeframe: str) -> dict[int, dict]:
        """Equal-weighted trailing returns from the V1.4 alignment (synthetic universe)."""
        if timeframe in self._cross_cache:
            return self._cross_cache[timeframe]
        result: dict[int, dict] = {}
        try:
            from cross_asset_intelligence.alignment import align_returns

            by_asset = {}
            for sym in self.store.symbols():
                if sym.startswith("SYNTH_"):
                    rows = self.store.query_candles(sym, timeframe, limit=200000)
                    if rows:
                        by_asset[sym] = rows
            if len(by_asset) >= 2:
                aligned = align_returns(by_asset, timeframe=timeframe)
                import numpy as np

                mat = aligned["returns"]
                ts_list = aligned["timestamps"]
                if mat.size:
                    ew = mat.mean(axis=1)
                    for lag, key in ((12, "ew_return_12"), (48, "ew_return_48")):
                        csum = np.concatenate([[0.0], np.cumsum(ew)])
                        for i, ts in enumerate(ts_list):
                            if i + 1 >= lag:
                                result.setdefault(int(ts), {})[key] = round(float(csum[i + 1] - csum[i + 1 - lag]), 6)
                    for ts, d in result.items():
                        d["n_assets"] = int(mat.shape[1])
        except Exception:  # noqa: BLE001 - cross context is optional evidence
            result = {}
        self._cross_cache[timeframe] = result
        return result

    def _engine(self, symbol: str, timeframe: str) -> ReplayEngine:
        resolved, candles = self._load(symbol, timeframe)
        key = (resolved, timeframe, len(candles), int(candles[-1]["ts"]))
        if key not in self._engine_cache:
            self._engine_cache[key] = ReplayEngine(candles, timeframe, self.cross_context(timeframe))
        return self._engine_cache[key]

    def _evaluate_at(self, engine: ReplayEngine, symbol: str, index: int, policy: dict,
                     state: str, quality_ok: bool = True, prev_snapshot=None) -> dict:
        snap = engine.builder.build(index)
        condition = classify_condition(snap)
        scored = score_snapshot(snap)
        outcome = decide(state, scored, snap, condition, policy, quality_ok)
        # ScenarioEvaluator uses prefix counts; cache one per horizon on the engine.
        cache_key = ("scen", int(policy.get("horizon", 12)), len(engine.rows))
        if cache_key not in engine.__dict__:
            engine.__dict__[cache_key] = ScenarioEvaluator(engine.rows, horizon=int(policy.get("horizon", 12)))
        scenarios = engine.__dict__[cache_key].evaluate_at(index, snap["values"].get("rolling_vol_50"))
        explanation = build_explanation(outcome["decision"], snap, scored, condition, scenarios,
                                        outcome["reasons"], previous_snapshot=prev_snapshot, policy=policy)
        return {"snapshot": snap, "condition": condition, "scored": scored,
                "outcome": outcome, "scenarios": scenarios, "explanation": explanation}

    # ---------- live state / preview ----------
    def current_state(self, symbol: str, timeframe: str = "5m") -> dict:
        resolved = self._resolve_symbol(symbol)
        state = self.decisions.get_state(resolved)
        latest_stored = self.decisions.latest_observation(resolved)
        candles = self.store.query_candles(resolved, timeframe, limit=1, order="desc")
        last_bar = candles[0] if candles else None
        freshness = {"status": "no_stored_bars"}
        if last_bar:
            proc = ObservationProcessor(timeframe)
            obs = proc.classify(observation_from_candle(last_bar, seq=0))
            freshness = proc.freshness(resolved, int(last_bar["ts"]))
            freshness["classification_of_latest_bar"] = obs["classification"]
        return {
            "symbol": resolved, "timeframe": timeframe, "state": state,
            "state_meaning": {
                "NO_POSITION": "no simulated research position open",
                "SIMULATED_POSITION_OPEN": "a hypothetical research position is open (simulated)",
                "INSUFFICIENT_DATA": "warm-up/evidence incomplete at last evaluation",
                "OBSERVATION_ONLY": "observation-only policy mode",
            }[state],
            "latest_stored_observation_classification": latest_stored.get("classification") if latest_stored else None,
            "freshness": freshness,
            "label": "Research state only — no real positions exist.",
        }

    def live_preview(self, symbol: str, timeframe: str = "5m", policy: dict | None = None) -> dict:
        cfg = validate_policy(policy)
        engine = self._engine(symbol, timeframe)
        resolved = engine.rows[0]["symbol"]
        index = len(engine.rows) - 1
        state = "OBSERVATION_ONLY" if cfg.get("observation_only") else self.decisions.get_state(resolved)
        prev = engine.builder.build(index - 1) if index > 0 else None
        ev = self._evaluate_at(engine, resolved, index, cfg, state, True, prev)
        snap = ev["snapshot"]
        return {
            "symbol": resolved, "timeframe": timeframe, "ts": snap["ts"],
            "decision": ev["outcome"]["decision"], "state_before": state,
            "state_after": ev["outcome"]["state_after"],
            "score": ev["scored"]["score"], "confidence": ev["scored"]["confidence"],
            "uncertainty": ev["scored"]["uncertainty"], "conflict_share": ev["scored"]["conflict_share"],
            "condition": ev["condition"], "votes": ev["scored"]["votes"],
            "scenarios": ev["scenarios"], "explanation": ev["explanation"],
            "snapshot_id": snap["snapshot_id"], "policy": cfg,
            "model_version": MODEL_VERSION, "policy_version": POLICY_VERSION,
            "persisted": False,
            "label": "Live preview computed from latest stored bars — NOT persisted, NOT a transaction.",
        }

    def evaluate_live(self, symbol: str, timeframe: str = "5m", policy: dict | None = None) -> dict:
        cfg = validate_policy(policy)
        engine = self._engine(symbol, timeframe)
        resolved = engine.rows[0]["symbol"]
        index = len(engine.rows) - 1
        candle = engine.rows[index]
        obs = ObservationProcessor(timeframe).classify(observation_from_candle(candle, seq=index))
        state = "OBSERVATION_ONLY" if cfg.get("observation_only") else self.decisions.get_state(resolved)
        prev = engine.builder.build(index - 1) if index > 0 else None
        ev = self._evaluate_at(engine, resolved, index, cfg, state, True, prev)
        snap = ev["snapshot"]
        did = decision_id(resolved, int(candle["ts"]), snap["snapshot_id"], state,
                          str(cfg["policy_version"]), str(cfg["model_version"]))
        rec = {
            "decision_id": did, "instrument": resolved, "ts": int(candle["ts"]),
            "observation_id": obs["observation_id"], "snapshot_id": snap["snapshot_id"],
            "decision": ev["outcome"]["decision"], "state_before": state,
            "state_after": ev["outcome"]["state_after"], "score": ev["scored"]["score"],
            "confidence": ev["scored"]["confidence"], "uncertainty": ev["scored"]["uncertainty"],
            "condition": ev["condition"]["label"], "scenarios": ev["scenarios"],
            "votes": ev["scored"]["votes"], "explanation": ev["explanation"],
            "model_version": str(cfg["model_version"]), "policy_version": str(cfg["policy_version"]),
            "policy": cfg, "source": obs["source"], "quality": obs["quality"],
            "evaluation_status": "pending",
        }
        created = self.decisions.record_decision(rec)
        self.decisions.record_observation(obs)
        self.decisions.record_snapshot(snap)
        self.decisions.set_state(resolved, ev["outcome"]["state_after"], did)
        self.decisions.register_policy(cfg)
        return {"decision_id": did, "created": created, "persisted": True,
                "label": "Persisted hypothetical research decision (simulated) — not an order.",
                **{k: rec[k] for k in ("instrument", "ts", "decision", "state_before", "state_after",
                                       "score", "confidence", "uncertainty", "condition")},
                "explanation": ev["explanation"], "scenarios": ev["scenarios"]}

    # ---------- history / detail ----------
    def latest_decision(self, symbol: str, timeframe: str = "5m", policy: dict | None = None) -> dict:
        resolved = self._resolve_symbol(symbol)
        stored = self.decisions.latest_decision(resolved)
        if stored:
            return {"source": "stored", "decision_record": stored}
        preview = self.live_preview(resolved, timeframe, policy)
        return {"source": "live_preview_not_persisted", "preview": preview}

    def decision_history(self, symbol: str | None = None, decision: str | None = None, limit: int = 100) -> dict:
        resolved = self._resolve_symbol(symbol) if symbol else None
        rows = self.decisions.list_decisions(resolved, decision, limit)
        return {"decisions": rows, "count": len(rows)}

    def get_decision(self, decision_id_: str) -> dict:
        rec = self.decisions.get_decision(decision_id_)
        if rec is None:
            raise ValueError(f"unknown decision {decision_id_!r}")
        rec["evaluations"] = self.decisions.evaluations_for(decision_id_)
        snap = self.decisions.get_snapshot(rec["snapshot_id"]) if rec.get("snapshot_id") else None
        rec["snapshot"] = snap
        return rec

    def feature_snapshot(self, symbol: str, timeframe: str = "5m", ts: int | None = None) -> dict:
        engine = self._engine(symbol, timeframe)
        if ts is None:
            snap = engine.builder.build(len(engine.rows) - 1)
        else:
            snap = engine.builder.build_at_ts(int(ts))
        return {"snapshot": snap}

    def scenario_analysis(self, symbol: str, timeframe: str = "5m", horizon: int = 12) -> dict:
        engine = self._engine(symbol, timeframe)
        index = len(engine.rows) - 1
        snap = engine.builder.build(index)
        evaluator = ScenarioEvaluator(engine.rows, horizon=int(horizon))
        return {"symbol": snap["instrument"], "ts": snap["ts"], "horizon": int(horizon),
                "scenarios": evaluator.evaluate_at(index, snap["values"].get("rolling_vol_50")),
                "condition": classify_condition(snap)}

    # ---------- replay / evaluation ----------
    def run_replay(self, symbol: str, timeframe: str = "1h", horizon: int = 12,
                   policy: dict | None = None, config: dict | None = None,
                   receive_delay_bars: int = 0) -> dict:
        started = time.time()
        engine = self._engine(symbol, timeframe)
        resolved = engine.rows[0]["symbol"]
        result = engine.run(resolved, horizon=int(horizon), policy=policy,
                            backtest_config=config, store=self.decisions,
                            receive_delay_bars=int(receive_delay_bars or 0))
        self.decisions.register_policy(result["policy"])
        result.pop("records_sample", None)
        result["duration_s"] = round(time.time() - started, 3)
        result["dataset_hash"] = dataset_hash(engine.rows, resolved, timeframe)
        return result

    def replay_status(self, symbol: str | None = None) -> dict:
        latest = self.decisions.latest_replay(symbol)
        return {"latest_replay": latest,
                "table_counts": self.decisions.counts(),
                "note": "Replay decisions are persisted append-only; re-running identical inputs is idempotent."}

    def evaluation_report(self, symbol: str | None = None) -> dict:
        latest = self.decisions.latest_replay(symbol)
        if latest is None:
            return {"status": "unavailable",
                    "reason": "no replay stored yet — run one from the Policy Laboratory"}
        return {"status": "ok", "replay_id": latest["replay_id"], "symbol": latest["symbol"],
                "timeframe": latest["timeframe"], "horizon": latest["horizon"],
                "evaluation": (latest.get("metrics") or {}).get("evaluation"),
                "accounting": (latest.get("metrics") or {}).get("accounting"),
                "dataset_hash": latest.get("dataset_hash")}

    def robustness(self, symbol: str, timeframe: str = "1h", horizon: int = 12,
                   policy: dict | None = None) -> dict:
        """Threshold sensitivity + delayed observations + missing bars."""
        base = validate_policy(policy)
        engine = self._engine(symbol, timeframe)
        resolved = engine.rows[0]["symbol"]

        def quick(pol, delay=0, rows=None):
            eng = engine if rows is None else ReplayEngine(rows, timeframe, self.cross_context(timeframe))
            out = eng.run(resolved, horizon=int(horizon), policy=pol, store=None,
                          receive_delay_bars=delay)
            ev = out["evaluation"]
            return {"decision_counts": ev["decision_counts"],
                    "directional_accuracy": ev["directional_accuracy"],
                    "directional_n": ev["directional_n"],
                    "skipped_not_fresh": out["counts"].get("skipped_not_fresh", 0),
                    "policy_return": out["accounting"]["total_return"],
                    "benchmark_return": out["accounting"]["benchmark_buy_and_hold_return"]}

        variants = {"base": quick(base)}
        for delta in (-0.15, 0.15):
            pol = dict(base)
            pol["buy_threshold"] = round(max(0.05, min(0.95, float(base["buy_threshold"]) + delta)), 3)
            pol["sell_threshold"] = round(max(0.05, min(0.95, float(base["sell_threshold"]) + delta)), 3)
            variants[f"thresholds_delta_{delta:+.2f}"] = quick(pol)
        variants["receive_delay_3bars_stale"] = quick(base, delay=3)
        thinned = [r for i, r in enumerate(engine.rows) if i % 20 != 0]  # deterministic 5% drop
        variants["missing_bars_5pct"] = quick(base, rows=thinned)
        return {"symbol": resolved, "timeframe": timeframe, "horizon": int(horizon),
                "base_policy": base, "variants": variants,
                "label": "Robustness over stored data; variants rerun the identical chronological replay.",
                "note": "Sensitivity summaries are descriptive; no arbitrary robustness score is manufactured."}

    # ---------- freshness / quality / registry ----------
    def freshness_quality(self, symbol: str, timeframe: str = "5m") -> dict:
        from research_engine.quality import evaluate_candles

        resolved, candles = self._load(symbol, timeframe)
        report = evaluate_candles(candles, timeframe, symbol=resolved)
        state = self.current_state(resolved, timeframe)
        return {"symbol": resolved, "timeframe": timeframe, "quality": report,
                "freshness": state["freshness"], "state": state["state"]}

    def model_policy_info(self) -> dict:
        policies = self.decisions.list_policies()
        ml = {"status": "unavailable", "note": "no V1.5 ML comparison stored yet"}
        try:
            from research_engine.service import ResearchService

            evals = ResearchService(db_path=self.db_path).list_model_evaluations(limit=3)["model_evaluations"]
            if evals:
                ml = {"status": "ok", "evaluations": [
                    {"eval_id": e.get("eval_id"), "symbol": e.get("symbol"), "horizon": e.get("horizon"),
                     "results": {k: {"directional_accuracy": v.get("directional_accuracy"),
                                     "mae": v.get("mae"), "brier": v.get("brier")}
                                 for k, v in ((e.get("results") or {}).get("results") or {}).items()}}
                    for e in evals]}
        except Exception as exc:  # noqa: BLE001
            ml = {"status": "unavailable", "reason": str(exc)}
        return {
            "algorithm_version": ALGORITHM_VERSION,
            "model_version": MODEL_VERSION,
            "default_policy_version": POLICY_VERSION,
            "default_policy": validate_policy(None),
            "registered_policies": policies,
            "ml_comparisons": ml,
            "note": "Rule-based policy is the decision model; ridge/logistic/MLP comparisons are tracked "
                    "separately and never assumed superior.",
        }

    def ask_decision_analyst(self, question: str, persist: bool = True) -> dict:
        if not question or not str(question).strip():
            raise ValueError("question is required")
        decisions = self.decisions.list_decisions(limit=30)
        # latest replay per symbol (single-row helper) + overall latest
        replays = []
        latest_any = self.decisions.latest_replay()
        if latest_any:
            replays.append(latest_any)
        answer = answer_decision_question(str(question),
                                          {"decisions": decisions, "replays": replays})
        if answer is None:
            # Fall back to the general V1.5 analyst (includes decision context summary).
            from research_engine.service import ResearchService

            answer = ResearchService(db_path=self.db_path).ask_analyst(
                str(question), persist=False)
            answer = {**answer, "via": "v1.5_research_analyst"}
        if persist:
            from research_engine.store import ResearchStore

            report_id = ResearchStore(self.db_path).record_report(str(question), answer)
            return {"report_id": report_id, **answer}
        return dict(answer)

    def overview(self) -> dict:
        counts = self.decisions.counts()
        latest_any = self.decisions.latest_decision()
        replay = self.decisions.latest_replay()
        symbols = [s for s in self.store.symbols() if s.startswith("SYNTH_")] or self.store.symbols()
        states = {s: self.decisions.get_state(s) for s in symbols}
        return {
            "algorithm_version": ALGORITHM_VERSION,
            "model_version": MODEL_VERSION,
            "policy_version": POLICY_VERSION,
            "table_counts": counts,
            "instrument_states": states,
            "latest_decision": {k: latest_any.get(k) for k in
                                ("decision_id", "instrument", "ts", "decision", "score", "confidence", "uncertainty", "condition")}
            if latest_any else None,
            "latest_replay": {k: replay.get(k) for k in ("replay_id", "symbol", "timeframe", "horizon", "created_at")}
            if replay else None,
            "label": "Hypothetical research decisions on stored data — not transactions, not advice.",
        }
