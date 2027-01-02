"""End-to-end vertical-slice integration test.

feed (Python mirror of the Rust generator) -> validation (mirrored rules)
-> PyTorch inference bundle -> compiled C++ engine -> state.json invariants.

Run:  python3 -m unittest tests.integration.test_vertical_slice -v
Requires torch + the C++ engine (built automatically via make if missing).
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

ENGINE = os.path.join(ROOT, "core/cpp-engine/build/stockmind-engine")


def ensure_engine():
    if os.path.isfile(ENGINE):
        return
    subprocess.run(["make", "-C", os.path.join(ROOT, "core/cpp-engine")], check=True, cwd=ROOT)


def trending_ticks(n_per_symbol=400, symbols=("ACME", "NOVQ")):
    """Deterministic rising fictional ticks (alternating symbols)."""
    starts = {"ACME": 100.0, "NOVQ": 50.0}
    prices = dict(starts)
    ticks = []
    seq = 0
    for i in range(n_per_symbol):
        for symbol in symbols:
            seq += 1
            prices[symbol] *= 1.0012
            px = prices[symbol]
            spread = px * 0.002
            ticks.append(
                {
                    "seq": seq,
                    "symbol": symbol,
                    "ts": 1700000000 + seq,
                    "bid": round(px - spread / 2, 6),
                    "ask": round(px + spread / 2, 6),
                    "last": round(px, 6),
                    "volume": 2000.0,
                }
            )
    return ticks


class TestVerticalSlice(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ensure_engine()
        import torch

        from intelligence.architecture.model import ModelConfig, StockMindTransformer
        from intelligence.datasets.fictional import generate_universe
        from intelligence.inference.predict import TorchPredictor, predict_universe

        cls.tmp = tempfile.TemporaryDirectory()
        tmp = cls.tmp.name

        ticks = trending_ticks()
        cls.n_ticks = len(ticks)
        tick_path = os.path.join(tmp, "ticks.jsonl")
        with open(tick_path, "w", encoding="utf-8") as fh:
            for tick in ticks:
                fh.write(json.dumps(tick) + "\n")
        cls.tick_path = tick_path

        # Small untrained sibling model purely to prove the inference->engine
        # contract; production path trains the ~11M-param default model.
        cfg = ModelConfig(
            input_dim=12, d_model=64, nhead=4, num_layers=1,
            dim_feedforward=128, seq_len=32, horizons=(5, 20, 60), dropout=0.0,
        )
        torch.manual_seed(0)
        model = StockMindTransformer(cfg)
        predictor = TorchPredictor(model)
        bars = generate_universe(seed=99, symbols=("ACME", "NOVQ"), n_bars=300)
        bundle = predict_universe(
            predictor, bars, model_name="integration-test-model",
            parameters=sum(p.numel() for p in model.parameters()),
            trained_on="integration-test (untrained)",
        )
        cls.predictions_path = os.path.join(tmp, "predictions.json")
        with open(cls.predictions_path, "w", encoding="utf-8") as fh:
            json.dump(bundle, fh)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_engine(self, mode: str) -> dict:
        out = os.path.join(self.tmp.name, f"state-{mode}.json")
        subprocess.run(
            [
                ENGINE,
                "--ticks", self.tick_path,
                "--mode", os.path.join(ROOT, f"configs/modes/{mode}.json"),
                "--global", os.path.join(ROOT, "configs/global.json"),
                "--predictions", self.predictions_path,
                "--out", out,
            ],
            check=True, cwd=ROOT, capture_output=True, text=True,
        )
        with open(out, encoding="utf-8") as fh:
            return json.load(fh)

    def test_state_schema_and_accounting(self):
        state = self.run_engine("balanced")
        for key in ("schema_version", "mode", "cash", "equity", "positions",
                    "trades", "symbols", "risk", "stats", "series", "predictions"):
            self.assertIn(key, state)
        self.assertEqual(state["ticks_processed"], self.n_ticks)
        self.assertEqual(state["mode"], "BALANCED")
        # Accounting identity: equity == initial + realized + unrealized.
        lhs = state["equity"]
        rhs = state["initial_cash"] + state["realized_pnl"] + state["unrealized_pnl"]
        self.assertAlmostEqual(lhs, rhs, delta=max(1e-6, state["initial_cash"] * 1e-9))
        # Equity == cash + Σ position market values.
        pos_value = sum(p["market_value"] for p in state["positions"])
        # state.json numbers are printed with %.10g, so allow serialization rounding.
        self.assertAlmostEqual(state["equity"], state["cash"] + pos_value, delta=0.05)
        # Every trade references a known fictional symbol.
        symbols = {s["symbol"] for s in state["symbols"]}
        for trade in state["trades"]:
            self.assertIn(trade["symbol"], symbols)
            self.assertGreater(trade["price"], 0)

    def test_high_mode_trades_more_or_equal_on_trend(self):
        low = self.run_engine("low")
        high = self.run_engine("high")
        self.assertGreaterEqual(high["stats"]["orders_filled"], 1)
        self.assertGreaterEqual(
            high["stats"]["orders_filled"], low["stats"]["orders_filled"]
        )

    def test_python_validator_agrees_on_generated_ticks(self):
        from data.validation.validate import validate_lines

        with open(self.tick_path, encoding="utf-8") as fh:
            accepted, errors = validate_lines(fh.readlines())
        self.assertEqual(errors, [])
        self.assertEqual(len(accepted), self.n_ticks)


if __name__ == "__main__":
    unittest.main()
