# Provider Adapter Development Guide (V1.8)

Adapters live in `historical_data/adapters.py` and extend
`HistoricalDataAdapter`. The design inherits the V1.5 registry honesty
contract (`research_engine/providers.py`): capabilities are recorded
truthfully, and an adapter that cannot actually deliver records today must
say so (`status="not_configured"`, `fetch()` raises) instead of implying a
data path that does not exist.

## The interface

```python
class HistoricalDataAdapter:
    provider_id = ""

    def capability(self) -> AdapterCapability: ...   # required
    def fetch(self, *, timeframe="1d", provider_symbol=None,
              instrument_id=None, exchange=None,
              start_ts=None, end_ts=None) -> Iterator[RawRecord]: ...
    def healthcheck(self) -> dict: ...               # provided
```

`fetch()` yields `RawRecord`s **exactly as delivered**: original provider
symbol, provider-reported exchange, original timestamp encoding
(`ts_raw`), OHLCV as floats, `source_ref` (file/endpoint/batch), and
`adjustment_status` (`unadjusted|adjusted|unknown`). Adapters never
normalize, map, impute, or fabricate; normalization is the pipeline's job.

## Capability record

`AdapterCapability.to_dict()` keeps the V1.5 `PROVIDERS` keys
(`provider_id, name, category, status, supported_instruments,
supported_exchanges, supported_intervals, available_date_range,
currencies, adjustment_policy, update_frequency, rate_limits, licensing,
attribution, candle_source, candle_quality`) and adds V1.8 fields:

- `data_format` — wire format description.
- `timestamp_convention` — `TimestampConvention(epoch_unit s|ms|ns,
  anchor bar_start|bar_end, timezone IANA)`.
- `licensing_status` — one of `EXPLICITLY_ALLOWED`, `EXPLICITLY_PROHIBITED`,
  `REQUIRES_WRITTEN_PERMISSION`, `UNCLEAR`, `NOT_DOCUMENTED` (see
  `docs/LICENSING_GATES.md`).
- `dataset_classification` — `A|B|C|synthetic|fictional|user_supplied|mock`.
- `provider_symbol_is_engine_symbol` — true only when provider symbols
  already satisfy the engine grammar and are unique per instrument
  (Dataset B prepared symbols, user CSV after V1.5 parsing).

`candle_source`/`candle_quality` must be values the existing validator
accepts (`historical|simulated|fictional` / `observed|resampled|partial|
simulated`), or `None` for a not-configured provider (gate then denies).

## Error handling

- Capability-only adapter: raise `ProviderNotConfiguredError` from `fetch()`.
- Configured but cannot serve the request (unsupported timeframe, unknown
  instrument, missing file): raise `ProviderFetchError`.
- Per-record problems are **not** adapter errors: yield the record; the
  pipeline quarantines it with a stage/reason. Never drop rows silently,
  never invent replacements.

## Ordering contract

`fetch()` should yield records in chronological order per instrument. The
pipeline counts out-of-order deliveries (it does not reorder silently for
reporting; storage is keyed so replay remains chronological).

## Registering

```python
from historical_data.adapters import AdapterRegistry
registry = AdapterRegistry()
registry.register(MyAdapter(...))
```

`default_registry()` ships `DatasetBAdapter` + `LicensedProviderAdapter`
(+ `UserCsvHistoricalAdapter` when a path is given). `capabilities()`
merges V1.5 registry records read-only — new V1.8 adapters shadow by
`provider_id` only when explicitly registered with `replace=True`.

## Testing an adapter

Use `MockAdapter` patterns from `tests/v18/test_adapters.py`: capability
shape (V1.5 keys present), filter behaviour, copy isolation (mutating a
yielded record must not affect the fixture), and bounded fetches. For
file-backed adapters, assert original IDs/timestamps survive into
`RawRecord.extra` and `source_ref`.

## Adding a real licensed provider (future, Gate 0 first)

1. Complete `docs/HISTORICAL_INGESTION_GUIDE.md` Gate 0 (written rights +
   legal review) and record approvals in the provenance store.
2. Implement fetch over the provider's documented API/files; honour rate
   limits; never bypass auth/paywalls.
3. Register provider symbols + renames in `InstrumentMappingStore`.
4. Set `licensing_status` from the executed agreement only.
5. Re-run `tests/v18` plus new adapter tests with captured fixtures
   (no live credentials in tests).
