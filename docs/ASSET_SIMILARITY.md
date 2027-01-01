# Asset Similarity (V1.4 §6)

## Features (all calculated, per asset)

From each asset's own stored series (5m canonical, with complete-session
daily statistics for drawdown):

| Feature | Definition |
| --- | --- |
| `mean_return` | mean 5m log-return |
| `return_std` | std of 5m log-returns |
| `skewness` | return skewness |
| `excess_kurtosis` | return excess kurtosis |
| `max_drawdown` | daily-close max drawdown |
| `log_avg_volume` | log of mean 5m volume |
| `autocorr_lag1` | lag-1 autocorrelation of 5m returns |
| `regime_<label>` ×5 | fraction of sampled bars in each V1.3 regime label |

## Distance definition (documented, reproducible)

1. Each feature is **z-standardized across assets** (mean 0, std 1 over the
   universe), so features with large raw scales (e.g. volume) cannot dominate.
2. Features constant across all assets (zero variance) are dropped and
   reported in `features_dropped` — they cannot discriminate and would
   divide-by-zero.
3. Distance = Euclidean distance in standardized feature space.
4. **Similarity** = `1 / (1 + distance)` ∈ (0, 1]; identical feature vectors
   give distance 0 and similarity 1.
5. **Contributions**: each feature's share of the pair's squared distance
   (`Δz² / ΣΔz²`), summing to 1 — tells the user *which* characteristics
   differ most between two assets.

## Output

- Ranked nearest neighbours per asset with similarity, distance and the
  largest contributing features.
- `status="insufficient_data"` with a reason when fewer than 2 assets have
  complete feature vectors.
- Feature values are computed by `ProfileManager` when profiles exist, with a
  direct-compute fallback (`timeframe_statistics`) — identical definitions.

## Measured result (stored universe)

NVDA's nearest neighbours by this measure: AAPL (0.146), AMD (0.144), MSFT
(0.123), SENSEX (0.112) — all distant in absolute terms (similarities far
from 1), i.e. the five synthetic assets have genuinely different statistical
characters. Consistency check EXPX_002: mean top-2 neighbour overlap between
chronological halves = **0.733**.

## Honesty constraints

- Similarity is a statement about these synthetic series' calculated
  statistics only — not about real companies or sectors.
- No feature is hand-weighted; no asset is manually assigned anywhere.
