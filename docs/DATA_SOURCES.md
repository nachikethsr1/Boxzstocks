# Data Sources & Providers (V1.5 §5)

STOCKMIND is provider-independent: every data path goes through the
capability registry in `research_engine/providers.py`. No vendor is hardcoded
anywhere, and no code path fetches anything from the network.

## Registry

| Provider | Category | Status | Intervals | Candle labels |
| --- | --- | --- | --- | --- |
| `synthetic_generator` | synthetic (V1.3) | configured | 5m/15m/1h stored | `simulated/simulated` |
| `user_csv` | user-supplied | configured | 1m/5m/15m/30m/1h/1d | `historical/observed` |
| `fictional_feed` | fictional seeds | configured | 1m/5m/15m/1h | `fictional/observed` |
| `licensed_provider` | licensed vendor | **not configured** | — | — |

Each record carries: supported instruments/exchanges, intervals, available
date range, currencies, adjustment policy, update frequency, rate limits,
licensing restrictions and attribution requirements. The licensed-provider
record exists so the gap is explicit: **no agreement is configured, no SDK is
bundled, no credentials are read.** Publicly viewable prices are never assumed
redistributable; authentication/paywalls/rate limits are never bypassed.

## User CSV import

```bash
python3 scripts/import_historical_csv.py --file daily.csv --timeframe 1d --symbol AAPL
python3 scripts/import_historical_csv.py --file intraday.csv --timeframe 5m
```

Accepted headers (case-insensitive): `ts|timestamp|time|datetime|date`,
optional `symbol`, `open`, `high`, `low`, `close`, `volume`. Numeric `ts` =
epoch seconds; ISO-8601 otherwise (naive = UTC). Invalid rows are **rejected
and counted** — never repaired, never imputed, never fabricated. The import
job records the file SHA-256, accepted/duplicate/rejected counts and the
resulting quality status in `research_import_jobs`. STOCKMIND does not adjust
prices for corporate actions; adjustment treatment is whatever the user's
file contains, disclosed as such.

**Licensing is the user's responsibility.** Only import files you have the
rights to use locally.

## Timeframes

`1m, 5m, 15m, 30m, 1h, 1d` (30m added in V1.5, additive). The canonical
resampling ladder is preserved (1m→5m→15m→1h→1d; 30m resamples from 15m).
Daily bars for session instruments: UTC-grid coverage is reported with the
weekday caveat (see DATA_QUALITY.md) because no exchange calendar is
configured.

## What is NOT available

- No real-market historical data ships with the repo, and none is fetched.
- No provider is claimed working without an integration test; the registry
  says `not_configured` where true.
- Development and all tests run on fictional fixtures + synthetic data; **no
  credentials are required** for any core path.
