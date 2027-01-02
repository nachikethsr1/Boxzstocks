"""Replay determinism/persistence, evaluation shape, REST/MCP, analyst (V1.6 §9/§13)."""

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
from decision_engine.service import DecisionIntelligenceService
from decision_engine.store import DecisionStore, decision_id
from mcp_server.decision_tools import DecisionTools


def _seed(db, n=800):
    store = CandleStore(db)
    rows, price = [], 100.0
    for i in range(n):
        price *= 1 + 0.004 * math.sin(i / 15) + 0.0008
        rows.append({
            "symbol": "SYNTH_NVDA", "ts": 1704067200 + 3600 * i, "timeframe": "1h",
            "open": price, "high": price * 1.003, "low": price * 0.997, "close": price,
            "volume": 1000 + (i % 40) * 11, "source": "simulated", "quality": "simulated",
        })
    store.add_candles(rows)


class TestReplayAndPersistence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "t.db")
        _seed(self.db)
        self.svc = DecisionIntelligenceService(db_path=self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def test_replay_deterministic_and_idempotent(self):
        r1 = self.svc.run_replay("NVDA", "1h", horizon=12)
        self.assertEqual(r1["status"], "ok")
        ev = r1["evaluation"]
        self.assertTrue(ev["total_decisions"] > 100)
        if ev["directional_accuracy"] is not None:
            self.assertGreaterEqual(ev["directional_accuracy"], 0.0)
            self.assertLessEqual(ev["directional_accuracy"], 1.0)
        created1 = r1["counts"]["decisions_created"]
        self.assertEqual(created1, ev["total_decisions"])
        r2 = self.svc.run_replay("NVDA", "1h", horizon=12)
        self.assertEqual(r2["counts"]["decisions_created"], 0)  # append-only idempotence
        self.assertEqual(r1["replay_id"], r2["replay_id"])
        self.assertEqual(r1["evaluation"]["decision_counts"], r2["evaluation"]["decision_counts"])

    def test_state_transitions_valid_chain(self):
        self.svc.run_replay("NVDA", "1h", horizon=12)
        hist = self.svc.decision_history("SYNTH_NVDA", limit=1000)["decisions"]
        hist = sorted(hist, key=lambda d: d["ts"])
        self.assertTrue(hist)
        for prev, cur in zip(hist, hist[1:]):
            # recorded state_before must chain (no contradictory jumps)
            self.assertEqual(cur["state_before"], prev["state_after"])
        for d in hist:
            if d["decision"] == "SELL":
                self.assertEqual(d["state_before"], "SIMULATED_POSITION_OPEN")
            if d["decision"] == "BUY":
                self.assertEqual(d["state_after"], "SIMULATED_POSITION_OPEN")

    def test_decision_append_only(self):
        store = DecisionStore(self.db)
        did = decision_id("X", 1, "SNAP_1", "NO_POSITION", "1.6.0", "m")
        rec = {"decision_id": did, "instrument": "X", "ts": 1, "decision": "WAIT",
               "state_before": "NO_POSITION", "state_after": "NO_POSITION",
               "policy": {}, "evaluation_status": "pending"}
        self.assertTrue(store.record_decision(rec))
        rec2 = dict(rec, decision="BUY")
        self.assertFalse(store.record_decision(rec2))  # never overwritten
        self.assertEqual(store.get_decision(did)["decision"], "WAIT")

    def test_evaluation_shape_and_brier(self):
        out = self.svc.run_replay("NVDA", "1h", horizon=12)
        ev = out["evaluation"]
        for key in ("decision_counts", "directional_accuracy", "confidence_calibration",
                    "scenario_brier_mean", "scenario_calibration", "accuracy_by_condition"):
            self.assertIn(key, ev)
        if ev["scenario_brier_mean"] is not None:
            self.assertGreaterEqual(ev["scenario_brier_mean"], 0.0)
        total_p = 0.0
        for name, cal in ev["scenario_calibration"].items():
            self.assertGreaterEqual(cal["realized_frequency"], 0.0)
            total_p += cal["realized_frequency"]
        if ev["scenario_calibration"]:
            self.assertAlmostEqual(total_p, 1.0, delta=0.02)

    def test_analyst_intents(self):
        fresh = DecisionIntelligenceService(db_path=self.db)
        ans = fresh.ask_decision_analyst("Why did the engine choose WAIT?")
        self.assertEqual(ans["status"], "unavailable")  # fresh DB: says so
        self.svc.run_replay("NVDA", "1h", horizon=12)
        ans2 = self.svc.ask_decision_analyst("Did the engine outperform a simple baseline?")
        self.assertEqual(ans2["status"], "answered")
        self.assertTrue(any(c["kind"] == "replay" for c in ans2["citations"]))

    def test_robustness_variants_run(self):
        self.svc.run_replay("NVDA", "1h", horizon=12)
        rob = self.svc.robustness("NVDA", "1h", horizon=12)
        self.assertIn("base", rob["variants"])
        self.assertIn("receive_delay_3bars_stale", rob["variants"])
        stale = rob["variants"]["receive_delay_3bars_stale"]
        # With 3-bar receive lag every observation is stale → decisions collapse to WAIT-only.
        self.assertLessEqual(set(stale["decision_counts"]), {"WAIT"})
        self.assertEqual(stale["directional_n"], 0)
        self.assertGreaterEqual(stale.get("skipped_not_fresh", 0), 700)


class TestRestAndMcp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "t.db")
        _seed(self.db)
        self.svc = DecisionIntelligenceService(db_path=self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def test_rest_routes(self):
        market = MarketDataService(self.db)
        server = ThreadingHTTPServer(("127.0.0.1", 0),
                                     make_handler(market, decision_service=self.svc))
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
                with urllib.request.urlopen(req, timeout=600) as r:
                    return json.loads(r.read().decode())

            overview = get("/api/v16/overview")
            self.assertIn("instrument_states", overview)
            state = get("/api/v16/state?symbol=NVDA&timeframe=1h")
            self.assertIn("state", state)
            replay = post("/api/v16/replay/run", {"symbol": "NVDA", "timeframe": "1h", "horizon": 12})
            self.assertEqual(replay["status"], "ok")
            latest = get("/api/v16/decisions/latest?symbol=SYNTH_NVDA&timeframe=1h")
            self.assertEqual(latest["source"], "stored")
            did = latest["decision_record"]["decision_id"]
            detail = get(f"/api/v16/decisions/{did}")
            self.assertIn("explanation", detail)
            scen = get("/api/v16/scenarios?symbol=NVDA&timeframe=1h&horizon=12")
            self.assertIn("scenarios", scen)
            ev = get("/api/v16/evaluation?symbol=SYNTH_NVDA")
            self.assertEqual(ev["status"], "ok")
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                get("/api/v16/decisions/DEC_NOPE")
            self.assertEqual(ctx.exception.code, 400)
        finally:
            server.shutdown()

    def test_mcp_tools_and_registration(self):
        tools = DecisionTools(self.svc)
        self.svc.run_replay("NVDA", "1h", horizon=12)
        latest = tools.get_latest_research_decision("SYNTH_NVDA", "1h")
        self.assertEqual(latest["source"], "stored")
        hist = tools.get_decision_history("SYNTH_NVDA", limit=5)
        self.assertEqual(hist["count"], 5)
        self.assertIn("error", tools.get_decision_explanation("DEC_NOPE"))
        info = tools.get_decision_model_policy_info()
        self.assertIn("default_policy", info)

        from mcp_server.server import (
            ASSET_TOOL_NAMES,
            CROSS_ASSET_TOOL_NAMES,
            DECISION_TOOL_NAMES,
            INTELLIGENCE_TOOL_NAMES,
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
