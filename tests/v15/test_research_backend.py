"""V1.5 backend: providers/instruments/quality, service, REST, MCP, analyst, ML."""

import csv
import json
import math
import os
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

from data.rest_api import make_handler
from data.service import MarketDataService
from data.store import CandleStore
from mcp_server.research_tools import ResearchTools
from research_engine.providers import UserCsvAdapter, list_providers
from research_engine.quality import evaluate_candles
from research_engine.service import ResearchService


def _seed(db, n=900):
    store = CandleStore(db)
    rows = []
    p = 100.0
    for i in range(n):
        p *= 1 + 0.003 * math.sin(i / 11) + 0.0003 + 0.001 * math.sin(i / 3.7)
        rows.append({
            "symbol": "SYNTH_NVDA", "ts": 1704067200 + 300 * i, "timeframe": "5m",
            "open": p, "high": p * 1.002, "low": p * 0.998, "close": p,
            "volume": 1000 + (i % 60) * 13, "source": "simulated", "quality": "simulated",
        })
    store.add_candles(rows)
    return store


class TestProvidersInstrumentsQuality(unittest.TestCase):
    def test_provider_registry_honesty(self):
        providers = {p["provider_id"]: p for p in list_providers()}
        self.assertEqual(providers["licensed_provider"]["status"], "not_configured")
        self.assertEqual(providers["licensed_provider"]["supported_intervals"], [])
        self.assertEqual(providers["synthetic_generator"]["candle_source"], "simulated")
        self.assertIn("USER RESPONSIBILITY", providers["user_csv"]["licensing"])

    def test_quality_detects_problems(self):
        good = [{
            "symbol": "T", "ts": 1704067200 + 300 * i, "timeframe": "5m",
            "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0,
            "volume": 10.0, "source": "historical", "quality": "observed",
        } for i in range(10)]
        bad = [dict(good[0]), dict(good[0])]  # duplicate
        bad[1]["high"] = 50.0  # high < low → invalid OHLC
        report = evaluate_candles(good + bad, "5m")
        checks = {c["check"]: c for c in report["checks"]}
        self.assertEqual(checks["duplicate_bars"]["status"], "invalid")
        self.assertEqual(report["overall_status"], "invalid")

    def test_instrument_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "t.db")
            _seed(db)
            svc = ResearchService(db_path=db)
            registry = svc.list_instruments()["instruments"]
            nvda = next(i for i in registry if i["internal_id"] == "SYNTH_NVDA")
            self.assertEqual(nvda["data_origin"], "synthetic")
            self.assertIsNone(nvda["sector"])  # never invented
            self.assertEqual(nvda["sector_status"], "unverified")
            self.assertEqual(nvda["availability"]["5m"]["bar_count"], 900)
            goog = next(i for i in registry if i["internal_id"] == "GOOGL")
            self.assertEqual(goog["availability"], {})  # no fabricated data


class TestResearchService(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "t.db")
        _seed(self.db)
        self.svc = ResearchService(db_path=self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def test_backtest_idempotent_and_stored(self):
        r1 = self.svc.run_backtest_experiment("NVDA", "5m", "ma_crossover", {"fast": 5, "slow": 20})
        self.assertTrue(r1["created"])
        self.assertEqual(r1["status"], "ok")
        r2 = self.svc.run_backtest_experiment("NVDA", "5m", "ma_crossover", {"fast": 5, "slow": 20})
        self.assertFalse(r2["created"])  # deterministic ID, no silent overwrite
        self.assertEqual(r1["backtest_id"], r2["backtest_id"])
        risk = self.svc.get_risk_report(r1["backtest_id"])
        self.assertIn("max_drawdown", risk["metrics"]["risk"])
        listed = self.svc.list_backtests(limit=10)["backtests"]
        self.assertEqual(len(listed), 1)

    def test_compare_backtests(self):
        a = self.svc.run_backtest_experiment("NVDA", "5m", "ma_crossover", {"fast": 5, "slow": 20})
        b = self.svc.run_backtest_experiment("NVDA", "5m", "cash")
        cmp = self.svc.compare_backtests([a["backtest_id"], b["backtest_id"]])
        self.assertEqual(len(cmp["comparison"]), 2)
        self.assertEqual(cmp["comparison"][1]["total_return"], 0.0)

    def test_analyst_unavailable_then_cited(self):
        fresh = ResearchService(db_path=self.db)
        ans = fresh.ask_analyst("Was performance consistent across walk-forward folds?")
        self.assertEqual(ans["status"], "inconclusive")  # says so, doesn't invent
        bt = self.svc.run_backtest_experiment("NVDA", "5m", "ma_crossover", {"fast": 5, "slow": 20})
        ans2 = self.svc.ask_analyst("Which strategy had the lowest historical drawdown?")
        self.assertEqual(ans2["status"], "answered")
        self.assertTrue(any(c["id"] == bt["backtest_id"] for c in ans2["citations"]))
        self.assertIn("not a real outcome", ans2["answer"])

    def test_ml_comparison_recorded(self):
        out = self.svc.run_ml_comparison("NVDA", "5m", horizon=12)
        self.assertEqual(out["status"], "ok")
        self.assertIn("persistence_zero", out["results"])
        self.assertIn("ridge", out["results"])
        evals = self.svc.list_model_evaluations()["model_evaluations"]
        self.assertEqual(len(evals), 1)

    def test_csv_import_daily(self):
        path = os.path.join(self.tmp.name, "hist.csv")
        with open(path, "w", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["date", "symbol", "open", "high", "low", "close", "volume"])
            ts = 1704067200
            for i in range(60):
                writer.writerow([ts + 86400 * i, "ZZZT", 100 + i, 101 + i, 99 + i, 100.5 + i, 5000])
            writer.writerow([ts, "ZZZT", -5, 1, 1, 1, 1])  # invalid row must be rejected, not stored
        adapter = UserCsvAdapter()
        parsed = adapter.parse_file(path, "1d")
        self.assertEqual(parsed["report"]["rejected_count"], 1)
        result = self.svc.import_csv(path, timeframe="1d", symbol="ZZZT")
        self.assertEqual(result["job"]["accepted"], 60)
        self.assertEqual(result["quality"]["overall_status"], "unverified")  # 1d grid caveat, honest
        avail = self.svc.data_availability("ZZZT")
        self.assertEqual(avail["availability"]["1d"]["bar_count"], 60)


class TestRestAndMcp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "t.db")
        _seed(self.db)
        self.svc = ResearchService(db_path=self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def test_rest_routes(self):
        market = MarketDataService(self.db)
        server = ThreadingHTTPServer(("127.0.0.1", 0),
                                     make_handler(market, research_service=self.svc))
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            def get(p):
                with urllib.request.urlopen(f"http://127.0.0.1:{port}{p}", timeout=120) as r:
                    return json.loads(r.read().decode())

            def post(p, body):
                req = urllib.request.Request(f"http://127.0.0.1:{port}{p}",
                                             data=json.dumps(body).encode(),
                                             headers={"Content-Type": "application/json"}, method="POST")
                with urllib.request.urlopen(req, timeout=300) as r:
                    return json.loads(r.read().decode())

            overview = get("/api/v15/overview")
            self.assertIn("recent_backtests", overview)
            providers = get("/api/v15/providers")
            self.assertTrue(any(p["provider_id"] == "licensed_provider" for p in providers["providers"]))
            bt = post("/api/v15/backtests/run", {"symbol": "NVDA", "timeframe": "5m",
                                                 "strategy_id": "momentum", "params": {"lookback": 20}})
            self.assertEqual(bt["status"], "ok")
            risk = get(f"/api/v15/backtests/{bt['backtest_id']}/risk")
            self.assertIn("metrics", risk)
            ans = post("/api/v15/analyst/ask", {"question": "Did the strategy outperform the benchmark?"})
            self.assertIn("answer", ans)
            self.assertTrue(ans["citations"])
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                get("/api/v15/instruments/NOPE_XYZ")
            self.assertEqual(ctx.exception.code, 400)
        finally:
            server.shutdown()

    def test_mcp_tools_and_registration(self):
        tools = ResearchTools(self.svc)
        bt = self.svc.run_backtest_experiment("NVDA", "5m", "cash")
        got = tools.get_backtest_results(backtest_id=bt["backtest_id"])
        self.assertEqual(got["strategy_id"], "cash")
        self.assertIn("error", tools.get_backtest_results(backtest_id="BT_NOPE"))
        strategies = tools.list_research_strategies()
        self.assertEqual(len(strategies["strategies"]), 9)
        ans = tools.ask_research_analyst("Which strategy had the lowest historical drawdown?")
        self.assertEqual(ans["status"], "answered")
        self.assertNotIn("report_id", ans)  # MCP read-only: nothing persisted

        from mcp_server.server import (
            ASSET_TOOL_NAMES,
            CROSS_ASSET_TOOL_NAMES,
            INTELLIGENCE_TOOL_NAMES,
            DECISION_TOOL_NAMES,
            RESEARCH_TOOL_NAMES,
            TOOL_NAMES,
            build_server,
        )

        server, _ = build_server(self.db)
        names = [t.name for t in server._tool_manager.list_tools()]
        expected = sorted(TOOL_NAMES + INTELLIGENCE_TOOL_NAMES + ASSET_TOOL_NAMES
                          + CROSS_ASSET_TOOL_NAMES + RESEARCH_TOOL_NAMES + DECISION_TOOL_NAMES)
        self.assertEqual(sorted(names), expected)
        self.assertEqual(len(names), 57)


if __name__ == "__main__":
    unittest.main()
