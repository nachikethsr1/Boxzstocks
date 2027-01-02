# STOCKMIND_DATA_PREPARATION — layout

Audit of the STOCKMIND V1.7 datasets (B synthetic, C verified/pending
instrument metadata), retrieved from Google Drive. **Audit only — no new
version.** Full report: `reports/data_preparation/STOCKMIND_DATA_PREPARATION_REPORT.md`.

- `original_inventory/` — pristine ZIP + licensing guide as downloaded, and the
  safely extracted tree (`extracted/STOCKMIND_V17_DATASETS/`, SHA256SUMS verified).
  Never modified after extraction.
- `prepared_dataset_b/` — adapter-prepared Dataset B (rules R1–R7 in
  `../repair_logs/REPAIR_LOG.md`): engine-facing candles/events, instrument
  mapping, provenance sidecar, and `evaluation/` harness files (kept apart
  from engine inputs).
- `prepared_dataset_c/` — byte-identical Dataset C copies (rule R8) plus
  `metadata_pending_records.csv` and `metadata_annotations.csv`.
- `quarantined_records/` — 0 records quarantined (see its README).
- `validation_reports/` — independent audit (`audit_dataset_b.json`,
  `audit_dataset_c.json`) and packaged-validator rerun evidence.
- `repair_logs/` — every transformation with reasons and affected counts.
- `compatibility_reports/` — interface tests on isolated DBs + the
  189-scenario evaluation (JSON + CSV).

Reproduce: `python3 scripts/data_preparation/audit_datasets.py` ·
`prepare_datasets.py` · `compatibility_test.py` · `evaluate_scenarios.py`.
