# STOCKMIND V1.7 — Dataset A Existing-Package Integration Report

Date: 2027-01-02 · Branch: `arena/fe1acb3d-boxzstocks` · Base: `4fe806f` (B/C audit)
Package: `datasets/dataset_a/` · Commit: this changeset (hash via `git log` on the branch)

## Verdict

**NOT READY for data use — and never was.** The existing Dataset A package in
Google Drive is a provider-research/licensing guide containing **zero market
records**. No lawful AI-training + redistribution path is documented for any
provider on current evidence, and no data has been purchased or acquired.

**READY as an audited, corrected research package:** the Drive original is
inventoried, hash-verified, claim-checked against official sources, and
re-issued as matrices/schemas/docs with originals untouched. Nothing in the
engine, Dataset B, or Dataset C was modified.

## 1. Drive findings (Stage 0)

Census method: `list_files` over all drives (include trashed separately),
root listing, shared-drive listing (0 drives), and name/full-text searches
(`DATASET_A`, `DATASET`, `Dataset`, `STOCKMIND`, `V17`, fullText `Dataset A`).
**The accessible Drive contains exactly 3 files. There is no Dataset A
folder and no second version.**

| File | ID | Size | Role determined |
|---|---|---|---|
| `Navigating Financial Data Licensing_ A Compliance-First Guide…md` | `16DK040NFQ30dHVjENfvKYTKq0w8mrkrB` | 59,891 B (md5 `534e432b57df415c7fef5c44a8c4755f`, Drive version 4) | **Dataset A original** — research only |
| `STOCKMIND_V17_DATASETS.zip` | `1gzTOyLTzdUErTpPvc2rQhFqvc1RdlL1v` | 1,236,063 B | Dataset B+C archive (already integrated in `4fe806f`); excluded from A |
| `Large World and Performance Skill Library.md` | `1YVu6PpZOkkvWedlYhY13oMiAeWOmSIhB` | 15,194 B | Unrelated; excluded unread |

Machine inventory: `datasets/dataset_a/provenance/source_manifest.json`.

## 2. Original contents (Stage 1)

126-line guide, 5 sections, 5 comparison tables, inline `[n]` citations with
**no bibliography**. Contains provider evaluation narrative (US: EODHD,
Massive, Alpha Vantage, algoseek, Databento; India: TrueData, DalalOS,
BharatStock, Tick Data, ICE, Zerodha/Upstox), AI-licensing analysis, and
recommendations (DalalOS + EODHD starting options; Tick Data / algoseek /
Databento ideal). **No price records, schemas, manifests, instrument-ID
spec, or timestamp spec.** It is research, not data — confirmed before any
correction was written.

## 3. Problems found (Stage 2; full table in `validation_reports/audit_report.md` §3)

28 load-bearing claims checked against official provider pages/terms:
7 Verified, 9 Provider claim, 8 Unverified/contradicted, 4 Analyst
interpretation, 7 Missing items. Material defects corrected:

1. **Tiingo claim rejected** — guide's "free/starter ban AI; Power allows
   internal research" is contradicted by current official terms (Starter/
   Trial: no persistent storage at all; Power excluded from the exception).
2. **Massive adjustment corrected** — split-adjusted only, no dividend
   adjustment, flat files unadjusted (guide implied full CA coverage).
3. **DalalOS caveat restored** — vendor holds **no** NSE/BSE licence; its
   "models for your team" internal-use line sits on exchange prices it has
   no documented right to license → legal-review flag (UQ-07).
4. **EODHD commercial prices downgraded** — $399/$2,499 are secondary-only.
5. **ICE NSE 15-year claim downgraded** to Unverified (UQ-08).
6. **"Message-Centric Protocol" corrected** (Model Context Protocol);
   unverified provider-MCP claims not relied on.
7. **Databento "since 2018" refined** per timeframe (ticks 2018-05-01;
   L0 16+ yrs; daily backfill ≥2010 in progress).
8. **BharatStock verified & strengthened** — cl.28/cl.31 read verbatim:
   request-time AI querying always allowed; internal model *evaluation*
   allowed on Developer+; *training*/distribution needs a written Model
   Training License; liquidated damages for unlicensed use.
9. All bare "likely permissible" inferences replaced with the five-status
   licensing vocabulary + evidence tier + official URL.

## 4. Corrections & files added (Stages 3–5)

Nothing existing was modified. Added (only):

- `datasets/dataset_a/README.md` — status banner, hard rules, contents map
- `datasets/dataset_a/provider_research/provider_comparison_matrix.csv` (13 providers)
- `datasets/dataset_a/provider_research/daily_5min_availability_matrix.csv` (26 rows)
- `datasets/dataset_a/licensing/licensing_matrix.csv` (59 right-rows, 5-status vocabulary)
- `datasets/dataset_a/licensing/licensing_quotations.md` (verbatim primary evidence)
- `datasets/dataset_a/instrument_coverage/instrument_coverage.csv` (23/23 Dataset C instruments)
- `datasets/dataset_a/schemas/field_mapping_and_contract.md` (engine contract + gaps + proposed sidecars — unimplemented)
- `datasets/dataset_a/provenance/source_manifest.json`
- `datasets/dataset_a/documentation/integration_guide.md` (Gate 0 legal clearance first)
- `datasets/dataset_a/documentation/known_limitations_and_unresolved.md` (UQ-01…UQ-12)
- `datasets/dataset_a/validation/validate_dataset_a_package.py` + `validation_reports/`
- `datasets/dataset_a/SHA256SUMS.txt`
- `reports/dataset_a/STOCKMIND_DATASET_A_INTEGRATION_REPORT.md` (this file)

## 5. Originals preserved

Drive files were listed/read only — nothing modified, moved, renamed, or
deleted. The repo mirror of the guide (committed in `4fe806f`) was re-hashed:
local MD5 `534e432b57df415c7fef5c44a8c4755f` == Drive MD5. It remains the
single canonical copy; the package references it by path instead of
duplicating 59,891 bytes. `git status` before commit showed only the new
`datasets/` tree — zero unrelated files touched (engine, B/C artefacts,
`DEVELOPMENT_STATUS.md` untouched).

## 6. Actual-data status

**None.** No candles, ticks, quotes, corporate-action records, or any other
market observations exist in Drive, in this package, or in the repo for
Dataset A. No synthetic record was created or relabelled as real. Dataset A
remains fully distinct from B (synthetic) and C (metadata).

## 7. Licensing concerns (headline)

| Provider | AI training (internal) | Redistribution | Note |
|---|---|---|---|
| Massive | `EXPLICITLY_PROHIBITED` (individual) | via Business licence | Hard disqualifier for training purpose |
| BharatStock | evaluation allowed Developer+; training `REQUIRES_WRITTEN_PERMISSION` | `EXPLICITLY_PROHIBITED` (Exchange Data w/o own NSE/BSE licence) | Cl.28/31 verified verbatim |
| DalalOS | `EXPLICITLY_ALLOWED` internal-team models* | `EXPLICITLY_PROHIBITED` | *Vendor holds no exchange licence — UQ-07 |
| EODHD, Alpha Vantage, algoseek, Databento, Tiingo, TrueData | `UNCLEAR` | `REQUIRES_WRITTEN_PERMISSION` / `UNCLEAR` | Silence ≠ permission |
| Tick Data, ICE | `REQUIRES_WRITTEN_PERMISSION` | `REQUIRES_WRITTEN_PERMISSION` / prohibited resp. | Sales-negotiated; AI must be named |
| Zerodha, Upstox | `NOT_DOCUMENTED` | `NOT_DOCUMENTED` | Official terms unfetched (UQ-09) |

Full evidence: `licensing/licensing_matrix.csv`, `licensing_quotations.md`.
**Recommendation: acquire nothing until a provider grants the exact rights in
writing and an adult/legal reviewer approves.** If redistribution is barred
for the eventual choice, only metadata/schemas/docs may be committed — never
provider data.

## 8. Compatibility findings (Stage 4)

Engine today: bare-ticker symbol regex (rejects Dataset C `EQ:…` IDs),
`source ∈ {fictional,historical,simulated}`, epoch-second grid-aligned
timestamps, single close, first-wins storage, complete-bucket resampling,
V1.6 features warm at bar 50. A future lawful feed must cross: symbol-grammar
decision (UQ-11), provider labelling (proposed `historical`/`observed` +
provenance sidecar), timestamp anchors/session grids (incl. Databento
UTC-date daily trap), mutually inconsistent adjustment bases (canonical-series
policy required), conflict pre-detection (store is silently first-wins).
Daily must be ingested natively (5m→1d yields no buckets). Replay needs no
change once those decisions land. B/C integration paths are unaffected.

## 9. Validation results (Stage 6 — executed 2027-01-02)

`python3 datasets/dataset_a/validation/validate_dataset_a_package.py` →
**11/11 PASS, exit 0** (`validation_reports/validation_results.json`):
required files 12/12 · CSV headers exact & parse 4/4 · no OHLCV-shaped
columns · licensing vocabulary (59 rows, 0 violations) · comparison statuses
(13 providers) · coverage == Dataset C (23/23 IDs, statuses incl.
SOURCE_PENDING preserved) · no data/binaries in package · manifest + Drive
MD5 agreement · original mirror complete (5/5 sections) · README banner ·
SHA-256 manifest verifies (12 files, independently via `sha256sum -c`).
Engine import sanity ran OK; no engine code changed, so no engine regression
surface exists (B/C artefacts byte-untouched per `git status`). No test is
reported as passed that was not run.

## 10. Commit / CI (Stage 7)

Branch `arena/fe1acb3d-boxzstocks`; single additive commit pushed without
force; CI result reported in the delivery message (this file is inside that
commit, so the hash itself lives in `git log`).

## 11. Remaining limitations

Snippet-tier evidence for Alpha Vantage/algoseek/TrueData/Tick Data/ICE;
secondary-only Zerodha/Upstox/EODHD-commercial pricing; guide bibliography
absent; BharatStock official limit conflict; Tiingo terms only partially
read; legal-background claims (EU regulations, case law, AI-licence
products) unverified against primary sources. All tracked as UQ-01…UQ-12 in
`documentation/known_limitations_and_unresolved.md`. No provider was
contacted and no credential, subscription, or purchase was made at any point.

## Summary

Dataset A existed in Drive as one research guide — now inventoried,
verified, corrected, and packaged without touching the original or the
B/C work. **Status: research-complete, data-absent, rights-unresolved.
Do not acquire data until Gate 0 (written rights + legal review) passes.**
