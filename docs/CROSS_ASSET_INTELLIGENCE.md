# Cross-Asset Intelligence (V1.4 overview)

Cross-asset intelligence answers: *how do the assets in the stored universe
behave relative to each other — in correlation, in statistical character, in
groupings, and in market-wide aggregates?* Every answer is computed from the
stored synthetic candles (`source=simulated, quality=simulated`); nothing is
copied from design references and no real-market claim is made.

## The stored universe

| Asset | Candles (5m) | Sessions | Dataset hash (prefix) |
| --- | --- | --- | --- |
| SYNTH_NVDA | 19,656 | 252 | `b5a94710…` |
| SYNTH_AMD | 19,656 | 252 | `2abe6cc7…` |
| SYNTH_AAPL | 19,656 | 252 | `dbf72da6…` |
| SYNTH_MSFT | 19,656 | 252 | `c1eaa34b…` |
| SYNTH_SENSEX | 19,656 | 252 | `88ded1c2…` |

Universe hash (SHA-256 of the sorted per-asset hashes):
`d130155e2c0768f029e7bcb4b128038bcb4b090d9730a1763a94ac2c7b4cebad`.
Aligned observations (timestamps present in **all** assets with a strict
grid-adjacent predecessor): **19,404**.

## Capabilities

1. **Correlation** — Pearson and Spearman matrices, pairwise values, rolling
   windows (20/50/100/200), multi-timeframe (5m/15m/1h), paired counts and
   insufficient-data states. See `CORRELATION_ENGINE.md`.
2. **Similarity** — z-standardized Euclidean distance over calculated
   per-asset characteristics, ranked nearest neighbours, per-feature
   contribution explanations. See `ASSET_SIMILARITY.md`.
3. **Clustering** — deterministic Ward hierarchical clustering with
   silhouette quality scores and a dendrogram. See `CLUSTERING.md`.
4. **Market-wide intelligence** — equal-weighted aggregate return, dispersion,
   breadth, median volatility, average pairwise correlation, per-regime asset
   fractions. See `MARKET_WIDE_INTELLIGENCE.md`.
5. **Market regimes** — rule-defined labels from trailing aggregates with
   chronological evaluation against a majority-vote reference and a
   persistence baseline (the collapsed V1.2 Transformer regime head is
   deliberately *not* reused — see `V1.4_EVALUATION.md` §20 findings).
6. **Cross-asset events** — five descriptive detection categories with
   evidence, thresholds and limitations; 153 events detected and stored
   append-only. See `CROSS_ASSET_EVENTS.md`.
7. **Experiments** — EXPX_001–007 recorded with dataset hash, universe,
   timeframe, feature configuration, seed policy, periods, metrics and
   limitations. The headline predictive check (EXPX_007) found cross-asset
   features do **not** improve direction prediction over own-asset features —
   recorded honestly.

## Access surfaces

- **REST** `/api/v14/*`: `correlation/matrix`, `correlation/pair`,
  `correlation/rolling`, `similarity`, `similarity/neighbours`, `clusters`,
  `clusters/<id>`, `market/overview`, `market/regime`, `events`,
  `events/<id>`, `experiments`.
- **MCP** (12 read-only tools, 34 total): `get_correlation_matrix`,
  `get_pairwise_correlation`, `get_rolling_correlation`, `get_asset_similarity`,
  `get_asset_neighbours`, `get_asset_clusters`, `get_cluster_details`,
  `get_market_overview`, `get_market_regime`, `get_cross_asset_events`,
  `get_cross_asset_event_details`, `get_cross_asset_experiment_results`.
  Structured errors are returned as `{"error": …}`.
- **Dashboard**: Cross-Asset Intelligence Center with 7 pages (Market
  Overview, Correlation Explorer, Asset Similarity, Cluster Explorer, Market
  Regime Monitor, Cross-Asset Event Radar, Research Lab), visible
  `SYNTHETIC EDUCATIONAL DATA — NOT REAL MARKET PRICES` watermark, and
  loading/empty/error/insufficient states on every page.

## What it does not do

- Derive any relationship from external feeds, news, or real prices.
- Zero-fill missing observations or invent paired samples.
- Attach probabilities to cross-asset events.
- Claim that similarity/clustering groups are real-world sectors.
- Claim cross-asset predictive improvement without measured evidence
  (EXPX_007 measured none).
