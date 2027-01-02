# STOCKMIND AI V1.7 datasets (built 2027-01-02)

| Dataset | Folder | Classification |
|---|---|---|
| B: synthetic scenarios | DATASET_B_SYNTHETIC | SYNTHETIC, every market value is fictional |
| C: instrument intelligence | DATASET_C_INSTRUMENT_INTELLIGENCE | VERIFIED_METADATA or SOURCE_PENDING per record |

## Run (Python 3.10+; Dataset B needs numpy, built with 2.5.4)
    python validation/validate_dataset_b.py     # includes a byte-for-byte regeneration check
    python validation/validate_dataset_c.py     # also writes the combined report
    python validation/generate_dataset_b.py OUT # regenerate B
    sha256sum -c SHA256SUMS.txt                 # run before re-validating (reports are re-timestamped)

## Contents
B: 189 scenarios (63 types x 3 seeds, 7 families), 189 fictional instruments, 22,680 daily bars, 40,749 five-minute bars, 6,048 events, 198 quality cases, 18 fictional corporate events, 561 regime segments.
C: 23 instruments (20 verified, 3 pending), 19 companies (18/1), 4 exchanges, 14 corporate events (13/1), 1,460 calendar rows for 2027 (1,095/365), 9 data sources (8/1).

Extra files beyond the requested layout: validation/generate_dataset_b.py (needed for reproducibility), validation/build_dataset_c.py and validation/source_manifest_c.json.

Read KNOWN_LIMITATIONS.md before use. Never feed scenario_id, market_regime or data_quality to the decision engine.
