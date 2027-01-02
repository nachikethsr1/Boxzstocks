"""Asset Intelligence (V1.3): per-asset historical knowledge profiles.

Each asset gets a permanent profile directory with profile.json,
statistics.json, patterns.json, research.json and limitations.json,
calculated independently from its own dataset. Profiles are cached and
only rebuilt when the dataset hash or analysis version changes.
"""
