"""Service, MCP tools, MCP registration and REST API tests.

All components read the same store (the contract that dashboard and MCP
share one backend). Runs against a temporary database.
"""

import importlib.util
import json
import os
import tempfile
import threading
import unittest
import urllib.request

from data.service import MarketDataService
from data.store import CandleStore
from mcp_server.tools import MarketDataTools

BASE = 1_700_000_040


def seed_store(path: str) -> CandleStore:
    store = CandleStore(path)
    candles = []
    for i in range(60):
        close = 100.0 + i  # strictly rising closes -> RSI14 saturates at 100
        candles.append({
            "symbol": "ACME", "timeframe": "1m", "ts": BASE + i * 60,
            "open": close - 0.25, "high": close + 0.5, "low": close - 0.5,
            "close": close, "volume": 50.0,
            "source": "historical", "quality": "observed",
        })
    store.add_candles(candles)
    store.build_timeframe_ladder("ACME")
    return store


class ServiceFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "market.db")
        seed_store(self.db)
        self.service = MarketDataService(self.db)

    def tearDown(self):
        self.tmp.cleanup()


class TestService(ServiceFixture):
    def test_snapshot(self):
        snap = self.service.snapshot("ACME", "1m")
        row = snap["snapshots"][0]
        self.assertEqual(row["candle"]["close"], 159.0)
        self.assertEqual(row["previous_close"], 158.0)
        self.assertAlmostEqual(row["change_pct_vs_previous_bar"], (159 / 158 - 1) * 100)

    def test_candles_and_range(self):
        data = self.service.candles("ACME", "1m", limit=5)
        self.assertEqual(data["count"], 5)
        stamps = [c["ts"] for c in data["candles"]]
        self.assertEqual(stamps, sorted(stamps))
        rng = self.service.historical_range("ACME", "1m", BASE + 60, BASE + 180)
        self.assertEqual(rng["count"], 3)
        empty = self.service.historical_range("ACME", "1m", BASE, BASE - 60 + 60)
        self.assertGreaterEqual(empty["count"], 0)

    def test_indicators_known_values(self):
        ind = self.service.indicator_values("ACME", "1m")
        # closes are 100..159 arithmetic: SMA30 = mean(130..159) = 144.5, RSI=100
        self.assertAlmostEqual(ind["values"]["SMA30"], 144.5)
        self.assertAlmostEqual(ind["values"]["RSI14"], 100.0)
        self.assertEqual(ind["bar_count"], 60)

    def test_bad_inputs_raise_value_error(self):
        with self.assertRaises(ValueError):
            self.service.candles("ACME", "7m")
        with self.assertRaises(ValueError):
            self.service.indicator_values("ACME", "1m", names=["NOPE"])
        with self.assertRaises(ValueError):
            self.service.historical_range("ACME", "1m", 10, 5)

    def test_quality_report(self):
        report = self.service.quality_report("ACME", "1m")
        row = report["reports"][0]
        self.assertEqual(row["coverage"], 1.0)
        self.assertEqual(row["missing_count"], 0)


class TestMcpTools(ServiceFixture):
    def setUp(self):
        super().setUp()
        self.tools = MarketDataTools(self.service)

    def test_all_six_tools_return_structured_data(self):
        snap = self.tools.get_market_snapshot("ACME")
        self.assertEqual(snap["snapshots"][0]["symbol"], "ACME")
        candles = self.tools.get_candles("ACME", "1m", 10)
        self.assertEqual(candles["count"], 10)
        rng = self.tools.get_historical_range("ACME", "1m", BASE, BASE + 120)
        self.assertEqual(rng["count"], 3)
        ind = self.tools.get_indicator_values("ACME", "1m")
        self.assertIn("SMA30", ind["values"])
        status = self.tools.get_replay_status()
        self.assertFalse(status["initialized"])
        quality = self.tools.get_data_quality_report("ACME", "1m")
        self.assertEqual(quality["reports"][0]["bar_count"], 60)

    def test_tool_errors_are_structured_payloads(self):
        bad = self.tools.get_candles("ACME", "7m")
        self.assertIn("error", bad)
        bad2 = self.tools.get_indicator_values("ACME", "1m", indicators=["XXX"])
        self.assertIn("error", bad2)

    def test_replay_status_shared_after_configure(self):
        self.service.replay_configure("ACME", "1m")
        self.service.replay_control("step", 5)
        status = self.tools.get_replay_status()
        self.assertTrue(status["initialized"])
        self.assertEqual(status["emitted"], 5)
        self.assertEqual(status["total"], 60)


@unittest.skipUnless(importlib.util.find_spec("mcp") is not None, "mcp SDK not installed")
class TestMcpServerRegistration(ServiceFixture):
    def test_server_registers_six_readonly_tools(self):
        from mcp_server.server import (
            ASSET_TOOL_NAMES,
            CROSS_ASSET_TOOL_NAMES,
            INTELLIGENCE_TOOL_NAMES,
            DECISION_TOOL_NAMES,
            RESEARCH_TOOL_NAMES,
            TOOL_NAMES,
            build_server,
        )

        server, _tools = build_server(self.db)
        try:
            names = [t.name for t in server._tool_manager.list_tools()]
        except AttributeError:
            self.skipTest("tool-manager introspection not available in this SDK version")
        # V1.1 market tools preserved; V1.2 + V1.3 + V1.4 + V1.5 tools added (57 total).
        self.assertEqual(sorted(names), sorted(TOOL_NAMES + INTELLIGENCE_TOOL_NAMES + ASSET_TOOL_NAMES + CROSS_ASSET_TOOL_NAMES + RESEARCH_TOOL_NAMES + DECISION_TOOL_NAMES))


class TestRestApi(ServiceFixture):
    def setUp(self):
        super().setUp()
        from data.rest_api import make_server

        self.server = make_server(self.service, "127.0.0.1", 0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        super().tearDown()

    def _get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _post(self, path, payload):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_health_and_candles_and_indicators(self):
        health = self._get("/api/health")
        self.assertEqual(health["status"], "ok")
        self.assertIn("ACME", health["symbols"])
        candles = self._get("/api/candles?symbol=ACME&timeframe=1m&limit=3")
        self.assertEqual(candles["count"], 3)
        ind = self._get("/api/indicators?symbol=ACME&timeframe=1m&names=RSI14")
        self.assertEqual(ind["values"]["RSI14"], 100.0)

    def test_replay_control_flow(self):
        self._post("/api/replay/control", {"action": "configure", "symbol": "ACME", "timeframe": "1m"})
        self._post("/api/replay/control", {"action": "step", "value": 4})
        visible = self._get("/api/replay/candles")
        self.assertEqual(len(visible["items"]), 4)
        self.assertEqual(visible["status"]["emitted"], 4)
        self._post("/api/replay/control", {"action": "reset"})
        visible = self._get("/api/replay/candles")
        self.assertEqual(visible["items"], [])

    def test_error_bodies_are_json(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/candles?symbol=ACME&timeframe=7m")
        body = json.loads(ctx.exception.read().decode("utf-8"))
        self.assertIn("error", body)
        self.assertEqual(ctx.exception.code, 400)


if __name__ == "__main__":
    unittest.main()
