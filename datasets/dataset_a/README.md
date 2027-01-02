# STOCKMIND Dataset A — Provider Research & Integration Package (V1.7)

> **STATUS: RESEARCH / REFERENCE ONLY — THIS PACKAGE CONTAINS NO MARKET DATA.**
> It contains no candles, no price records, no tick data, and nothing that may be
> ingested into the STOCKMIND engine. It is the audited, corrected form of the
> pre-existing Dataset A research document found in Google Drive, plus the
> matrices, licensing evidence and integration contract needed **if** lawful
> data rights are ever obtained. No data has been purchased or acquired.

## What Dataset A is (and is not)

- **Dataset A** = historical *real-market* data to be sourced from a licensed
  external provider (daily + 5-minute OHLCV, corporate actions, exchange-
  qualified instrument IDs). **No such records exist anywhere in this
  repository or in Drive today.** What exists is provider *research*.
- **Dataset B** = synthetic/simulated scenarios (`SYNTHFnnnn`, source
  `simulated`). Audited and prepared in commit `4fe806f`. Never real data.
- **Dataset C** = reference metadata only (23 instruments, calendars,
  corporate-action metadata). Audited in commit `4fe806f`. Contains no prices.
These three must never be mixed or substituted for one another.

## Original source (preserved untouched)

| Field | Value |
|---|---|
| Drive file name | `Navigating Financial Data Licensing_ A Compliance-First Guide to Selecting Providers for AI Stock Market Modeling.md` |
| Drive file ID | `16DK040NFQ30dHVjENfvKYTKq0w8mrkrB` |
| Drive MD5 / size | `534e432b57df415c7fef5c44a8c4755f` / 59,891 bytes |
| Drive created / modified | 2027-01-02T07:26:26.704Z / 2027-01-02T07:27:26.569Z (version 4) |
| Parent folder | `0AF3eAld7pCxvUk9PVA` (same folder as the B/C ZIP) |
| Repo mirror (canonical copy) | `google_drive/Navigating Financial Data Licensing_ A Compliance-First Guide to Selecting Providers for AI Stock Market Modeling.md` (committed in `4fe806f`; MD5 re-verified identical on 2027-01-02) |

The Drive original was **read only** and is byte-unchanged. The repo mirror is
the single canonical copy; this package references it rather than duplicating
59,891 bytes. A full Drive census (all drives, root, trash, shared drives)
found exactly 3 files in the accessible Drive — there is no other Dataset A
folder, no second version, and no Dataset A market-data file. See
`provenance/source_manifest.json` and `validation_reports/audit_report.md` §1.

## Contents of this package

| Path | Contents |
|---|---|
| `provider_research/provider_comparison_matrix.csv` | 13 providers × products/depths/adjustment/AI-training & redistribution status, with evidence URL + tier per row |
| `provider_research/daily_5min_availability_matrix.csv` | Per-provider daily and 5-minute availability, documented starts, evidence tier, claim classification |
| `licensing/licensing_matrix.csv` | Right-by-right licensing statuses using **only** the five approved statuses, with official URL + verbatim excerpt |
| `licensing/licensing_quotations.md` | Verbatim licensing excerpts with source URLs (primary evidence) |
| `instrument_coverage/instrument_coverage.csv` | The 23 Dataset C instruments × Dataset A provider coverage (claim-level; no data held) |
| `schemas/field_mapping_and_contract.md` | Current engine candle contract, gaps, and the proposed (unimplemented) Dataset A mapping/provenance contract |
| `provenance/source_manifest.json` | Drive inventory + hashes + dataset-role designation for every Drive file |
| `documentation/integration_guide.md` | Lawful acquisition → ingestion procedure, if rights are ever obtained |
| `documentation/known_limitations_and_unresolved.md` | Limitations and numbered unresolved questions (UQ-01…) |
| `validation/validate_dataset_a_package.py` | Executable package validator (stdlib only) |
| `validation_reports/audit_report.md` | Stage 1–2 audit: inventory, claim-by-claim verification, classifications |
| `validation_reports/validation_results.json` | Machine-readable output of the validator run |
| `SHA256SUMS.txt` | SHA-256 manifest for this package |

Final integration report: `reports/dataset_a/STOCKMIND_DATASET_A_INTEGRATION_REPORT.md`.

## Hard rules for Dataset A

1. **No ingestion from this folder.** There is nothing here to ingest.
2. **No purchase recommendation is made.** Several providers are unaffordable
   or sales-only; none should be bought until AI-training and redistribution
   rights are established **in writing** and reviewed by an adult/legal
   reviewer. Silence in a licence is not permission; API access is not data
   rights; personal use is not AI-training permission.
3. **Licensing statuses** use exactly: `EXPLICITLY_ALLOWED`,
   `EXPLICITLY_PROHIBITED`, `REQUIRES_WRITTEN_PERMISSION`, `UNCLEAR`,
   `NOT_DOCUMENTED` — always with the official URL and verbatim wording.
4. **Unverified guide claims** are marked `UNVERIFIED` / `REQUIRES_REVIEW`;
   facts are classified Verified / Provider claim / Unverified / Analyst
   interpretation / Missing. Nothing was invented to fill gaps.
5. **NSE and BSE series are never merged**; Dataset C IDs
   (`EQ:XNSE:…`, `EQ:XBOM:…`) are the canonical instrument identity.
6. If a provider's terms bar redistribution, **only metadata/schemas/docs may
   ever be committed** — never restricted provider data.

## Verification method (2027-01-02)

Every load-bearing claim in the original guide was spot-checked against the
provider's own pages/terms (evidence tiers: `OFFICIAL_FETCHED`,
`OFFICIAL_SNIPPET`, `SECONDARY`, `GUIDE_CLAIM_ONLY`). Three guide claims did
not survive verification: the Tiingo AI-training ban (current terms contradict
it), `EODHD $399 Internal` pricing (secondary-only), and the guide's
"Message-Centric Protocol" expansion of MCP. One guide claim was materially
strengthened (BharatStock cl. 28/31 verified verbatim). Full table:
`validation_reports/audit_report.md` §3.
