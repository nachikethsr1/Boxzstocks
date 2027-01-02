"""Read/control HTTP API over MarketDataService (dashboard backend).

Stdlib-only ThreadingHTTPServer. Routes (all JSON):

  GET  /api/health
  GET  /api/snapshot?symbol=&timeframe=1m
  GET  /api/candles?symbol=ACME&timeframe=1m&limit=500
  GET  /api/range?symbol=ACME&timeframe=1m&start_ts=&end_ts=
  GET  /api/indicators?symbol=ACME&timeframe=1m&names=SMA10,RSI14&at_ts=
  GET  /api/quality?symbol=&timeframe=1m
  GET  /api/replay/status
  GET  /api/replay/candles        (emitted-so-far prefix of the replay session)
  POST /api/replay/control        {"action": "play|pause|reset|speed|step|seek|advance|configure",
                                   "value": ..., "symbol": ..., "timeframe": ...}

A ticker thread advances playing replay sessions using elapsed wall time;
emission order/content remain deterministic (see data/replay.py).
The MCP server reads the same SQLite database + replay sidecar, so the
dashboard and AI agents always see identical data.
"""

from __future__ import annotations

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from data.service import DEFAULT_TIMEFRAME, MarketDataService


def _int_param(query: dict, name: str) -> int | None:
    values = query.get(name)
    if not values:
        return None
    return int(values[0])


def make_handler(service: MarketDataService, asset_service=None, cross_service=None, research_service=None, decision_service=None, historical_service=None, validation_service=None):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # keep test/server logs quiet
            pass

        def _send_json(self, payload: dict, status: int = 200) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            path = parsed.path.rstrip("/") or "/"
            try:
                if path == "/api/health":
                    self._send_json({
                        "status": "ok",
                        "db_path": service.db_path,
                        "symbols": service.store.symbols(),
                        "replay": service.replay_status(),
                    })
                elif path == "/api/snapshot":
                    self._send_json(service.snapshot(
                        symbol=query.get("symbol", [None])[0],
                        timeframe=query.get("timeframe", [DEFAULT_TIMEFRAME])[0],
                    ))
                elif path == "/api/candles":
                    symbol = query.get("symbol", [None])[0]
                    if not symbol:
                        raise ValueError("symbol query parameter is required")
                    self._send_json(service.candles(
                        symbol=symbol,
                        timeframe=query.get("timeframe", [DEFAULT_TIMEFRAME])[0],
                        limit=_int_param(query, "limit") or 500,
                        start_ts=_int_param(query, "start_ts"),
                        end_ts=_int_param(query, "end_ts"),
                    ))
                elif path == "/api/range":
                    symbol = query.get("symbol", [None])[0]
                    start_ts = _int_param(query, "start_ts")
                    end_ts = _int_param(query, "end_ts")
                    if not symbol or start_ts is None or end_ts is None:
                        raise ValueError("symbol, start_ts and end_ts query parameters are required")
                    self._send_json(service.historical_range(
                        symbol=symbol,
                        timeframe=query.get("timeframe", [DEFAULT_TIMEFRAME])[0],
                        start_ts=start_ts, end_ts=end_ts,
                    ))
                elif path == "/api/indicators":
                    symbol = query.get("symbol", [None])[0]
                    if not symbol:
                        raise ValueError("symbol query parameter is required")
                    names_raw = query.get("names", [None])[0]
                    names = [n.strip() for n in names_raw.split(",")] if names_raw else None
                    self._send_json(service.indicator_values(
                        symbol=symbol,
                        timeframe=query.get("timeframe", [DEFAULT_TIMEFRAME])[0],
                        names=names,
                        at_ts=_int_param(query, "at_ts"),
                    ))
                elif path == "/api/quality":
                    self._send_json(service.quality_report(
                        symbol=query.get("symbol", [None])[0],
                        timeframe=query.get("timeframe", [DEFAULT_TIMEFRAME])[0],
                    ))
                elif path.startswith("/api/v19/"):
                    if validation_service is None:
                        raise ValueError("V1.9 validation service not configured")
                    self._send_json(_v19_payload(validation_service, path, query))
                elif path.startswith("/api/v18/"):
                    if historical_service is None:
                        raise ValueError("V1.8 historical-data service not configured")
                    self._send_json(_v18_payload(historical_service, path, query))
                elif path.startswith("/api/v16/"):
                    if decision_service is None:
                        raise ValueError("V1.6 decision service not configured")
                    self._send_json(_v16_payload(decision_service, path, query))
                elif path.startswith("/api/v15/"):
                    if research_service is None:
                        raise ValueError("V1.5 research service not configured")
                    self._send_json(_v15_payload(research_service, path, query))
                elif path.startswith("/api/v14/"):
                    if cross_service is None:
                        raise ValueError("V1.4 cross-asset service not configured")
                    self._send_json(_v14_payload(cross_service, path, query))
                elif path.startswith("/api/v13/"):
                    if asset_service is None:
                        raise ValueError("V1.3 asset intelligence service not configured")
                    self._send_json(_v13_payload(asset_service, path, query))
                elif path == "/api/replay/status":
                    self._send_json(service.replay_status())
                elif path == "/api/replay/candles":
                    session = service.replay_session
                    if session is None:
                        raise ValueError("no replay session configured; configure one first")
                    self._send_json({
                        "status": session.status(),
                        "items": session.visible(),
                    })
                else:
                    self._send_json({"error": f"unknown route {path}"}, status=404)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except FileNotFoundError as exc:
                self._send_json({"error": str(exc)}, status=503)
            except Exception as exc:  # noqa: BLE001 - surface as structured JSON
                self._send_json({"error": f"internal error: {exc}"}, status=500)

        def do_POST(self):
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            try:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b"{}"
                payload = json.loads(raw.decode("utf-8") or "{}")
                if path.startswith("/api/v19/"):
                    if validation_service is None:
                        raise ValueError("V1.9 validation service not configured")
                    self._send_json(_v19_post(validation_service, path, payload))
                elif path.startswith("/api/v18/"):
                    if historical_service is None:
                        raise ValueError("V1.8 historical-data service not configured")
                    self._send_json(_v18_post(historical_service, path, payload))
                elif path.startswith("/api/v16/"):
                    if decision_service is None:
                        raise ValueError("V1.6 decision service not configured")
                    self._send_json(_v16_post(decision_service, path, payload))
                elif path.startswith("/api/v15/"):
                    if research_service is None:
                        raise ValueError("V1.5 research service not configured")
                    self._send_json(_v15_post(research_service, path, payload))
                elif path == "/api/replay/control":
                    result = service.replay_control(
                        action=str(payload.get("action", "")),
                        value=payload.get("value"),
                        symbol=payload.get("symbol"),
                        timeframe=payload.get("timeframe"),
                    )
                    self._send_json({"ok": True, "status": result})
                else:
                    self._send_json({"error": f"unknown route {path}"}, status=404)
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"error": f"internal error: {exc}"}, status=500)

    return Handler


def _v13_payload(asset_service, path: str, query: dict) -> dict:
    """Route /api/v13/... calls to the shared AssetIntelligenceService."""
    parts = [p for p in path.split("/") if p]  # ['api', 'v13', ...]
    rest = parts[2:]

    def q(name, default=None):
        values = query.get(name)
        return values[0] if values else default

    if rest == ["assets"]:
        return asset_service.list_assets()
    if len(rest) >= 2 and rest[0] == "assets":
        asset_id = rest[1]
        if len(rest) == 2:
            return asset_service.get_profile(asset_id)
        sub = rest[2]
        if sub == "statistics":
            return asset_service.get_statistics(asset_id)
        if sub == "patterns":
            return asset_service.get_patterns(asset_id)
        if sub == "research":
            return asset_service.get_research(asset_id)
        if sub == "limitations":
            return asset_service.get_limitations(asset_id)
        if sub == "dataset":
            return asset_service.get_dataset_info(asset_id)
        raise ValueError(f"unknown asset sub-resource {sub!r}")
    if rest == ["events"]:
        status = q("status")
        if status in ("monitoring", "developing"):
            return asset_service.get_active_events(asset_id=q("asset_id"), limit=_int_param(query, "limit") or 100)
        return asset_service.get_forecast_history(
            asset_id=q("asset_id"), horizon=q("horizon"), status=status,
            limit=_int_param(query, "limit") or 100,
        )
    if rest == ["events", "history"]:
        return asset_service.get_forecast_history(
            asset_id=q("asset_id"), horizon=q("horizon"), status=q("status"),
            limit=_int_param(query, "limit") or 100,
        )
    if len(rest) == 2 and rest[0] == "events":
        return asset_service.get_event_details(rest[1])
    if rest == ["evaluation"]:
        return asset_service.get_event_evaluation(asset_id=q("asset_id"), horizon=q("horizon"))
    raise ValueError(f"unknown V1.3 route {'/'.join(rest)!r}")


def _v14_payload(cross_service, path: str, query: dict) -> dict:
    """Route /api/v14/... calls to the shared CrossAssetService."""
    parts = [p for p in path.split("/") if p]  # ['api', 'v14', ...]
    rest = parts[2:]

    def q(name, default=None):
        values = query.get(name)
        return values[0] if values else default

    def qi(name, default=None):
        return _int_param(query, name) or default

    if rest == ["correlation", "matrix"]:
        return cross_service.get_correlation_matrix(
            method=q("method", "pearson"), timeframe=q("timeframe", "5m"),
            start_ts=qi("start_ts"), end_ts=qi("end_ts"))
    if rest == ["correlation", "pair"]:
        a, b = q("asset_a"), q("asset_b")
        if not a or not b:
            raise ValueError("asset_a and asset_b query parameters are required")
        return cross_service.get_pairwise_correlation(a, b, method=q("method", "pearson"),
                                                      timeframe=q("timeframe", "5m"))
    if rest == ["correlation", "rolling"]:
        a, b = q("asset_a"), q("asset_b")
        if not a or not b:
            raise ValueError("asset_a and asset_b query parameters are required")
        return cross_service.get_rolling_correlation(
            a, b, window=qi("window", 50), method=q("method", "pearson"), timeframe=q("timeframe", "5m"))
    if rest == ["similarity"]:
        return cross_service.get_asset_similarity(asset_id=q("asset_id"), timeframe=q("timeframe", "5m"))
    if rest == ["similarity", "neighbours"]:
        asset_id = q("asset_id")
        if not asset_id:
            raise ValueError("asset_id query parameter is required")
        return cross_service.get_asset_neighbours(asset_id, k=qi("k", 3), timeframe=q("timeframe", "5m"))
    if rest == ["clusters"]:
        return cross_service.get_asset_clusters(k=qi("k", 2), timeframe=q("timeframe", "5m"))
    if len(rest) == 2 and rest[0] == "clusters":
        return cross_service.get_cluster_details(rest[1], k=qi("k", 2), timeframe=q("timeframe", "5m"))
    if rest == ["market", "overview"]:
        return cross_service.get_market_overview(timeframe=q("timeframe", "5m"))
    if rest == ["market", "regime"]:
        return cross_service.get_market_regime(timeframe=q("timeframe", "5m"))
    if rest == ["events"]:
        return cross_service.get_cross_asset_events(category=q("category"), limit=qi("limit", 100))
    if len(rest) == 2 and rest[0] == "events":
        return cross_service.get_cross_asset_event_details(rest[1])
    if rest == ["experiments"]:
        return cross_service.get_cross_asset_experiment_results(kind=q("kind"), limit=qi("limit", 100))
    raise ValueError(f"unknown V1.4 route {'/'.join(rest)!r}")



def _v15_payload(research_service, path: str, query: dict) -> dict:
    """Route /api/v15/... GET calls to the shared ResearchService."""
    parts = [p for p in path.split("/") if p]  # ['api', 'v15', ...]
    rest = parts[2:]

    def q(name, default=None):
        values = query.get(name)
        return values[0] if values else default

    def qi(name, default=None):
        return _int_param(query, name) or default

    if rest == ["overview"]:
        return research_service.overview()
    if rest == ["system"]:
        return research_service.system_status()
    if rest == ["providers"]:
        return research_service.list_providers()
    if rest == ["instruments"]:
        return research_service.list_instruments()
    if len(rest) == 2 and rest[0] == "instruments":
        return research_service.get_instrument(rest[1])
    if len(rest) == 3 and rest[0] == "instruments" and rest[2] == "availability":
        return research_service.data_availability(rest[1])
    if rest == ["candles"]:
        symbol = q("symbol")
        if not symbol:
            raise ValueError("symbol query parameter is required")
        return research_service.get_candles_page(
            symbol, timeframe=q("timeframe", "5m"), limit=qi("limit", 1000),
            start_ts=qi("start_ts"), end_ts=qi("end_ts"))
    if rest == ["features"]:
        symbol = q("symbol")
        if not symbol:
            raise ValueError("symbol query parameter is required")
        names_raw = q("names")
        names = [n.strip() for n in names_raw.split(",")] if names_raw else None
        return research_service.get_feature_series(
            symbol, timeframe=q("timeframe", "5m"), names=names, limit=qi("limit", 1000))
    if rest == ["quality"]:
        symbol = q("symbol")
        if not symbol:
            raise ValueError("symbol query parameter is required")
        return research_service.get_data_quality(symbol, timeframe=q("timeframe", "5m"))
    if rest == ["strategies"]:
        return research_service.list_strategies()
    if len(rest) == 2 and rest[0] == "strategies":
        return research_service.get_strategy(rest[1])
    if rest == ["backtests"]:
        return research_service.list_backtests(
            strategy_id=q("strategy_id"), symbol=q("symbol"), limit=qi("limit", 50))
    if rest == ["backtests", "compare"]:
        ids_raw = q("ids", "")
        ids = [i.strip() for i in ids_raw.split(",") if i.strip()]
        return research_service.compare_backtests(ids)
    if len(rest) == 2 and rest[0] == "backtests":
        return research_service.get_backtest(rest[1])
    if len(rest) == 3 and rest[0] == "backtests" and rest[2] == "risk":
        return research_service.get_risk_report(rest[1])
    if len(rest) == 3 and rest[0] == "backtests" and rest[2] == "portfolio":
        return research_service.virtual_portfolio_summary(rest[1])
    if rest == ["experiments"]:
        return {"experiments": research_service.research_store.list_experiments(limit=qi("limit", 50))}
    if len(rest) == 2 and rest[0] == "experiments":
        exp = research_service.research_store.get_experiment(rest[1])
        if exp is None:
            raise ValueError(f"unknown experiment {rest[1]!r}")
        return exp
    if rest == ["model-evaluations"]:
        return research_service.list_model_evaluations(limit=qi("limit", 10))
    if len(rest) == 2 and rest[0] == "reports":
        return research_service.get_research_report(rest[1])
    raise ValueError(f"unknown V1.5 route {'/'.join(rest)!r}")


def _v15_post(research_service, path: str, payload: dict) -> dict:
    """POST /api/v15/* simulation/research actions (no real trading exists)."""
    parts = [p for p in path.split("/") if p]
    rest = parts[2:]
    if rest == ["backtests", "run"]:
        return research_service.run_backtest_experiment(
            symbol=str(payload.get("symbol", "")),
            timeframe=str(payload.get("timeframe", "5m")),
            strategy_id=str(payload.get("strategy_id", "ma_crossover")),
            params=payload.get("params") or {},
            config=payload.get("config") or {},
        )
    if rest == ["robustness", "run"]:
        return research_service.run_robustness(
            symbol=str(payload.get("symbol", "")),
            timeframe=str(payload.get("timeframe", "1h")),
            strategy_id=str(payload.get("strategy_id", "ma_crossover")),
            params=payload.get("params") or {},
            config=payload.get("config") or {},
        )
    if rest == ["ml", "run"]:
        return research_service.run_ml_comparison(
            symbol=str(payload.get("symbol", "")),
            timeframe=str(payload.get("timeframe", "5m")),
            horizon=int(payload.get("horizon", 12)),
        )
    if rest == ["analyst", "ask"]:
        return research_service.ask_analyst(
            str(payload.get("question", "")),
            timeframe=str(payload.get("timeframe", "5m")),
        )
    if rest == ["imports", "csv"]:
        file_path = str(payload.get("path", ""))
        if not file_path:
            raise ValueError("path is required")
        return research_service.import_csv(
            file_path,
            timeframe=str(payload.get("timeframe", "1d")),
            symbol=payload.get("symbol"),
        )
    raise ValueError(f"unknown V1.5 POST route {'/'.join(rest)!r}")



def _v16_payload(decision_service, path: str, query: dict) -> dict:
    """Route /api/v16/... GET calls to the shared DecisionIntelligenceService."""
    parts = [p for p in path.split("/") if p]
    rest = parts[2:]

    def q(name, default=None):
        values = query.get(name)
        return values[0] if values else default

    def qi(name, default=None):
        return _int_param(query, name) or default

    if rest == ["overview"]:
        return decision_service.overview()
    if rest == ["state"]:
        return decision_service.current_state(q("symbol", ""), q("timeframe", "5m"))
    if rest == ["decisions", "latest"]:
        return decision_service.latest_decision(q("symbol", ""), q("timeframe", "5m"))
    if rest == ["decisions"]:
        return decision_service.decision_history(q("symbol"), q("decision"), qi("limit", 100))
    if len(rest) == 2 and rest[0] == "decisions":
        return decision_service.get_decision(rest[1])
    if rest == ["snapshot"]:
        return decision_service.feature_snapshot(q("symbol", ""), q("timeframe", "5m"), ts=qi("ts"))
    if rest == ["scenarios"]:
        return decision_service.scenario_analysis(q("symbol", ""), q("timeframe", "5m"), horizon=qi("horizon", 12))
    if rest == ["replay", "status"]:
        return decision_service.replay_status(q("symbol"))
    if rest == ["evaluation"]:
        return decision_service.evaluation_report(q("symbol"))
    if rest == ["policies"]:
        return decision_service.model_policy_info()
    if rest == ["freshness"]:
        return decision_service.freshness_quality(q("symbol", ""), q("timeframe", "5m"))
    raise ValueError(f"unknown V1.6 route {'/'.join(rest)!r}")


def _v16_post(decision_service, path: str, payload: dict) -> dict:
    """POST /api/v16/* simulation/research actions (no real trading exists)."""
    parts = [p for p in path.split("/") if p]
    rest = parts[2:]
    if rest == ["replay", "run"]:
        return decision_service.run_replay(
            symbol=str(payload.get("symbol", "")),
            timeframe=str(payload.get("timeframe", "1h")),
            horizon=int(payload.get("horizon", 12)),
            policy=payload.get("policy") or {},
            config=payload.get("config") or {},
            receive_delay_bars=int(payload.get("receive_delay_bars", 0)),
        )
    if rest == ["decisions", "evaluate-live"]:
        return decision_service.evaluate_live(
            symbol=str(payload.get("symbol", "")),
            timeframe=str(payload.get("timeframe", "5m")),
            policy=payload.get("policy") or {},
        )
    if rest == ["robustness", "run"]:
        return decision_service.robustness(
            symbol=str(payload.get("symbol", "")),
            timeframe=str(payload.get("timeframe", "1h")),
            horizon=int(payload.get("horizon", 12)),
            policy=payload.get("policy") or {},
        )
    if rest == ["analyst", "ask"]:
        return decision_service.ask_decision_analyst(str(payload.get("question", "")))
    raise ValueError(f"unknown V1.6 POST route {'/'.join(rest)!r}")


def _v18_payload(historical_service, path: str, query: dict) -> dict:
    """V1.8 historical-data read models. Synthetic (Dataset B) and real
    (Dataset A — currently empty by design) data are always labelled and
    kept separate; nothing here fabricates observations."""
    def q(name, default=None):
        values = query.get(name)
        return values[0] if values else default

    def qi(name, default=None):
        raw = q(name)
        if raw is None:
            return default
        try:
            return int(raw)
        except (TypeError, ValueError):
            return default

    if path == "/api/v18/overview":
        return historical_service.overview()
    if path == "/api/v18/providers":
        return {"providers": historical_service.providers()}
    if path == "/api/v18/coverage":
        return historical_service.coverage()
    if path == "/api/v18/quality":
        return historical_service.quality()
    if path == "/api/v18/licensing":
        return historical_service.licensing()
    if path == "/api/v18/ingestion/runs":
        return {"runs": historical_service.runs(limit=qi("limit", 20))}
    if path == "/api/v18/ingestion/run":
        run_id = q("run_id")
        if not run_id:
            raise ValueError("run_id query parameter is required")
        run = historical_service.run(run_id)
        if run is None:
            raise ValueError(f"unknown ingestion run {run_id!r}")
        return {"run": run}
    raise ValueError(f"unknown V1.8 route {path}")


def _v18_post(historical_service, path: str, payload: dict) -> dict:
    """V1.8 actions: licensing gate checks and synthetic Dataset B ingestion
    into the sidecar historical store (never the live market store). No
    licensed/real provider can be invoked: none is configured, and the gate
    denies training-class purposes without EXPLICITLY_ALLOWED terms."""
    if path == "/api/v18/gate/check":
        provider_id = str(payload.get("provider_id") or "")
        purpose = str(payload.get("purpose") or "")
        if not provider_id or not purpose:
            raise ValueError("provider_id and purpose are required")
        return historical_service.gate_check(provider_id, purpose)
    if path == "/api/v18/ingest/dataset-b":
        timeframe = str(payload.get("timeframe") or "1d")
        instrument_id = payload.get("instrument_id") or None
        limit = payload.get("limit")
        return historical_service.ingest_dataset_b(
            timeframe=timeframe,
            instrument_id=str(instrument_id) if instrument_id else None,
            limit=int(limit) if limit is not None else None,
        )
    raise ValueError(f"unknown V1.8 POST route {path}")


def _v19_payload(validation_service, path: str, query: dict) -> dict:
    """V1.9 validation read models. Everything returned is SYNTHETIC
    validation evidence (adversarial fixtures on temp stores), never
    real-market performance."""
    if path == "/api/v19/overview":
        return validation_service.overview()
    if path == "/api/v19/validation/latest":
        latest = validation_service.latest()
        if latest is None:
            return {"status": "never_run",
                    "note": "POST /api/v19/validation/run to execute the adversarial suite"}
        return {"status": latest.get("status"), "run_id": latest.get("run_id"),
                "summary": latest.get("summary"), "results": latest.get("results")}
    raise ValueError(f"unknown V1.9 route {path}")


def _v19_post(validation_service, path: str, payload: dict) -> dict:
    """V1.9 actions: run the adversarial validation suite (synthetic
    fixtures only, temp stores, ~20s). Results persist to the provenance
    sidecar's validation_runs table."""
    if path == "/api/v19/validation/run":
        return validation_service.run_suite()
    raise ValueError(f"unknown V1.9 POST route {path}")


def make_server(service: MarketDataService, host: str, port: int, asset_service=None, cross_service=None, research_service=None, decision_service=None, historical_service=None, validation_service=None) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(service, asset_service=asset_service, cross_service=cross_service, research_service=research_service, decision_service=decision_service, historical_service=historical_service, validation_service=validation_service))


def _ticker(service: MarketDataService, stop: threading.Event, interval: float = 0.1) -> None:
    last = time.monotonic()
    while not stop.is_set():
        stop.wait(interval)
        now = time.monotonic()
        service.replay_advance(now - last)
        last = now


def main() -> int:
    parser = argparse.ArgumentParser(description="STOCKMIND market-data REST API")
    parser.add_argument("--db", default="data/store/market.db")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()

    service = MarketDataService(args.db)
    from asset_intelligence.service import AssetIntelligenceService

    asset_service = AssetIntelligenceService(db_path=args.db)
    from cross_asset_intelligence.service import CrossAssetService

    cross_service = CrossAssetService(db_path=args.db)
    from research_engine.service import ResearchService

    research_service = ResearchService(db_path=args.db, cross_service=cross_service)
    from decision_engine.service import DecisionIntelligenceService

    decision_service = DecisionIntelligenceService(db_path=args.db)
    from historical_data.service import HistoricalDataService

    historical_service = HistoricalDataService(db_path=args.db)
    from historical_data.validation import ValidationService

    validation_service = ValidationService(historical_service)
    server = make_server(service, args.host, args.port, asset_service=asset_service, cross_service=cross_service, research_service=research_service, decision_service=decision_service, historical_service=historical_service, validation_service=validation_service)
    stop = threading.Event()
    ticker = threading.Thread(target=_ticker, args=(service, stop), daemon=True)
    ticker.start()
    print(f"market-data API on http://{args.host}:{args.port} (db={args.db})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
