"""V1.9 Stage 8 — performance & reproducibility (measured evidence).

Assertions are limited to exact determinism and finiteness/positivity of
measurements. Throughput numbers are recorded as evidence in the suite
payload; no fragile wall-clock thresholds are asserted.
"""

import tempfile
import unittest
from datetime import date
from pathlib import Path

from historical_data.validation import (
    NOW_TS,
    _Stack,
    _records,
    _session_bars,
    run_validation_suite,
)


class TestDeterminism(unittest.TestCase):
    def test_repeat_ingest_identical_everywhere(self):
        def build(td):
            stack = _Stack(Path(td))
            stack.register("prov_a", "ACME", "XTST")
            bars = _session_bars(date(2027, 1, 4)) + _session_bars(date(2027, 1, 5))
            stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", bars))
            stack.ingest("prov_a")
            return stack

        with tempfile.TemporaryDirectory() as td1, tempfile.TemporaryDirectory() as td2:
            s1, s2 = build(td1), build(td2)
            sym = s1.mapping.engine_symbol("EQ:XTST:ACME")
            self.assertEqual(s1.stored(sym), s2.stored(sym))
            h1 = sorted(r["content_hash"] for r in
                        s1.provenance.provenance_for("EQ:XTST:ACME", "5m", limit=1000))
            h2 = sorted(r["content_hash"] for r in
                        s2.provenance.provenance_for("EQ:XTST:ACME", "5m", limit=1000))
            self.assertEqual(h1, h2)
            self.assertEqual(len(h1), 156)

    def test_resume_after_limit_regression_d11(self):
        with tempfile.TemporaryDirectory() as td:
            stack = _Stack(Path(td))
            stack.register("prov_a", "ACME", "XTST")
            bars = _session_bars(date(2027, 1, 4)) + _session_bars(date(2027, 1, 5))
            stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", bars))
            partial = stack.ingest("prov_a", limit=60)
            self.assertEqual(partial["accepted"], 60)
            resumed = stack.engine.resume(partial["run_id"]).to_dict()
            self.assertEqual(resumed["resumed_skipped"], 60)
            self.assertEqual(resumed["accepted"], 96)
            sym = stack.mapping.engine_symbol("EQ:XTST:ACME")
            self.assertEqual(len(stack.stored(sym)), 156)


class TestSuiteReproducibility(unittest.TestCase):
    """The suite itself must be deterministic in statuses and in the
    replay emission hash (throughput timings may vary and are not compared)."""

    @classmethod
    def setUpClass(cls):
        cls.first = run_validation_suite()

    def test_benchmark_evidence_present_and_positive(self):
        s81 = next(s for s in self.first["scenarios"] if s["id"] == "S8.1")
        ev = s81["evidence"]
        self.assertEqual(ev["ingest_records"], 20000)
        for key in ("ingest_records_per_second", "validation_records_per_second",
                    "mapping_resolutions_per_second", "replay_bars_per_second"):
            self.assertGreater(ev[key], 0, key)
        self.assertGreater(ev["db_growth_bytes"], 0)
        self.assertTrue(ev["replay_deterministic"])
        self.assertEqual(len(ev["replay_emission_hash"]), 64)

    def test_second_run_same_statuses(self):
        second = run_validation_suite()
        s1 = {s["id"]: s["status"] for s in self.first["scenarios"]}
        s2 = {s["id"]: s["status"] for s in second["scenarios"]}
        self.assertEqual(s1, s2)
        h1 = next(s for s in self.first["scenarios"] if s["id"] == "S8.1")["evidence"]["replay_emission_hash"]
        h2 = next(s for s in second["scenarios"] if s["id"] == "S8.1")["evidence"]["replay_emission_hash"]
        self.assertEqual(h1, h2)


if __name__ == "__main__":
    unittest.main()
