"""Cross-Asset Intelligence Engine (V1.4).

Multi-asset analysis over stored observations: timestamp-aligned returns,
correlation (Pearson/Spearman, rolling, stability), feature-standardized
similarity, Ward clustering, market-wide aggregates, a rule-defined
cross-asset regime detector, descriptive cross-asset events, and a
reproducible experiment registry. Everything is calculated from stored
candles with explicit provenance; missing observations are reported, never
zero-filled, and no relationship is manufactured.
"""

ALGORITHM_VERSION = "1.4.0"
