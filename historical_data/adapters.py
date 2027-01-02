"""Modular historical-data provider adapters (V1.8).

Inheritance rule from V1.5 (``research_engine.providers``): every adapter
records capabilities and licensing honestly; only adapters that can actually
deliver records today implement ``fetch()``. Capability dicts keep the V1.5
``PROVIDERS`` shape so existing registry consumers keep working, plus V1.8
fields (``data_format``, ``timestamp_convention``, ``licensing_status``,
``dataset_classification``, ``provider_symbol_is_engine_symbol``).

No network access exists anywhere in this module. The licensed-provider
adapter is a capability record whose ``fetch()`` raises — mirroring the V1.5
honesty boundary. Synthetic testing uses ``DatasetBAdapter`` (prepared
Dataset B CSVs) and ``MockAdapter`` (in-memory fixtures).
"""

from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Iterable, Iterator

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATASET_B_ROOT = REPO_ROOT / "STOCKMIND_DATA_PREPARATION" / "prepared_dataset_b"


class LicensingStatus(str, Enum):
    """The only licensing states the pipeline recognises (Dataset A vocabulary)."""

    EXPLICITLY_ALLOWED = "EXPLICITLY_ALLOWED"
    EXPLICITLY_PROHIBITED = "EXPLICITLY_PROHIBITED"
    REQUIRES_WRITTEN_PERMISSION = "REQUIRES_WRITTEN_PERMISSION"
    UNCLEAR = "UNCLEAR"
    NOT_DOCUMENTED = "NOT_DOCUMENTED"


class ProviderError(Exception):
    """Base error for adapter failures."""


class ProviderNotConfiguredError(ProviderError):
    """Raised when a capability-only (not configured) provider is asked to fetch."""


class ProviderFetchError(ProviderError):
    """Raised when a configured adapter cannot deliver the requested records."""


@dataclass(frozen=True)
class TimestampConvention:
    """How a provider encodes bar timestamps, and how to normalize them to
    epoch seconds (the engine's storage format). Originals are always
    preserved alongside (see provenance), never replaced silently."""

    epoch_unit: str = "s"  # s | ms | ns for numeric epochs
    anchor: str = "bar_start"  # bar_start | bar_end
    timezone: str = "UTC"  # IANA zone assumed for naive ISO timestamps
    note: str = ""

    def to_epoch_seconds(self, raw) -> int:
        if isinstance(raw, bool):
            raise ValueError(f"boolean is not a timestamp: {raw!r}")
        if isinstance(raw, (int, float)):
            value = float(raw)
            if self.epoch_unit == "ms":
                value /= 1000.0
            elif self.epoch_unit == "ns":
                value /= 1_000_000_000.0
            elif self.epoch_unit != "s":
                raise ValueError(f"unknown epoch_unit {self.epoch_unit!r}")
            return int(value)
        text = str(raw).strip()
        if not text:
            raise ValueError("empty timestamp")
        iso = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
        dt = datetime.fromisoformat(iso)  # raises ValueError on garbage
        if dt.tzinfo is None:
            from zoneinfo import ZoneInfo

            dt = dt.replace(tzinfo=ZoneInfo(self.timezone))
        return int(dt.timestamp())

    def to_dict(self) -> dict:
        return {
            "epoch_unit": self.epoch_unit,
            "anchor": self.anchor,
            "timezone": self.timezone,
            "note": self.note,
        }


@dataclass
class RawRecord:
    """One provider record exactly as delivered (pre-normalization)."""

    provider_id: str
    provider_symbol: str
    exchange: str
    timeframe: str
    ts_raw: object  # int | float | str, as delivered; preserved in provenance
    open: float
    high: float
    low: float
    close: float
    volume: float
    source_ref: str = ""
    adjustment_status: str = "unknown"  # unadjusted | adjusted | unknown
    extra: dict = field(default_factory=dict)


@dataclass
class AdapterCapability:
    """Provider capability record (V1.5 PROVIDERS shape + V1.8 fields)."""

    provider_id: str
    name: str
    category: str
    status: str  # configured | not_configured
    supported_instruments: object  # list | str description
    supported_exchanges: object
    supported_intervals: list
    available_date_range: str
    currencies: list
    adjustment_policy: str
    update_frequency: str
    rate_limits: str
    licensing: str
    attribution: str
    candle_source: str | None  # engine `source` value, or None if not ingestible
    candle_quality: str | None
    data_format: str = ""
    timestamp_convention: TimestampConvention = field(default_factory=TimestampConvention)
    licensing_status: LicensingStatus = LicensingStatus.NOT_DOCUMENTED
    dataset_classification: str = "unknown"  # A | B | C | synthetic | fictional | user_supplied
    provider_symbol_is_engine_symbol: bool = False
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        payload = {
            "provider_id": self.provider_id,
            "name": self.name,
            "category": self.category,
            "status": self.status,
            "supported_instruments": self.supported_instruments,
            "supported_exchanges": self.supported_exchanges,
            "supported_intervals": list(self.supported_intervals),
            "available_date_range": self.available_date_range,
            "currencies": list(self.currencies),
            "adjustment_policy": self.adjustment_policy,
            "update_frequency": self.update_frequency,
            "rate_limits": self.rate_limits,
            "licensing": self.licensing,
            "attribution": self.attribution,
            "candle_source": self.candle_source,
            "candle_quality": self.candle_quality,
            "data_format": self.data_format,
            "timestamp_convention": self.timestamp_convention.to_dict(),
            "licensing_status": self.licensing_status.value,
            "dataset_classification": self.dataset_classification,
            "provider_symbol_is_engine_symbol": self.provider_symbol_is_engine_symbol,
        }
        payload.update(self.extra)
        return payload


class HistoricalDataAdapter:
    """Provider adapter interface. Subclasses implement capability() and,
    only if actually configured to deliver data, fetch()."""

    provider_id = ""

    def capability(self) -> AdapterCapability:
        raise NotImplementedError

    def fetch(
        self,
        *,
        timeframe: str = "1d",
        provider_symbol: str | None = None,
        instrument_id: str | None = None,
        exchange: str | None = None,
        start_ts: int | None = None,
        end_ts: int | None = None,
    ) -> Iterator[RawRecord]:
        raise ProviderNotConfiguredError(
            f"provider {self.provider_id!r} has no fetch implementation "
            "(capability record only — no data source is configured)"
        )

    def healthcheck(self) -> dict:
        cap = self.capability()
        return {
            "provider_id": cap.provider_id,
            "status": cap.status,
            "dataset_classification": cap.dataset_classification,
            "licensing_status": cap.licensing_status.value,
        }


def _record_from_dict(data: dict) -> RawRecord:
    return RawRecord(
        provider_id=str(data.get("provider_id", "")),
        provider_symbol=str(data.get("provider_symbol", data.get("symbol", ""))),
        exchange=str(data.get("exchange", "")),
        timeframe=str(data.get("timeframe", "1d")),
        ts_raw=data.get("ts_raw", data.get("ts")),
        open=float(data["open"]),
        high=float(data["high"]),
        low=float(data["low"]),
        close=float(data["close"]),
        volume=float(data.get("volume", 0.0)),
        source_ref=str(data.get("source_ref", "")),
        adjustment_status=str(data.get("adjustment_status", "unknown")),
        extra=dict(data.get("extra", {})),
    )


class MockAdapter(HistoricalDataAdapter):
    """In-memory fixture adapter for tests. Records are caller-supplied;
    fetch() applies timeframe/symbol/exchange/instrument/range filters and
    yields copies so fixtures cannot be mutated through the pipeline."""

    def __init__(
        self,
        records: Iterable[RawRecord | dict] = (),
        capability: AdapterCapability | None = None,
    ) -> None:
        self._records = [_record_from_dict(r) if isinstance(r, dict) else r for r in records]
        self._capability = capability

    def capability(self) -> AdapterCapability:
        if self._capability is not None:
            return self._capability
        symbols = sorted({r.provider_symbol for r in self._records})
        return AdapterCapability(
            provider_id="mock",
            name="In-memory mock adapter (tests only)",
            category="mock",
            status="configured",
            supported_instruments=symbols,
            supported_exchanges=sorted({r.exchange for r in self._records}),
            supported_intervals=sorted({r.timeframe for r in self._records}),
            available_date_range="whatever the fixture contains",
            currencies=[],
            adjustment_policy="as supplied by the fixture",
            update_frequency="static fixture",
            rate_limits="none (in-memory)",
            licensing="test fixture; not a real provider",
            attribution="n/a",
            candle_source="simulated",
            candle_quality="simulated",
            data_format="in-memory RawRecord list",
            licensing_status=LicensingStatus.EXPLICITLY_ALLOWED,
            dataset_classification="mock",
            extra={"records": len(self._records)},
        )

    def fetch(self, *, timeframe="1d", provider_symbol=None, instrument_id=None,
              exchange=None, start_ts=None, end_ts=None) -> Iterator[RawRecord]:
        convention = self.capability().timestamp_convention
        for record in self._records:
            if record.timeframe != timeframe:
                continue
            if provider_symbol and record.provider_symbol.upper() != provider_symbol.upper():
                continue
            if exchange and record.exchange.upper() != exchange.upper():
                continue
            # Fixtures may tag records with extra["instrument_id"]; untagged
            # records pass (the pipeline's mapping layer is authoritative).
            tagged = record.extra.get("instrument_id")
            if instrument_id and tagged is not None and str(tagged) != instrument_id:
                continue
            if start_ts is not None or end_ts is not None:
                try:
                    ts = convention.to_epoch_seconds(record.ts_raw)
                except (ValueError, TypeError):
                    pass  # unparseable rows still flow to the pipeline, which quarantines them
                else:
                    if start_ts is not None and ts < start_ts:
                        continue
                    if end_ts is not None and ts > end_ts:
                        continue
            yield RawRecord(
                provider_id=record.provider_id or "mock",
                provider_symbol=record.provider_symbol,
                exchange=record.exchange,
                timeframe=record.timeframe,
                ts_raw=record.ts_raw,
                open=record.open, high=record.high, low=record.low,
                close=record.close, volume=record.volume,
                source_ref=record.source_ref,
                adjustment_status=record.adjustment_status,
                extra=dict(record.extra),
            )


class DatasetBAdapter(HistoricalDataAdapter):
    """Reads the prepared Dataset B synthetic candles (V1.7 audit output).

    This is a *mock/synthetic* adapter: Dataset B is simulated scenario data
    (source=simulated), never real market observations. Prepared symbols
    (SYNTHFnnnn) already satisfy the engine symbol grammar, so they are used
    as engine symbols unchanged (identity mapping, as in the B/C audit).
    """

    provider_id = "dataset_b_synthetic"
    _FILES = {"1d": "candles_1d_prepared.csv", "5m": "candles_5m_prepared.csv"}

    def __init__(self, root: str | Path = DEFAULT_DATASET_B_ROOT) -> None:
        self.root = Path(root)
        self._mapping: dict[str, dict] | None = None  # prepared -> original row

    def _load_mapping(self) -> dict[str, dict]:
        if self._mapping is None:
            path = self.root / "instrument_mapping_b.csv"
            mapping: dict[str, dict] = {}
            if path.is_file():
                with open(path, newline="", encoding="utf-8") as fh:
                    for row in csv.DictReader(fh):
                        mapping[row["symbol_prepared"].strip().upper()] = row
            self._mapping = mapping
        return self._mapping

    def instruments(self) -> list[dict]:
        return [dict(r) for r in self._load_mapping().values()]

    def capability(self) -> AdapterCapability:
        count = len(self._load_mapping())
        return AdapterCapability(
            provider_id=self.provider_id,
            name="Dataset B prepared synthetic candles (V1.7 audit)",
            category="synthetic",
            status="configured",
            supported_instruments=(
                f"{count} synthetic scenario instruments SYN:XSYN:F0001.. "
                "(see instrument_mapping_b.csv)"
            ),
            supported_exchanges=["XSYN (synthetic)"],
            supported_intervals=["1d", "5m"],
            available_date_range="prepared files as generated (see file bounds per instrument)",
            currencies=["USD (simulated units)"],
            adjustment_policy=(
                "unadjusted as generated; simulated corporate-action factors are "
                "documented in synthetic_corporate_events_prepared.csv and applied "
                "only through historical_data.corporate_actions on request"
            ),
            update_frequency="static prepared files (regeneration is a V1.7-package operation)",
            rate_limits="none (local files)",
            licensing="project-held synthetic dataset; simulated for software testing only",
            attribution="labelled SYNTHETIC everywhere (source=simulated, quality=simulated)",
            candle_source="simulated",
            candle_quality="simulated",
            data_format="prepared CSV: symbol,ts,timestamp_utc,open,high,low,close,volume,timeframe",
            timestamp_convention=TimestampConvention(
                epoch_unit="s", anchor="bar_start", timezone="UTC",
                note="ts is epoch seconds (UTC); original timestamp_utc string preserved per record",
            ),
            licensing_status=LicensingStatus.EXPLICITLY_ALLOWED,
            dataset_classification="B",
            provider_symbol_is_engine_symbol=True,
        )

    def fetch(self, *, timeframe="1d", provider_symbol=None, instrument_id=None,
              exchange=None, start_ts=None, end_ts=None) -> Iterator[RawRecord]:
        filename = self._FILES.get(timeframe)
        if filename is None:
            raise ProviderFetchError(
                f"Dataset B adapter serves {sorted(self._FILES)}, not {timeframe!r}"
            )
        path = self.root / filename
        if not path.is_file():
            raise ProviderFetchError(f"prepared Dataset B file not found: {path}")
        mapping = self._load_mapping()
        wanted_symbol = provider_symbol.upper() if provider_symbol else None
        if instrument_id is not None:
            match = next(
                (prep for prep, row in mapping.items()
                 if row.get("instrument_id_original") == instrument_id),
                None,
            )
            if match is None:
                raise ProviderFetchError(f"unknown Dataset B instrument_id {instrument_id!r}")
            wanted_symbol = match
        with open(path, newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                symbol = row["symbol"].strip().upper()
                if wanted_symbol and symbol != wanted_symbol:
                    continue
                ts = int(float(row["ts"]))
                if start_ts is not None and ts < start_ts:
                    continue
                if end_ts is not None and ts > end_ts:
                    continue
                original = mapping.get(symbol, {})
                yield RawRecord(
                    provider_id=self.provider_id,
                    provider_symbol=symbol,
                    exchange="XSYN",
                    timeframe=timeframe,
                    ts_raw=ts,
                    open=float(row["open"]), high=float(row["high"]),
                    low=float(row["low"]), close=float(row["close"]),
                    volume=float(row["volume"]),
                    source_ref=f"dataset_b:{filename}",
                    adjustment_status="unadjusted",
                    extra={
                        "timestamp_utc": row.get("timestamp_utc", ""),
                        "instrument_id_original": original.get("instrument_id_original", ""),
                        "scenario_id": original.get("scenario_id", ""),
                        "scenario_type": original.get("scenario_type", ""),
                        "dataset_classification": "B",
                    },
                )


class UserCsvHistoricalAdapter(HistoricalDataAdapter):
    """V1.8 wrapper over the V1.5 user_csv adapter (same parser, same honesty
    boundary: the user asserts they hold rights to the file; STOCKMIND cannot
    verify provenance beyond the recorded file hash)."""

    provider_id = "user_csv"

    def __init__(self, path: str | Path, timeframe: str = "1d",
                 default_symbol: str | None = None) -> None:
        self.path = Path(path)
        self.timeframe = timeframe
        self.default_symbol = default_symbol

    def capability(self) -> AdapterCapability:
        return AdapterCapability(
            provider_id=self.provider_id,
            name="User-supplied historical CSV (local educational files)",
            category="user_supplied",
            status="configured",
            supported_instruments="any symbol present in the supplied file",
            supported_exchanges="as asserted by the user in their file/metadata",
            supported_intervals=["1m", "5m", "15m", "30m", "1h", "1d"],
            available_date_range="whatever the supplied file contains (reported per import)",
            currencies=["as asserted by the user"],
            adjustment_policy="as supplied; STOCKMIND does not adjust prices at ingest",
            update_frequency="manual file import",
            rate_limits="none (local files)",
            licensing=(
                "USER RESPONSIBILITY: the user must hold rights to use the file. "
                "STOCKMIND cannot verify provenance beyond the file hash it records."
            ),
            attribution="record the provider's required attribution in your own use",
            candle_source="historical",
            candle_quality="observed",
            data_format="CSV via data.ingestion.candles.parse_historical_csv",
            timestamp_convention=TimestampConvention(
                epoch_unit="s", anchor="bar_start", timezone="UTC",
                note="numeric ts = epoch seconds; ISO strings parsed, naive treated as UTC (existing parser semantics)",
            ),
            licensing_status=LicensingStatus.NOT_DOCUMENTED,
            dataset_classification="user_supplied",
            provider_symbol_is_engine_symbol=True,
        )

    def fetch(self, *, timeframe=None, provider_symbol=None, instrument_id=None,
              exchange=None, start_ts=None, end_ts=None) -> Iterator[RawRecord]:
        from research_engine.providers import UserCsvAdapter

        tf = timeframe or self.timeframe
        result = UserCsvAdapter().parse_file(
            str(self.path), tf, default_symbol=self.default_symbol
        )
        digest = result["file_sha256"][:16]
        for candle in result["candles"]:
            if provider_symbol and candle["symbol"].upper() != provider_symbol.upper():
                continue
            if instrument_id and str(candle.get("instrument_id", "")) != instrument_id:
                continue
            ts = int(candle["ts"])
            if start_ts is not None and ts < start_ts:
                continue
            if end_ts is not None and ts > end_ts:
                continue
            yield RawRecord(
                provider_id=self.provider_id,
                provider_symbol=candle["symbol"],
                exchange=exchange or "",
                timeframe=tf,
                ts_raw=ts,
                open=float(candle["open"]), high=float(candle["high"]),
                low=float(candle["low"]), close=float(candle["close"]),
                volume=float(candle["volume"]),
                source_ref=f"user_csv:{self.path.name}@{digest}",
                adjustment_status="unknown",
                extra={"dataset_classification": "user_supplied"},
            )


class LicensedProviderAdapter(HistoricalDataAdapter):
    """Capability record for a future licensed real-data provider.

    No vendor SDK, no credentials, no network: fetch() always raises
    ProviderNotConfiguredError. This mirrors the V1.5 `licensed_provider`
    honesty boundary with V1.8 licensing semantics attached."""

    provider_id = "licensed_provider"

    def capability(self) -> AdapterCapability:
        return AdapterCapability(
            provider_id=self.provider_id,
            name="Licensed historical market-data provider (NOT CONFIGURED)",
            category="licensed",
            status="not_configured",
            supported_instruments=[],
            supported_exchanges=[],
            supported_intervals=[],
            available_date_range="unknown — no provider agreement is configured in this build",
            currencies=[],
            adjustment_policy="would follow the provider's documented policy; not implemented",
            update_frequency="unknown",
            rate_limits="provider-defined; would be honoured, never bypassed",
            licensing=(
                "REQUIRES a paid licence agreement, credential handling, redistribution "
                "terms review and legal sign-off before any data could be ingested. "
                "No code path in this build fetches from such a provider."
            ),
            attribution="provider-defined; unknown until configured",
            candle_source=None,
            candle_quality=None,
            data_format="none configured",
            timestamp_convention=TimestampConvention(),
            licensing_status=LicensingStatus.REQUIRES_WRITTEN_PERMISSION,
            dataset_classification="A",
            extra={
                "honesty_note": (
                    "This record exists so licensing/coverage gaps are explicit. "
                    "STOCKMIND never fabricates real historical prices to fill them."
                )
            },
        )

    def fetch(self, *, timeframe="1d", provider_symbol=None, instrument_id=None,
              exchange=None, start_ts=None, end_ts=None) -> Iterator[RawRecord]:
        raise ProviderNotConfiguredError(
            "licensed_provider is not configured: no agreement, no credentials, "
            "no fetch path. Dataset A remains a research package until Gate 0 "
            "legal clearance passes (see docs/HISTORICAL_INGESTION_GUIDE.md)."
        )


# V1.5-only registry records keep working; annotate V1.8 fields additively.
_V15_ANNOTATIONS = {
    "synthetic_generator": (LicensingStatus.EXPLICITLY_ALLOWED, "synthetic (V1.3 generator)"),
    "fictional_feed": (LicensingStatus.EXPLICITLY_ALLOWED, "fictional"),
    "user_csv": (LicensingStatus.NOT_DOCUMENTED, "user_supplied"),
    "licensed_provider": (LicensingStatus.REQUIRES_WRITTEN_PERMISSION, "A"),
}


class AdapterRegistry:
    """Registry of V1.8 adapters, merged read-only with the V1.5 records."""

    def __init__(self) -> None:
        self._adapters: dict[str, HistoricalDataAdapter] = {}

    def register(self, adapter: HistoricalDataAdapter, *, replace: bool = False) -> HistoricalDataAdapter:
        provider_id = adapter.provider_id or adapter.capability().provider_id
        if not provider_id:
            raise ValueError("adapter has no provider_id")
        if provider_id in self._adapters and not replace:
            raise ValueError(f"provider {provider_id!r} already registered")
        self._adapters[provider_id] = adapter
        return adapter

    def get(self, provider_id: str) -> HistoricalDataAdapter | None:
        return self._adapters.get(provider_id)

    def provider_ids(self) -> list[str]:
        return sorted(self._adapters)

    def capabilities(self, *, include_v15: bool = True) -> list[dict]:
        caps = [a.capability().to_dict() for a in self._adapters.values()]
        if include_v15:
            from research_engine.providers import list_providers

            known = {c["provider_id"] for c in caps}
            for record in list_providers():
                if record["provider_id"] in known:
                    continue
                status, classification = _V15_ANNOTATIONS.get(
                    record["provider_id"],
                    (LicensingStatus.NOT_DOCUMENTED, "unknown"),
                )
                record = dict(record)
                record.setdefault("licensing_status", status.value)
                record.setdefault("dataset_classification", classification)
                record.setdefault("data_format", "V1.5 registry record (no V1.8 adapter)")
                record.setdefault("timestamp_convention", TimestampConvention().to_dict())
                record.setdefault("provider_symbol_is_engine_symbol", False)
                caps.append(record)
        return sorted(caps, key=lambda c: c["provider_id"])


def file_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def default_registry(
    dataset_b_root: str | Path = DEFAULT_DATASET_B_ROOT,
    user_csv_path: str | Path | None = None,
) -> AdapterRegistry:
    """The built-in registry: Dataset B synthetic adapter + licensed-provider
    capability record (+ user_csv wrapper when a file path is supplied)."""
    registry = AdapterRegistry()
    registry.register(DatasetBAdapter(dataset_b_root))
    registry.register(LicensedProviderAdapter())
    if user_csv_path is not None:
        registry.register(UserCsvHistoricalAdapter(user_csv_path))
    return registry
