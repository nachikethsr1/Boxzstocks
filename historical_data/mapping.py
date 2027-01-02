"""Instrument mapping layer (V1.8 §4).

Canonical identity is the Dataset C exchange-qualified ``instrument_id``
(``EQ:XNAS:NVDA``, ``EQ:XNSE:RELIANCE``, ``IDX:XNSE:NIFTY50`` …). Provider
symbols are resolved to canonical IDs only through explicit registrations —
an exchange-qualified request **never** falls back to another exchange, and
an ambiguous bare symbol is an error, never a guess. Two exchanges therefore
can never be merged into one instrument accidentally.

Engine storage uses bare symbols matching ``data.ingestion.candles``
(``^[A-Z][A-Z0-9._-]{0,11}$``), which cannot contain ``:``. The store mints a
unique, exchange-scoped engine symbol per instrument (persisted via the
provenance store when available) — e.g. ``EQ:XNSE:RELIANCE`` → ``XNSE_RELIANC``
and ``EQ:XBOM:RELIANCE`` (if ever registered) → a *different* symbol.
Original provider identifiers are preserved in registrations/provenance.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATASET_C_ROOT = REPO_ROOT / "STOCKMIND_DATA_PREPARATION" / "prepared_dataset_c"
DEFAULT_DATASET_B_ROOT = REPO_ROOT / "STOCKMIND_DATA_PREPARATION" / "prepared_dataset_b"

# Identical grammar to data.ingestion.candles._SYMBOL_RE (kept in sync by test).
ENGINE_SYMBOL_RE = re.compile(r"^[A-Z][A-Z0-9._-]{0,11}$")
_SANITIZE_RE = re.compile(r"[^A-Z0-9._-]+")


class MappingError(Exception):
    pass


class UnknownInstrumentError(MappingError):
    pass


class UnmappedSymbolError(MappingError):
    pass


class AmbiguousSymbolError(MappingError):
    pass


def _epoch(year: int, month: int, day: int) -> int:
    return int(datetime(year, month, day, tzinfo=timezone.utc).timestamp())


@dataclass(frozen=True)
class InstrumentRecord:
    instrument_id: str
    symbol: str
    company_name: str = ""
    exchange_code: str = ""
    exchange_name: str = ""
    country: str = ""
    currency: str = ""
    asset_type: str = ""
    listing_status: str = ""
    verification_status: str = ""  # VERIFIED_METADATA | SOURCE_PENDING | SYNTHETIC_PREPARED
    company_id: str = ""


@dataclass(frozen=True)
class SymbolRename:
    """A dated ticker rename for one instrument (old symbol valid before
    effective_ts, new symbol from effective_ts). Prices are not adjusted by
    renames — see corporate_actions (factor 1.0, audited)."""

    instrument_id: str
    old_symbol: str
    new_symbol: str
    effective_ts: int
    source: str = ""


@dataclass(frozen=True)
class ProviderSymbolEntry:
    provider_id: str
    provider_symbol: str
    exchange_code: str
    instrument_id: str
    valid_from_ts: int | None = None
    valid_to_ts: int | None = None  # exclusive


# Documented from Dataset C metadata (instruments.csv META row cites the
# investor.atmeta.com ticker-change announcement dated 2022-06-09).
SEEDED_RENAMES: tuple[SymbolRename, ...] = (
    SymbolRename(
        instrument_id="EQ:XNAS:META",
        old_symbol="FB",
        new_symbol="META",
        effective_ts=_epoch(2022, 6, 9),
        source="Dataset C instruments.csv META reference (announcement 2022-06-09)",
    ),
)


def sanitize_engine_symbol(text: str) -> str:
    cleaned = _SANITIZE_RE.sub("_", str(text).strip().upper()).strip("_")
    if cleaned and not cleaned[0].isalpha():
        cleaned = "X" + cleaned
    return cleaned


def is_engine_symbol(text: str) -> bool:
    return bool(ENGINE_SYMBOL_RE.match(text or ""))


class InstrumentMappingStore:
    """Canonical instrument registry + provider-symbol mapping + renames +
    engine-symbol minting. ``symbol_registry`` is an optional persistent
    back-end (historical_data.provenance.ProvenanceStore satisfies it)."""

    def __init__(
        self,
        instruments: list[InstrumentRecord] | None = None,
        exchanges: dict | None = None,
        renames: list[SymbolRename] | tuple[SymbolRename, ...] = (),
        symbol_registry=None,
    ) -> None:
        self._by_id: dict[str, InstrumentRecord] = {}
        self._exchanges: dict = dict(exchanges or {})
        self._renames: list[SymbolRename] = list(renames)
        self._entries: list[ProviderSymbolEntry] = []
        self._symbol_registry = symbol_registry
        self._engine_symbols: dict[str, str] = {}  # instrument_id -> engine_symbol (session cache)
        for record in instruments or []:
            self.add_instruments([record])

    # -- construction ------------------------------------------------------

    @classmethod
    def load_dataset_c(
        cls,
        root: str | Path = DEFAULT_DATASET_C_ROOT,
        symbol_registry=None,
        renames: tuple[SymbolRename, ...] = SEEDED_RENAMES,
    ) -> "InstrumentMappingStore":
        root = Path(root)
        instruments: list[InstrumentRecord] = []
        path = root / "instruments.csv"
        if path.is_file():
            with open(path, newline="", encoding="utf-8") as fh:
                for row in csv.DictReader(fh):
                    instruments.append(
                        InstrumentRecord(
                            instrument_id=row["instrument_id"].strip(),
                            symbol=row.get("symbol", "").strip().upper(),
                            company_name=row.get("company_name", "").strip(),
                            exchange_code=row.get("exchange_code", "").strip().upper(),
                            exchange_name=row.get("exchange_name", "").strip(),
                            country=row.get("country", "").strip(),
                            currency=row.get("currency", "").strip(),
                            asset_type=row.get("asset_type", "").strip(),
                            listing_status=row.get("listing_status", "").strip(),
                            verification_status=row.get("verification_status", "").strip(),
                            company_id=row.get("company_id", "").strip(),
                        )
                    )
        exchanges: dict = {}
        ex_path = root / "exchanges.csv"
        if ex_path.is_file():
            with open(ex_path, newline="", encoding="utf-8") as fh:
                for row in csv.DictReader(fh):
                    exchanges[row["exchange_code"].strip().upper()] = {
                        k: (v or "").strip() for k, v in row.items()
                    }
        return cls(instruments, exchanges, renames, symbol_registry=symbol_registry)

    def add_instruments(self, records: list[InstrumentRecord]) -> None:
        for record in records:
            existing = self._by_id.get(record.instrument_id)
            if existing is not None and existing != record:
                raise MappingError(
                    f"conflicting instrument record for {record.instrument_id!r}"
                )
            self._by_id[record.instrument_id] = record

    # -- canonical registry ------------------------------------------------

    def get(self, instrument_id: str) -> InstrumentRecord | None:
        return self._by_id.get(instrument_id)

    def require(self, instrument_id: str) -> InstrumentRecord:
        record = self.get(instrument_id)
        if record is None:
            raise UnknownInstrumentError(f"unknown instrument_id {instrument_id!r}")
        return record

    def list_instruments(
        self,
        exchange_code: str | None = None,
        verification_status: str | None = None,
    ) -> list[InstrumentRecord]:
        out = list(self._by_id.values())
        if exchange_code:
            out = [r for r in out if r.exchange_code == exchange_code.upper()]
        if verification_status:
            out = [r for r in out if r.verification_status == verification_status]
        return sorted(out, key=lambda r: r.instrument_id)

    def exchanges(self) -> dict:
        return dict(self._exchanges)

    def exchange_of(self, instrument_id: str) -> str:
        return self.require(instrument_id).exchange_code

    # -- renames -----------------------------------------------------------

    def add_rename(self, rename: SymbolRename) -> None:
        if self._by_id and rename.instrument_id not in self._by_id:
            raise UnknownInstrumentError(
                f"rename for unknown instrument {rename.instrument_id!r}"
            )
        self._renames.append(
            SymbolRename(
                rename.instrument_id,
                rename.old_symbol.strip().upper(),
                rename.new_symbol.strip().upper(),
                int(rename.effective_ts),
                rename.source,
            )
        )

    def renames_for(self, instrument_id: str) -> list[SymbolRename]:
        return [r for r in self._renames if r.instrument_id == instrument_id]

    def _rename_candidates(self, symbol: str, at_ts: int | None) -> set[str]:
        hits: set[str] = set()
        for rename in self._renames:
            if at_ts is None:
                if symbol in (rename.old_symbol, rename.new_symbol):
                    hits.add(rename.instrument_id)
            elif at_ts >= rename.effective_ts and symbol == rename.old_symbol:
                hits.add(rename.instrument_id)
            elif at_ts < rename.effective_ts and symbol == rename.new_symbol:
                # new symbol used before its effective date still identifies
                # the instrument (providers backfill adjusted symbol lists)
                hits.add(rename.instrument_id)
        return hits

    # -- provider symbol registration / resolution -------------------------

    @staticmethod
    def _window_ok(entry: ProviderSymbolEntry, at_ts: int | None) -> bool:
        if at_ts is None:
            return True
        if entry.valid_from_ts is not None and at_ts < entry.valid_from_ts:
            return False
        if entry.valid_to_ts is not None and at_ts >= entry.valid_to_ts:
            return False
        return True

    def register_provider_symbol(
        self,
        provider_id: str,
        provider_symbol: str,
        exchange_code: str,
        instrument_id: str,
        valid_from_ts: int | None = None,
        valid_to_ts: int | None = None,
    ) -> ProviderSymbolEntry:
        self.require(instrument_id)
        entry = ProviderSymbolEntry(
            provider_id=provider_id,
            provider_symbol=provider_symbol.strip().upper(),
            exchange_code=(exchange_code or "").strip().upper(),
            instrument_id=instrument_id,
            valid_from_ts=valid_from_ts,
            valid_to_ts=valid_to_ts,
        )
        for existing in self._entries:
            if (
                existing.provider_id == entry.provider_id
                and existing.provider_symbol == entry.provider_symbol
                and existing.exchange_code == entry.exchange_code
                and existing.instrument_id != entry.instrument_id
            ):
                # overlapping windows for the same provider symbol+exchange?
                lo = max(existing.valid_from_ts or -1, entry.valid_from_ts or -1)
                hi = min(existing.valid_to_ts or 2**62, entry.valid_to_ts or 2**62)
                if lo < hi:
                    raise MappingError(
                        f"provider symbol {entry.provider_symbol!r} on "
                        f"{entry.exchange_code or '?'} already maps to "
                        f"{existing.instrument_id!r}; refusing ambiguous registration"
                    )
        if entry not in self._entries:
            self._entries.append(entry)
        return entry

    def provider_entries(self, provider_id: str | None = None) -> list[ProviderSymbolEntry]:
        if provider_id is None:
            return list(self._entries)
        return [e for e in self._entries if e.provider_id == provider_id]

    def resolve(
        self,
        provider_id: str,
        provider_symbol: str,
        exchange_code: str | None = None,
        at_ts: int | None = None,
    ) -> str:
        """Resolve a provider symbol to the canonical instrument_id.

        Exchange-qualified requests match only that exchange (never merged).
        Bare requests must be unambiguous across all registrations + renames.
        """
        symbol = (provider_symbol or "").strip().upper()
        if not symbol:
            raise UnmappedSymbolError("empty provider symbol")
        entries = [
            e for e in self._entries
            if e.provider_id == provider_id
            and e.provider_symbol == symbol
            and self._window_ok(e, at_ts)
        ]
        if exchange_code:
            exchange = exchange_code.strip().upper()
            exact = {e.instrument_id for e in entries if e.exchange_code == exchange}
            if len(exact) == 1:
                return next(iter(exact))
            if len(exact) > 1:
                raise AmbiguousSymbolError(
                    f"{provider_id}:{symbol}@{exchange} maps to multiple instruments {sorted(exact)}"
                )
            raise UnmappedSymbolError(
                f"{provider_id}:{symbol}@{exchange} is not registered for that exchange "
                "(refusing to substitute another exchange's instrument)"
            )
        candidates = {e.instrument_id for e in entries}
        candidates |= self._rename_candidates(symbol, at_ts)
        if len(candidates) == 1:
            return next(iter(candidates))
        if len(candidates) > 1:
            raise AmbiguousSymbolError(
                f"bare symbol {symbol!r} for provider {provider_id!r} is ambiguous "
                f"across instruments {sorted(candidates)}; qualify by exchange"
            )
        raise UnmappedSymbolError(
            f"no mapping registered for {provider_id}:{symbol!r}"
        )

    # -- engine symbol minting ---------------------------------------------

    def _registry_lookup(self, instrument_id: str) -> str | None:
        registry = self._symbol_registry
        if registry is not None:
            found = registry.get_engine_symbol(instrument_id)
            if found:
                return found
        return self._engine_symbols.get(instrument_id)

    def _owner_of(self, engine_symbol: str) -> str | None:
        registry = self._symbol_registry
        if registry is not None:
            owner = registry.engine_symbol_owner(engine_symbol)
            if owner is not None:
                return owner
        for instrument_id, symbol in self._engine_symbols.items():
            if symbol == engine_symbol:
                return instrument_id
        return None

    def engine_symbol(self, instrument_id: str, preferred: str | None = None) -> str:
        """Unique engine-safe symbol for an instrument. Minting is
        deterministic given registration order and persisted when a
        symbol_registry is attached, so symbols are stable across runs."""
        record = self.require(instrument_id)
        existing = self._registry_lookup(instrument_id)
        if existing:
            return existing
        candidates: list[str] = []
        if preferred:
            candidates.append(sanitize_engine_symbol(preferred))
        candidates.append(sanitize_engine_symbol(f"{record.exchange_code}_{record.symbol}"))
        for candidate in candidates:
            if candidate and is_engine_symbol(candidate):
                owner = self._owner_of(candidate)
                if owner in (None, instrument_id):
                    return self._mint(instrument_id, candidate, record)
        base = candidates[-1]
        counter = 0
        while counter < 10000:
            suffix = "" if counter == 0 else str(counter)
            candidate = (base[: 12 - len(suffix)] + suffix).rstrip("_")
            if candidate and is_engine_symbol(candidate):
                owner = self._owner_of(candidate)
                if owner in (None, instrument_id):
                    return self._mint(instrument_id, candidate, record)
            counter += 1
        raise MappingError(f"could not mint a unique engine symbol for {instrument_id!r}")

    def _mint(self, instrument_id: str, engine_symbol: str, record: InstrumentRecord) -> str:
        if not is_engine_symbol(engine_symbol):
            raise MappingError(f"minted symbol {engine_symbol!r} violates engine grammar")
        self._engine_symbols[instrument_id] = engine_symbol
        if self._symbol_registry is not None:
            self._symbol_registry.put_engine_symbol(
                instrument_id, engine_symbol, record.symbol, record.exchange_code
            )
        return engine_symbol


def register_dataset_b(
    store: InstrumentMappingStore,
    root: str | Path = DEFAULT_DATASET_B_ROOT,
) -> int:
    """Register prepared Dataset B instruments + provider symbols.

    Canonical B instrument_id = instrument_id_original (SYN:XSYN:Fnnnn);
    provider symbol = prepared symbol (SYNTHFnnnn), which is also the engine
    symbol (identity mapping from the V1.7 prepared dataset). Returns the
    number of instruments registered."""
    path = Path(root) / "instrument_mapping_b.csv"
    if not path.is_file():
        return 0
    records: list[InstrumentRecord] = []
    pending: list[tuple[dict, str]] = []
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            prepared = row["symbol_prepared"].strip().upper()
            original = row["instrument_id_original"].strip()
            records.append(
                InstrumentRecord(
                    instrument_id=original,
                    symbol=prepared,
                    company_name=f"Synthetic scenario {row.get('scenario_id', '')} ({row.get('scenario_type', '')})",
                    exchange_code="XSYN",
                    exchange_name="Synthetic exchange (Dataset B)",
                    country="",
                    currency="USD",
                    asset_type="SYNTHETIC_EQUITY",
                    listing_status="LISTED",
                    verification_status="SYNTHETIC_PREPARED",
                    company_id=row.get("scenario_id", "").strip(),
                )
            )
            pending.append((row, prepared))
    store.add_instruments(records)
    for row, prepared in pending:
        original = row["instrument_id_original"].strip()
        store.register_provider_symbol(
            "dataset_b_synthetic", prepared, "XSYN", original
        )
        store.engine_symbol(original, preferred=prepared)
    return len(records)
