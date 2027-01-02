"""STOCKMIND V1.8 historical-data infrastructure.

Modular provider adapters, instrument mapping, timestamp/session handling,
corporate-action adjustment, provenance + licensing gates, and an idempotent
ingestion pipeline feeding the existing CandleStore. Dataset A data is never
fabricated or fetched here: real-provider support is a capability record
plus tests against synthetic Dataset B and mock adapters. See
docs/HISTORICAL_DATA_ARCHITECTURE.md.
"""

from historical_data.adapters import (
    AdapterCapability,
    AdapterRegistry,
    DatasetBAdapter,
    HistoricalDataAdapter,
    LicensedProviderAdapter,
    LicensingStatus,
    MockAdapter,
    ProviderError,
    ProviderFetchError,
    ProviderNotConfiguredError,
    RawRecord,
    TimestampConvention,
    UserCsvHistoricalAdapter,
    default_registry,
)
from historical_data.mapping import (
    AmbiguousSymbolError,
    InstrumentMappingStore,
    InstrumentRecord,
    MappingError,
    SymbolRename,
    UnknownInstrumentError,
    UnmappedSymbolError,
    register_dataset_b,
)

__all__ = [
    "AdapterCapability",
    "AdapterRegistry",
    "AmbiguousSymbolError",
    "DatasetBAdapter",
    "HistoricalDataAdapter",
    "InstrumentMappingStore",
    "InstrumentRecord",
    "LicensedProviderAdapter",
    "LicensingStatus",
    "MappingError",
    "MockAdapter",
    "ProviderError",
    "ProviderFetchError",
    "ProviderNotConfiguredError",
    "RawRecord",
    "SymbolRename",
    "TimestampConvention",
    "UnknownInstrumentError",
    "UnmappedSymbolError",
    "UserCsvHistoricalAdapter",
    "default_registry",
    "register_dataset_b",
]
