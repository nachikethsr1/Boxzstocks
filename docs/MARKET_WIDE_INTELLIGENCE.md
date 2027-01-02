# Market-Wide Intelligence (V1.4 §8)

Market-wide statistics aggregate the aligned synthetic universe. They
describe the synthetic universe only — the word "market" is structural, not a
claim about any real market.

## Weighting (documented)

**Equal-weighted** across the assets present at each timestamp: every asset
contributes `1/n` to the aggregate return. No capitalization weighting exists
because the synthetic assets have no real shares-outstanding/market-cap
semantics; inventing weights would be fabrication. The aggregate is labelled
`equal_weighted` everywhere it appears.

## Series

| Series | Definition |
| --- | --- |
| Equal-weighted return | mean of aligned strict log-returns per bar |
| EW cumulative % | exp(cumsum) − 1, in percent (EXPX_004 final ≈ +45.3%) |
| Cross-sectional dispersion | std of aligned returns across assets per bar |
| Breadth (% positive) | fraction of assets with return > 0 per bar |
| Median volatility | median of per-asset trailing-48-bar return std (causal) |
| Avg pairwise correlation | mean over pairs of rolling-100 Pearson (step 6 bars) |
| Regime distribution | per-asset trailing-heuristic regime fractions over sampled bars |

All series are causal: the value at bar *t* uses only observations ≤ *t*.
Missing observations reduce the asset count for that bar (reported), never
zero-filled.

## Summary cards (current values)

- Assets in universe, latest % positive, latest rolling average pairwise
  correlation (≈ 0.009 — consistent with near-independent synthetic assets),
  median-volatility trailing percentile, mean EW return/bar (≈ 0.0001%),
  latest dispersion.

## Aggregate vs individual

The dashboard Market Overview page always shows the aggregate series beside
asset counts and the universe list, and the Correlation Explorer shows the
per-pair cells — aggregate behaviour is never presented as any single
asset's behaviour.

## Cost

Full overview computation on 19,404 aligned observations measured at
**4.05 s** (`scripts/bench_cross_asset.py`); results are cached by universe
hash + timeframe + algorithm version.
