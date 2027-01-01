# Synthetic Dataset Generation (V1.3)

Deterministic, seeded generation of educational demo datasets. Generated
prices/volumes are **fictional simulation output** — display names exist for
education only and no dataset represents actual market values.

## Regenerate everything

```bash
python3 scripts/generate_v13_data.py            # 252 sessions × 78 bars × 5 assets → store + profiles + events
python3 scripts/generate_v13_data.py --quick    # 20 sessions (smoke scale)
python3 scripts/generate_v13_data.py --assets SYNTH_NVDA --skip-events
python3 scripts/generate_v13_data.py --skip-generate   # reuse CSVs; rebuild profiles/events
```

Same seed + config ⇒ byte-identical CSVs and identical SHA-256 dataset
hashes (verified by tests). Reference hashes (252-session run):

| Asset | Seed | Candles | Dataset hash (prefix) |
|---|---|---|---|
| SYNTH_NVDA | 101 | 19,656 | `b5a94710687608aa…` |
| SYNTH_AMD | 202 | 19,656 | `2abe6cc7837bf077…` |
| SYNTH_AAPL | 303 | 19,656 | `dbf72da69c03f96a…` |
| SYNTH_MSFT | 404 | 19,656 | `c1eaa34b573b6c4d…` |
| SYNTH_SENSEX | 505 | 19,656 | `88ded1c299802841…` |

## Generator design (`data_generation/`)

- `assets.py` — `AssetSimulationConfig` per asset (seed, synthetic anchor
  price, base volatility, trend drift, shock probability, base volume,
  regime persistence) + catalog loading/validation. Parameters are fictional
  simulation settings — **not** real-company statistics.
- `regime_generator.py` — seeded Markov chain over 5 states
  (calm trend up/down, sideways, high-volatility, low-volatility) mapped to
  (drift, volatility multiplier). Transitions pick a uniform other state
  (no adjacency bias).
- `price_generator.py` — log-returns `drift + sigma_t·z + shock` with a
  GARCH-like variance recursion clustering around the regime target;
  shocks bounded at 6σ; safety floor/ceiling relative to the anchor.
- `volume_generator.py` — volume ∝ base × intraday U-shape × activity
  (|return|, σ) × lognormal noise; fictional units.
- `candle_generator.py` — weekday UTC sessions from 2024-01-01, 14:00Z start,
  78 bars/session; open = previous close; high/low from intrabar excursions
  guaranteeing OHLC invariants. Overnight/weekend gaps are absent rows.
- `validation.py` — reuses canonical `validate_candle` + series checks
  (strictly increasing timestamps, no duplicates, labels).
- `manifest.py` — SHA-256 over canonical (ts, OHLCV) float64 rows + full
  provenance manifest.

Every candle: `source="simulated"`, `quality="simulated"`, timeframe `5m`,
symbol = asset id (e.g. `SYNTH_NVDA`). Loading uses the canonical
`CandleStore.add_candles` (validation + first-wins dedupe) and the existing
resampling ladder for 15m/1h (incomplete 1h buckets at session end are
dropped and counted — never filled).

## Files per asset (`data/synthetic/<ASSET_ID>/`)

- `asset.json` — identity + simulation config + synthetic notice.
- `candles_5m.csv` — `ts,open,high,low,close,volume` (epoch seconds).
- `manifest.json` — seed, config, counts, time range, hash, validation report.

## Add a new asset (no core-code changes to consumers)

1. Append an entry to `data/assets/catalog.json` (asset_id, display_name,
   symbol, asset_type `equity|market_index`, exchange, country, currency,
   `data_origin: "synthetic"`).
2. Add an `AssetSimulationConfig` with a fresh seed in
   `data_generation/assets.py:ASSET_CONFIGS`.
3. Run `python3 scripts/generate_v13_data.py --assets <NEW_ID>`.
   Catalog, explorer, profiles, events and MCP tools pick it up automatically.

## Determinism notes

Generation uses `numpy.random.default_rng(seed)` streams derived only from
the asset seed (price stream, then volume/intrabar stream at `seed+7919`).
Re-running with the same numpy version reproduces identical files; the
reproducibility tests assert hash equality and cross-asset distinctness.
