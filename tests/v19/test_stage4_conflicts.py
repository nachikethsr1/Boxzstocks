"""V1.9 Stage 4 — multi-provider conflict validation (D5/D6 deep checks)."""

import tempfile
import unittest
from datetime import date
from pathlib import Path

from historical_data.validation import _Stack, _records, _session_bars


def _stack(tmp):
    stack = _Stack(Path(tmp))
    stack.register("prov_a", "ACME", "XTST")
    stack.register("prov_b", "ACME", "XTST")
    stack.register("prov_c", "ACME", "XTST")
    return stack


class TestProviderPriorityRules(unittest.TestCase):
    def test_equal_ranks_never_supersede(self):
        with tempfile.TemporaryDirectory() as td:
            stack = _stack(td)
            bars = _session_bars(date(2027, 1, 4))[:3]
            alt = [dict(b, close=b["close"] + 5, high=b["high"] + 5) for b in bars]
            stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", bars))
            stack.add_provider("prov_b", _records("prov_b", "ACME", "XTST", "5m", alt))
            stack.ingest("prov_a")
            rep = stack.ingest("prov_b", provider_priority={"prov_a": 1, "prov_b": 1})
            self.assertEqual(rep["priority_replacements"], 0)
            self.assertEqual(rep["conflicts"], 3)
            self.assertEqual(stack.provenance.conflict_resolutions(), [])
            sym = stack.mapping.engine_symbol("EQ:XTST:ACME")
            self.assertEqual(stack.stored(sym)[0]["close"], bars[0]["close"])

    def test_unranked_provider_is_lowest_priority(self):
        with tempfile.TemporaryDirectory() as td:
            stack = _stack(td)
            bars = _session_bars(date(2027, 1, 4))[:3]
            alt = [dict(b, close=b["close"] + 5, high=b["high"] + 5) for b in bars]
            stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", bars))
            stack.add_provider("prov_b", _records("prov_b", "ACME", "XTST", "5m", alt))
            stack.ingest("prov_a")  # unranked author
            rep = stack.ingest("prov_b", provider_priority={"prov_b": 5})
            self.assertEqual(rep["priority_replacements"], 3)
            sym = stack.mapping.engine_symbol("EQ:XTST:ACME")
            self.assertEqual(stack.stored(sym)[0]["close"], alt[0]["close"])

    def test_resolution_log_contents(self):
        with tempfile.TemporaryDirectory() as td:
            stack = _stack(td)
            bars = _session_bars(date(2027, 1, 4))[:2]
            alt = [dict(b, close=b["close"] + 5, high=b["high"] + 5) for b in bars]
            stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", bars))
            stack.add_provider("prov_b", _records("prov_b", "ACME", "XTST", "5m", alt))
            stack.ingest("prov_a")
            rep = stack.ingest("prov_b", provider_priority={"prov_b": 0, "prov_a": 2})
            self.assertEqual(rep["priority_replacements"], 2)
            resolutions = stack.provenance.conflict_resolutions(limit=10)
            self.assertEqual(len(resolutions), 2)
            for row in resolutions:
                self.assertEqual(row["winner_provider"], "prov_b")
                self.assertEqual(row["loser_providers"], "prov_a")
                self.assertEqual(row["policy"], "provider_priority")
                self.assertEqual(row["ingestion_run_id"], rep["run_id"])
                self.assertIn("superseded by", row["detail"])
            # displaced provenance retained: both authors still auditable
            authors = stack.provenance.provenance_at("EQ:XTST:ACME", "5m", bars[0]["ts"])
            self.assertEqual(sorted(a["provider_id"] for a in authors), ["prov_a", "prov_b"])

    def test_three_provider_chain(self):
        with tempfile.TemporaryDirectory() as td:
            stack = _stack(td)
            base = _session_bars(date(2027, 1, 4))[:2]
            a_bars = base
            b_bars = [dict(b, close=b["close"] + 1, high=b["high"] + 1) for b in base]
            c_bars = [dict(b, close=b["close"] + 9, high=b["high"] + 9) for b in base]
            stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", a_bars))
            stack.add_provider("prov_b", _records("prov_b", "ACME", "XTST", "5m", b_bars))
            stack.add_provider("prov_c", _records("prov_c", "ACME", "XTST", "5m", c_bars))
            stack.ingest("prov_a")
            sym = stack.mapping.engine_symbol("EQ:XTST:ACME")
            # B (rank 1) supersedes A (rank 3)
            r_b = stack.ingest("prov_b", provider_priority={"prov_b": 1, "prov_a": 3, "prov_c": 2})
            self.assertEqual(r_b["priority_replacements"], 2)
            self.assertEqual(stack.stored(sym)[0]["close"], b_bars[0]["close"])
            # C (rank 2) cannot supersede B (rank 1)
            r_c = stack.ingest("prov_c", provider_priority={"prov_b": 1, "prov_a": 3, "prov_c": 2})
            self.assertEqual(r_c["priority_replacements"], 0)
            self.assertEqual(r_c["conflicts"], 2)
            self.assertEqual(stack.stored(sym)[0]["close"], b_bars[0]["close"])

    def test_no_priority_configured_never_replaces(self):
        with tempfile.TemporaryDirectory() as td:
            stack = _stack(td)
            bars = _session_bars(date(2027, 1, 4))[:2]
            alt = [dict(b, close=b["close"] + 5, high=b["high"] + 5) for b in bars]
            stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", bars))
            stack.add_provider("prov_b", _records("prov_b", "ACME", "XTST", "5m", alt))
            stack.ingest("prov_a")
            rep = stack.ingest("prov_b")  # no priority arg
            self.assertEqual(rep["priority_replacements"], 0)
            self.assertEqual(stack.provenance.conflict_resolutions(), [])


class TestConflictEvidencePreserved(unittest.TestCase):
    def test_quarantine_record_json_preserves_original_delivery(self):
        import json

        with tempfile.TemporaryDirectory() as td:
            stack = _stack(td)
            bars = _session_bars(date(2027, 1, 4))[:2]
            alt = [dict(b, close=b["close"] + 7, high=b["high"] + 7) for b in bars]
            stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", bars))
            stack.add_provider("prov_b", _records(
                "prov_b", "ACME", "XTST", "5m", alt, source_ref="provB:batch-77"))
            stack.ingest("prov_a")
            stack.ingest("prov_b")
            with stack.provenance._connect() as conn:
                raw = conn.execute(
                    "SELECT record_json FROM quarantine WHERE reason='CONFLICT_WITH_STORED_ENGINE'"
                ).fetchall()
            self.assertEqual(len(raw), 2)
            rec = json.loads(raw[0][0])
            # the losing provider's ORIGINAL values remain fully auditable
            self.assertEqual(rec["provider_id"], "prov_b")
            self.assertEqual(rec["source_ref"], "provB:batch-77")
            self.assertEqual(rec["close"], alt[0]["close"])


if __name__ == "__main__":
    unittest.main()
