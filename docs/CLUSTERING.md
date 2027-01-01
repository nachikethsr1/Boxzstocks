# Clustering (V1.4 §7)

## Algorithm

Deterministic **Ward hierarchical agglomerative clustering**, implemented
directly in `cross_asset_intelligence/clustering.py` (no scipy/sklearn
dependency):

- Input: z-standardized per-asset feature vectors (same features as
  similarity; constant features dropped and reported).
- Merge criterion: Ward's increase in within-cluster sum of squares.
- Tie-breaking: lowest cluster-index pair first — fully deterministic, same
  input ⇒ same dendrogram, same memberships.
- Cut at configurable *k* (2–4 in the dashboard; any `1 ≤ k ≤ n_assets` via
  API). `k > n_assets` or `n_assets < 2` → `insufficient_data` with a reason.
- Quality: per-asset and mean **silhouette** scores.
- Stability: co-membership agreement between chronological halves (EXPX_003).

K-means is not shipped: with five assets, Ward's dendrogram is more
informative (the full merge history is shown) and requires no random
initialization to make deterministic. The interface (`cluster_report`)
accepts either algorithm's output shape, so a k-means variant can be added
behind the same contract if a larger universe ever justifies it.

## Output

- Cluster memberships with deterministic IDs (`C1`, `C2`, … in merge order).
- Per-cluster characteristics: raw feature means and centroid z-scores.
- The dendrogram merge list (dashboard renders it as a Ward tree).
- Silhouette quality per asset.

## Measured result (stored universe, k=2)

- `C1`: AAPL, AMD, MSFT, SENSEX; `C2`: NVDA alone.
- Mean silhouette **0.345** — moderate separation, driven by NVDA's distinct
  high-volatility/high-kurtosis profile (see `ASSET_SIMILARITY.md`).
- Half-sample co-membership agreement (EXPX_003): **0.6** on 5 assets — coarse
  stability only; with n=5 a single asset changing sides moves agreement by
  0.2 per pair. Reported as a limitation, not hidden.

## Honesty constraints

- Clusters are statistical groupings of synthetic assets' calculated
  features. They are **not** real-world sectors, supply-chain groups, or
  investment themes, and the UI states this.
- No manual assignment: changing the data or features changes the clusters;
  nothing is hardcoded.
