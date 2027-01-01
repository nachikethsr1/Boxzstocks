"""ResearchService — the single V1.5 business-logic facade.

REST (/api/v15/*) and MCP (research tools) both call this service; there
are no duplicate calculations. All methods raise ``ValueError`` with
human-readable messages (surfaced as structured ``{"error": ...}``), and
return ``{"status": "insufficient_data", ...}`` where evidence is lacking.
"""

from __future__ import annotations

import copy
import time

from data.store import CandleStore
from research_engine import ALGORITHM_VERSION
from research_engine.analyst import answer_question
from research_engine.backtest import run_backtest, validate_config
from research_engine.features import compute_features
from research_engine.instruments import build_registry, find_instrument
from research_engine.ml_research import compare_models
from research_engine.providers import UserCsvAdapter, get_provider, list_providers
from research_engine.quality import evaluate_candles
from research_engine.risk import compute_risk_metrics
from research_engine.robustness import cost_stress, parameter_sensitivity, walk_forward_folds
from research_engine.store import ResearchStore, backtest_id, dataset_hash
from research_engine.strategies import STRATEGY_LIBRARY, validate_strategy_params

_FEATURE_STRATEGIES = {"mean_reversion", "multi_indicator"}

DEFAULT_VARIATIONS: dict[str, dict[str, list]] = {
    "ma_crossover": {"fast": [5, 15, 20], "slow": [20, 50, 80]},
    "momentum": {"lookback": [20, 100, 200]},
    "mean_reversion": {"entry": [20, 35], "exit": [50, 65]},
    "breakout": {"entry_n": [10, 50], "exit_n": [5, 20]},
    "volatility_filtered_trend": {"fast": [5, 15], "slow": [20, 50]},
    "trend_following": {"fast_span": [9, 20], "slow_span": [20, 50]},
    "multi_indicator": {"min_votes": [2, 4]},
    "buy_and_hold": {},
    "cash": {},
}

MAX_BARS = 200_000


def _downsample(curve: list[dict], max_points: int = 1500) -> list[dict]:
    if len(curve) <= max_points:
        return curve
    step = (len(curve) + max_points - 1) // max_points
    out = curve[::step]
    if out[-1] is not curve[-1]:
        out.append(curve[-1])
    return out


class ResearchService:
    def __init__(self, db_path: str = "data/store/market.db", cross_service=None) -> None:
        self.db_path = db_path
        self.store = CandleStore(db_path)
        self.research_store = ResearchStore(db_path)
        self._cross_service = cross_service

    # ---------- helpers ----------
    def _resolve_symbol(self, symbol: str) -> str:
        if not symbol:
            raise ValueError("symbol is required")
        sym = str(symbol).upper()
        for candidate in (sym, f"SYNTH_{sym}"):
            try:
                _, _, count = self.store.bounds(candidate, "5m")
                if count > 0:
                    return candidate
                # try any timeframe
                if self.store.timeframes_for(candidate):
                    return candidate
            except Exception:  # noqa: BLE001
                continue
        raise ValueError(
            f"no stored candles for {symbol!r} (tried {sym} and SYNTH_{sym}); "
            f"available symbols: {self.store.symbols()}")

    def _load(self, symbol: str, timeframe: str) -> tuple[str, list[dict]]:
        resolved = self._resolve_symbol(symbol)
        candles = self.store.query_candles(resolved, timeframe, limit=MAX_BARS)
        if not candles:
            raise ValueError(f"no {timeframe} candles stored for {resolved}")
        return resolved, candles

    def _features_for(self, strategy_id: str, candles: list[dict], timeframe: str) -> dict | None:
        if strategy_id in _FEATURE_STRATEGIES:
            return compute_features(candles, timeframe)["features"]
        return None

    # ---------- providers / instruments / quality ----------
    def list_providers(self) -> dict:
        return {"providers": list_providers(), "algorithm_version": ALGORITHM_VERSION,
                "note": "Licensed providers are recorded as not_configured — no real-market data is fetched or fabricated."}

    def list_instruments(self) -> dict:
        registry = build_registry(self.store)
        return {"instruments": registry, "count": len(registry),
                "sector_note": "sector is unverified (null) for every instrument — no verified sector source is configured"}

    def get_instrument(self, instrument_id: str) -> dict:
        registry = build_registry(self.store)
        found = find_instrument(registry, instrument_id)
        if not found:
            raise ValueError(f"unknown instrument {instrument_id!r}")
        return {"instrument": found, "label": "research subject — not a recommendation"}

    def data_availability(self, symbol: str) -> dict:
        resolved = self._resolve_symbol(symbol)
        availability = {}
        for tf in self.store.timeframes_for(resolved):
            first, last, count = self.store.bounds(resolved, tf)
            availability[tf] = {"bar_count": count, "first_ts": first, "last_ts": last}
        return {"symbol": resolved, "availability": availability,
                "note": "Intervals not listed have no stored bars; STOCKMIND reports actual availability only."}

    def get_candles_page(self, symbol: str, timeframe: str = "5m", limit: int = 1000,
                         start_ts: int | None = None, end_ts: int | None = None) -> dict:
        resolved = self._resolve_symbol(symbol)
        limit = max(1, min(int(limit), 5000))
        rows = self.store.query_candles(resolved, timeframe, start_ts=start_ts, end_ts=end_ts,
                                        limit=limit, order="asc")
        return {"symbol": resolved, "timeframe": timeframe, "count": len(rows), "candles": rows,
                "note": "Missing bars are absent rows — never fabricated or forward-filled."}

    def get_feature_series(self, symbol: str, timeframe: str = "5m", names: list[str] | None = None,
                           limit: int = 1000) -> dict:
        resolved, candles = self._load(symbol, timeframe)
        payload = compute_features(candles, timeframe)
        wanted = names or sorted(payload["features"].keys())
        series = {}
        for name in wanted:
            if name not in payload["features"]:
                raise ValueError(f"unknown feature {name!r}; available: {sorted(payload['features'])}")
            pairs = [{"ts": ts, "value": v} for ts, v in zip(payload["ts"], payload["features"][name]) if v is not None]
            if len(pairs) > limit:
                step = (len(pairs) + limit - 1) // limit
                pairs = pairs[::step]
            series[name] = pairs
        return {"symbol": resolved, "timeframe": timeframe, "series": series,
                "catalog": {n: payload["catalog"][n] for n in wanted},
                "bar_count": payload["bar_count"], "note": payload["note"]}

    def get_data_quality(self, symbol: str, timeframe: str = "5m", record: bool = True) -> dict:
        resolved, candles = self._load(symbol, timeframe)
        report = evaluate_candles(candles, timeframe, symbol=resolved)
        report["dataset_hash"] = dataset_hash(candles, resolved, timeframe)
        if record:
            report["report_id"] = self.research_store.record_quality_report(
                resolved, timeframe, report)
        return report

    def import_csv(self, path: str, timeframe: str = "1d", symbol: str | None = None) -> dict:
        adapter = UserCsvAdapter()
        parsed = adapter.parse_file(path, timeframe, default_symbol=symbol)
        candles = parsed["candles"]
        if not candles:
            raise ValueError(f"no valid candles parsed from {path}: {parsed['report']}")
        inserted = self.store.add_candles(candles)
        sym = symbol or candles[0]["symbol"]
        quality = None
        try:
            quality = self.get_data_quality(sym, timeframe)
        except ValueError:
            quality = {"overall_status": "unverified", "note": "quality evaluation unavailable"}
        job = {
            "provider_id": "user_csv", "symbol": sym, "timeframe": timeframe,
            "file_sha256": parsed["file_sha256"], "path": parsed["path"],
            "accepted": inserted["accepted"], "duplicates_ignored": inserted["duplicates_ignored"],
            "rejected_count": parsed["report"].get("rejected_count", 0),
            "quality_status": quality.get("overall_status") if quality else None,
            "report": parsed["report"],
        }
        recorded = self.research_store.record_import_job(job)
        return {"job": recorded, "inserted": inserted, "quality": quality,
                "licensing_note": parsed["licensing_note"]}

    # ---------- strategies / backtests ----------
    def list_strategies(self) -> dict:
        return {"strategies": [dict(v, strategy_id=k) for k, v in STRATEGY_LIBRARY.items()],
                "note": "Experimental research rules — not investment recommendations."}

    def get_strategy(self, strategy_id: str) -> dict:
        if strategy_id not in STRATEGY_LIBRARY:
            raise ValueError(f"unknown strategy {strategy_id!r}")
        return {"strategy": dict(STRATEGY_LIBRARY[strategy_id], strategy_id=strategy_id)}

    def run_backtest_experiment(self, symbol: str, timeframe: str = "5m", strategy_id: str = "ma_crossover",
                                params: dict | None = None, config: dict | None = None,
                                record_experiment: bool = True) -> dict:
        started = time.time()
        resolved, candles = self._load(symbol, timeframe)
        params = validate_strategy_params(strategy_id, params or {})
        cfg = validate_config(config)
        features = self._features_for(strategy_id, candles, timeframe)
        result = run_backtest(candles, strategy_id, params, cfg, features, timeframe)
        if result.get("status") != "ok":
            return {"symbol": resolved, **result}
        bench_curve = (result.get("benchmarks") or {}).get("buy_and_hold", {}).get("equity_curve")
        metrics = compute_risk_metrics(result["equity_curve"], result["trades"], timeframe,
                                       benchmark_curve=bench_curve)
        dhash = dataset_hash(candles, resolved, timeframe)
        bt_id = backtest_id(strategy_id, resolved, timeframe, dhash, params, cfg)
        stored_result = dict(result)
        stored_result["equity_curve"] = _downsample(result["equity_curve"])
        if bench_curve:
            stored_result["benchmarks"] = dict(result["benchmarks"])
            stored_result["benchmarks"]["buy_and_hold"] = dict(
                result["benchmarks"]["buy_and_hold"], equity_curve=_downsample(bench_curve))
        created = self.research_store.record_backtest(
            bt_id, strategy_id, resolved, timeframe, dhash, params, cfg, stored_result, metrics)
        duration = time.time() - started
        if record_experiment:
            self.research_store.record_experiment(
                "backtest", f"{strategy_id} on {resolved} ({timeframe})", strategy_id, resolved,
                timeframe, dhash, {"params": params, "config": cfg},
                {"total_return": result["total_return"], "trade_count": result["trade_count"],
                 "excess_vs_buy_and_hold": result["excess_vs_buy_and_hold"],
                 "max_drawdown": (metrics.get("risk") or {}).get("max_drawdown"),
                 "sharpe": (metrics.get("risk") or {}).get("sharpe")},
                result.get("warnings") or [], "ok", round(duration, 3))
        return {
            "backtest_id": bt_id, "created": created, "symbol": resolved,
            "strategy_id": strategy_id, "params": params, "config": cfg,
            "timeframe": timeframe, "dataset_hash": dhash,
            "status": "ok",
            "total_return": result["total_return"], "final_equity": result["final_equity"],
            "trade_count": result["trade_count"],
            "excess_vs_buy_and_hold": result["excess_vs_buy_and_hold"],
            "invested_bar_fraction": result["invested_bar_fraction"],
            "benchmarks": {k: {kk: vv for kk, vv in v.items() if kk != "equity_curve"}
                           for k, v in (result.get("benchmarks") or {}).items()},
            "equity_curve": stored_result["equity_curve"],
            "benchmark_equity_curve": (stored_result.get("benchmarks") or {}).get("buy_and_hold", {}).get("equity_curve"),
            "trades": result["trades"][:500],
            "trades_truncated": len(result["trades"]) > 500,
            "metrics": metrics,
            "warnings": result.get("warnings") or [],
            "execution_model": result.get("execution_model"),
            "label": "SIMULATED historical backtest on stored data — not real execution, not a profit claim",
        }

    def get_backtest(self, backtest_id_: str) -> dict:
        rec = self.research_store.get_backtest(backtest_id_)
        if rec is None:
            raise ValueError(f"unknown backtest {backtest_id_!r}")
        rec["label"] = "SIMULATED historical backtest on stored data"
        return rec

    def list_backtests(self, strategy_id: str | None = None, symbol: str | None = None, limit: int = 50) -> dict:
        return {"backtests": self.research_store.list_backtests(strategy_id, symbol, limit)}

    def compare_backtests(self, backtest_ids: list[str]) -> dict:
        if not backtest_ids or len(backtest_ids) < 2:
            raise ValueError("compare_backtests needs at least 2 backtest ids")
        rows = []
        base_return = None
        for bt_id in backtest_ids:
            rec = self.research_store.get_backtest(bt_id)
            if rec is None:
                raise ValueError(f"unknown backtest {bt_id!r}")
            res = rec["result"]
            risk = (rec.get("metrics") or {}).get("risk") or {}
            rows.append({
                "backtest_id": bt_id, "strategy_id": rec["strategy_id"], "symbol": rec["symbol"],
                "timeframe": rec["timeframe"], "total_return": res.get("total_return"),
                "excess_vs_buy_and_hold": res.get("excess_vs_buy_and_hold"),
                "max_drawdown": risk.get("max_drawdown"), "sharpe": risk.get("sharpe"),
                "sortino": risk.get("sortino"), "trade_count": res.get("trade_count"),
                "dataset_hash": rec["dataset_hash"],
            })
            if base_return is None:
                base_return = res.get("total_return")
        for r in rows:
            r["return_delta_vs_first"] = (r["total_return"] - base_return) if (r["total_return"] is not None and base_return is not None) else None
        return {"comparison": rows,
                "note": "Comparisons are meaningful only for identical dataset hashes/periods/costs; check dataset_hash per row."}

    def get_risk_report(self, backtest_id_: str) -> dict:
        rec = self.get_backtest(backtest_id_)
        return {"backtest_id": backtest_id_, "strategy_id": rec["strategy_id"], "symbol": rec["symbol"],
                "metrics": rec.get("metrics"), "label": "risk metrics from a SIMULATED historical backtest"}

    def virtual_portfolio_summary(self, backtest_id_: str) -> dict:
        rec = self.get_backtest(backtest_id_)
        res = rec["result"]
        curve = res.get("equity_curve") or []
        last = curve[-1] if curve else {}
        return {
            "backtest_id": backtest_id_, "label": "SIMULATED virtual research portfolio — fictional balance, no real funds",
            "initial_balance": rec["config"].get("initial_balance"),
            "final_equity": res.get("final_equity"),
            "latest_cash": last.get("cash"), "latest_qty": last.get("qty"),
            "total_return": res.get("total_return"),
            "trade_count": res.get("trade_count"),
            "invested_bar_fraction": res.get("invested_bar_fraction"),
            "note": "Hypothetical fills at simulated prices with modelled costs; not brokerage execution.",
        }

    # ---------- robustness / ML / analyst ----------
    def run_robustness(self, symbol: str, timeframe: str = "1h", strategy_id: str = "ma_crossover",
                       params: dict | None = None, config: dict | None = None) -> dict:
        started = time.time()
        resolved, candles = self._load(symbol, timeframe)
        params = validate_strategy_params(strategy_id, params or {})
        cfg = validate_config(config)
        features = self._features_for(strategy_id, candles, timeframe)
        variations = DEFAULT_VARIATIONS.get(strategy_id, {})
        sens = parameter_sensitivity(candles, strategy_id, params, variations, cfg, timeframe,
                                     copy.deepcopy(features) if features else None)
        cs = cost_stress(candles, strategy_id, params, cfg, timeframe,
                         copy.deepcopy(features) if features else None)
        wf = walk_forward_folds(candles, strategy_id, params, cfg, 4, timeframe,
                                copy.deepcopy(features) if features else None)
        dhash = dataset_hash(candles, resolved, timeframe)
        duration = time.time() - started
        for kind, payload in (("parameter_sensitivity", sens), ("cost_stress", cs), ("walk_forward", wf)):
            self.research_store.record_experiment(
                kind, f"{kind}: {strategy_id} on {resolved}", strategy_id, resolved, timeframe,
                dhash, {"params": params, "config": cfg}, payload, [], payload.get("status", "ok"),
                round(duration, 3))
        return {"symbol": resolved, "timeframe": timeframe, "strategy_id": strategy_id,
                "dataset_hash": dhash, "parameter_sensitivity": sens,
                "cost_stress": cs, "walk_forward": wf,
                "label": "robustness over SIMULATED historical data; fixed parameters, chronological folds"}

    def run_ml_comparison(self, symbol: str, timeframe: str = "5m", horizon: int = 12) -> dict:
        started = time.time()
        resolved, candles = self._load(symbol, timeframe)
        payload = compute_features(candles, timeframe)
        comparison = compare_models(candles, payload, horizon=horizon)
        if comparison.get("status") != "ok":
            return {"symbol": resolved, **comparison}
        dhash = dataset_hash(candles, resolved, timeframe)
        eval_id = self.research_store.record_model_evaluation(resolved, horizon, dhash, comparison)
        self.research_store.record_experiment(
            "ml_comparison", f"ML comparison on {resolved}", None, resolved, timeframe, dhash,
            {"horizon": horizon, "features": comparison.get("feature_names")},
            {"results": comparison.get("results")}, comparison.get("limitations") or [],
            "ok", round(time.time() - started, 3))
        return {"eval_id": eval_id, "symbol": resolved, "dataset_hash": dhash, **comparison}

    def list_model_evaluations(self, limit: int = 10) -> dict:
        return {"model_evaluations": self.research_store.list_model_evaluations(limit)}

    def _instrument_stats(self, symbol: str, timeframe: str) -> dict | None:
        try:
            resolved, candles = self._load(symbol, timeframe)
        except ValueError:
            return None
        closes = [float(c["close"]) for c in candles]
        peak = -1.0
        max_dd = 0.0
        for v in closes:
            peak = max(peak, v)
            if peak > 0:
                max_dd = min(max_dd, v / peak - 1.0)
        by_source: dict[str, int] = {}
        for c in candles:
            by_source[c["source"]] = by_source.get(c["source"], 0) + 1
        return {
            "symbol": resolved, "timeframe": timeframe, "bar_count": len(candles),
            "first_ts": int(candles[0]["ts"]), "last_ts": int(candles[-1]["ts"]),
            "total_return": (closes[-1] / closes[0] - 1.0) if closes and closes[0] > 0 else None,
            "max_drawdown": max_dd,
            "data_origin": "+".join(sorted(by_source.keys())),
        }

    def ask_analyst(self, question: str, timeframe: str = "5m", persist: bool = True) -> dict:
        if not question or not str(question).strip():
            raise ValueError("question is required")
        context: dict = {
            "backtests": self.research_store.list_backtests(limit=30),
            "experiments": self.research_store.list_experiments(limit=30),
            "model_evaluations": self.research_store.list_model_evaluations(limit=5),
        }
        # instrument mention?
        registry = build_registry(self.store)
        candidates = sorted({e["internal_id"] for e in registry} | {e["ticker"] for e in registry if e.get("ticker")},
                            key=len, reverse=True)
        mentioned = next((c for c in candidates if c.lower() in str(question).lower()), None)
        if mentioned:
            stats = self._instrument_stats(mentioned, timeframe)
            if stats:
                context["instrument_stats"] = stats
                # neighbours via V1.4 service when available (synthetic universe)
                try:
                    if self._cross_service is None:
                        from cross_asset_intelligence.service import CrossAssetService

                        self._cross_service = CrossAssetService(db_path=self.db_path)
                    neigh = self._cross_service.get_asset_neighbours(stats["symbol"], k=3, timeframe=timeframe)
                    if neigh.get("status") == "ok":
                        context["neighbours"] = neigh.get("neighbours") or []
                        context["neighbour_target"] = stats["symbol"]
                except Exception:  # noqa: BLE001 - evidence simply unavailable
                    pass
        answer = answer_question(str(question), context)
        if persist:  # REST path persists the report; MCP passes persist=False (read-only)
            report_id = self.research_store.record_report(str(question), answer)
            return {"report_id": report_id, **answer}
        return dict(answer)

    def get_research_report(self, report_id: str) -> dict:
        rec = self.research_store.get_report(report_id)
        if rec is None:
            raise ValueError(f"unknown report {report_id!r}")
        return rec

    # ---------- dashboard aggregates ----------
    def overview(self) -> dict:
        registry = build_registry(self.store)
        recent = self.research_store.list_backtests(limit=8)
        quality = self.research_store.latest_quality_reports(limit=10)
        warnings = [q for q in quality if q["overall_status"] != "valid"]
        evals = self.research_store.list_model_evaluations(limit=3)
        experiments = self.research_store.list_experiments(limit=8)
        return {
            "algorithm_version": ALGORITHM_VERSION,
            "instrument_count": len(registry),
            "instruments_with_data": sum(1 for i in registry if i.get("availability")),
            "providers": [{"provider_id": p["provider_id"], "status": p["status"], "category": p["category"]}
                          for p in list_providers()],
            "recent_backtests": recent,
            "recent_experiments": [{k: e.get(k) for k in ("experiment_id", "kind", "status", "created_at", "strategy_id", "symbol", "timeframe")}
                                  for e in experiments],
            "data_quality_warnings": warnings,
            "latest_model_evaluations": [
                {"eval_id": e.get("eval_id"), "symbol": e.get("symbol"), "horizon": e.get("horizon"),
                 "created_at": e.get("created_at")} for e in evals],
            "label": "Historical/simulation research only — no real-money functionality exists in this system.",
        }

    def system_status(self) -> dict:
        counts = {}
        try:
            import sqlite3

            with sqlite3.connect(self.db_path) as conn:
                for table in ("candles", "research_backtests", "research_experiments",
                              "research_quality_reports", "research_model_evaluations"):
                    try:
                        counts[table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                    except Exception:  # noqa: BLE001
                        counts[table] = None
        except Exception:  # noqa: BLE001
            counts = {}
        return {
            "algorithm_version": ALGORITHM_VERSION,
            "db_path": self.db_path,
            "symbols_stored": self.store.symbols(),
            "table_counts": counts,
            "providers": [{"provider_id": p["provider_id"], "status": p["status"],
                           "licensing": p["licensing"]} for p in list_providers()],
            "boundaries": [
                "No brokerage integration, no real orders, no deposits/withdrawals.",
                "Virtual portfolio uses fictional balances and simulated fills only.",
                "Licensed real-market data requires a provider agreement + legal review (not configured).",
                "No strategy result here is a claim of future profitability.",
            ],
            "security_checklist": [
                "No API secrets committed; provider credentials are not read by any code path.",
                "All inputs validated (strategy params, backtest config, CSV rows).",
                "MCP tools are read-only; REST backtest runs are simulations recorded append-only.",
                "Errors are structured JSON without stack traces or secrets.",
                "Database access is local SQLite; no arbitrary SQL is exposed via API/MCP.",
            ],
        }
