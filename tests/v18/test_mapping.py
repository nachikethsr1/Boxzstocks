"""V1.8 instrument-mapping tests."""

import tempfile
import unittest
from datetime import datetime, timezone

from historical_data.mapping import (
    AmbiguousSymbolError,
    InstrumentMappingStore,
    InstrumentRecord,
    MappingError,
    SymbolRename,
    UnknownInstrumentError,
    UnmappedSymbolError,
    is_engine_symbol,
    register_dataset_b,
)
from historical_data.provenance import ProvenanceStore


def epoch(y, m, d):
    return int(datetime(y, m, d, tzinfo=timezone.utc).timestamp())


def small_store(symbol_registry=None):
    return InstrumentMappingStore(
        instruments=[
            InstrumentRecord("EQ:XNAS:NVDA", "NVDA", exchange_code="XNAS", verification_status="VERIFIED_METADATA"),
            InstrumentRecord("EQ:XNSE:RELIANCE", "RELIANCE", exchange_code="XNSE", verification_status="VERIFIED_METADATA"),
            InstrumentRecord("EQ:XBOM:RELIANCE", "RELIANCE", exchange_code="XBOM", verification_status="SOURCE_PENDING"),
            InstrumentRecord("EQ:XNAS:META", "META", exchange_code="XNAS", verification_status="VERIFIED_METADATA"),
        ],
        symbol_registry=symbol_registry,
    )


class TestDatasetCLoad(unittest.TestCase):
    def test_loads_23_exchange_qualified_instruments(self):
        store = InstrumentMappingStore.load_dataset_c()
        records = store.list_instruments()
        self.assertEqual(len(records), 23)
        nvda = store.require("EQ:XNAS:NVDA")
        self.assertEqual((nvda.symbol, nvda.exchange_code), ("NVDA", "XNAS"))
        self.assertEqual(store.require("EQ:XNSE:WIPRO").verification_status, "SOURCE_PENDING")
        self.assertEqual(store.exchange_of("IDX:XNSE:NIFTY50"), "XNSE")
        self.assertEqual(set(store.exchanges()), {"XNAS", "XNYS", "XNSE", "XBOM"})
        with self.assertRaises(UnknownInstrumentError):
            store.require("EQ:XXXX:NOPE")


class TestResolve(unittest.TestCase):
    def test_exact_and_bare_unique_resolution(self):
        store = small_store()
        store.register_provider_symbol("mock", "NVDA", "XNAS", "EQ:XNAS:NVDA")
        self.assertEqual(store.resolve("mock", "NVDA", "XNAS"), "EQ:XNAS:NVDA")
        self.assertEqual(store.resolve("mock", "nvda"), "EQ:XNAS:NVDA")  # case-insensitive

    def test_ambiguous_bare_symbol_never_guessed(self):
        store = small_store()
        store.register_provider_symbol("mock", "REL", "XNSE", "EQ:XNSE:RELIANCE")
        store.register_provider_symbol("mock", "REL", "XBOM", "EQ:XBOM:RELIANCE")
        with self.assertRaises(AmbiguousSymbolError):
            store.resolve("mock", "REL")
        self.assertEqual(store.resolve("mock", "REL", "XBOM"), "EQ:XBOM:RELIANCE")

    def test_exchange_qualified_request_never_merges_exchanges(self):
        store = small_store()
        store.register_provider_symbol("mock", "RELIANCE", "XNSE", "EQ:XNSE:RELIANCE")
        with self.assertRaises(UnmappedSymbolError):
            store.resolve("mock", "RELIANCE", "XBOM")  # must NOT fall back to XNSE

    def test_conflicting_registration_rejected(self):
        store = small_store()
        store.register_provider_symbol("mock", "NVDA", "XNAS", "EQ:XNAS:NVDA")
        with self.assertRaises(MappingError):
            store.register_provider_symbol("mock", "NVDA", "XNAS", "EQ:XNAS:META")

    def test_seeded_rename_fb_to_meta(self):
        store = InstrumentMappingStore.load_dataset_c()
        # old symbol after the rename date resolves to the same instrument
        self.assertEqual(
            store.resolve("anyone", "FB", None, at_ts=epoch(2024, 1, 1)), "EQ:XNAS:META"
        )
        # new symbol before the rename date resolves too (provider backfill)
        self.assertEqual(
            store.resolve("anyone", "META", None, at_ts=epoch(2021, 1, 1)), "EQ:XNAS:META"
        )

    def test_custom_rename_window(self):
        store = small_store()
        store.add_rename(SymbolRename("EQ:XNAS:NVDA", "NVDA_OLD", "NVDA", epoch(2020, 1, 1), "test"))
        self.assertEqual(store.resolve("p", "NVDA_OLD", None, at_ts=epoch(2021, 1, 1)), "EQ:XNAS:NVDA")


class TestEngineSymbols(unittest.TestCase):
    def test_minted_symbols_are_engine_safe_and_exchange_scoped(self):
        store = small_store()
        sym_nse = store.engine_symbol("EQ:XNSE:RELIANCE")
        sym_bom = store.engine_symbol("EQ:XBOM:RELIANCE")
        self.assertNotEqual(sym_nse, sym_bom)  # never merged
        for sym in (sym_nse, sym_bom, store.engine_symbol("EQ:XNAS:NVDA")):
            self.assertTrue(is_engine_symbol(sym), sym)
            self.assertLessEqual(len(sym), 12)
        self.assertEqual(store.engine_symbol("EQ:XNAS:NVDA"), "XNAS_NVDA")

    def test_preferred_symbol_honored_when_valid(self):
        store = small_store()
        self.assertEqual(
            store.engine_symbol("EQ:XNAS:NVDA", preferred="SYNTHF0001"), "SYNTHF0001"
        )

    def test_persistence_across_store_instances(self):
        with tempfile.TemporaryDirectory() as tmp:
            prov = ProvenanceStore(f"{tmp}/prov.db")
            first = small_store(symbol_registry=prov)
            minted = first.engine_symbol("EQ:XNSE:RELIANCE")
            second = small_store(symbol_registry=prov)
            self.assertEqual(second.engine_symbol("EQ:XNSE:RELIANCE"), minted)


class TestDatasetBRegistration(unittest.TestCase):
    def test_register_dataset_b_identity_mapping(self):
        store = InstrumentMappingStore.load_dataset_c()
        count = register_dataset_b(store)
        self.assertEqual(count, 189)
        resolved = store.resolve("dataset_b_synthetic", "SYNTHF0001", "XSYN")
        self.assertEqual(resolved, "SYN:XSYN:F0001")
        self.assertEqual(store.engine_symbol(resolved), "SYNTHF0001")


if __name__ == "__main__":
    unittest.main()
