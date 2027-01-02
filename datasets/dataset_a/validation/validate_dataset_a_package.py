#!/usr/bin/env python3
"""Validator for the STOCKMIND Dataset A research package (datasets/dataset_a).

Stdlib only. Verifies package structure, CSV/JSON integrity, licensing-status
vocabulary, evidence URLs, instrument-coverage agreement with Dataset C,
absence of market-data records, Drive-original hash agreement, and the
SHA-256 manifest. Writes validation_reports/validation_results.json.
Exits non-zero if any check FAILs. Run: python3 datasets/dataset_a/validation/validate_dataset_a_package.py
"""
import csv
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve()
PACKAGE = HERE.parents[1]            # datasets/dataset_a
ROOT = HERE.parents[3]               # repo root
RESULTS = PACKAGE / "validation_reports" / "validation_results.json"
MIRROR = ROOT / "google_drive" / ("Navigating Financial Data Licensing_ A Compliance-First Guide "
                                  "to Selecting Providers for AI Stock Market Modeling.md")
DATASET_C_INSTRUMENTS = ROOT / "STOCKMIND_DATA_PREPARATION" / "prepared_dataset_c" / "instruments.csv"
DRIVE_MD5 = "534e432b57df415c7fef5c44a8c4755f"
ALLOWED_STATUSES = {"EXPLICITLY_ALLOWED", "EXPLICITLY_PROHIBITED",
                    "REQUIRES_WRITTEN_PERMISSION", "UNCLEAR", "NOT_DOCUMENTED"}
REQUIRED_FILES = [
    "README.md",
    "provider_research/provider_comparison_matrix.csv",
    "provider_research/daily_5min_availability_matrix.csv",
    "licensing/licensing_matrix.csv",
    "licensing/licensing_quotations.md",
    "instrument_coverage/instrument_coverage.csv",
    "schemas/field_mapping_and_contract.md",
    "provenance/source_manifest.json",
    "documentation/integration_guide.md",
    "documentation/known_limitations_and_unresolved.md",
    "validation_reports/audit_report.md",
    "validation/validate_dataset_a_package.py",
]
EXPECTED_HEADERS = {
    "provider_research/provider_comparison_matrix.csv":
        ["provider", "market", "documented_products", "daily_depth_documented",
         "five_minute_documented", "adjustment_documented", "ai_training_status",
         "redistribution_status", "evidence_url", "evidence_tier", "notes"],
    "provider_research/daily_5min_availability_matrix.csv":
        ["provider", "market", "timeframe", "documented_start_or_depth",
         "evidence_url", "evidence_tier", "classification", "notes"],
    "licensing/licensing_matrix.csv":
        ["provider", "right", "status", "evidence_url", "verbatim_or_close_excerpt",
         "evidence_tier", "verified_date", "notes"],
    "instrument_coverage/instrument_coverage.csv":
        ["instrument_id", "symbol", "exchange_code", "market",
         "verification_status_dataset_c", "us_provider_coverage_claimed",
         "in_provider_coverage_claimed", "five_minute_status", "notes"],
}
MIRROR_SECTIONS = ["Evaluation of US Equities Data Providers",
                   "Assessment of Indian Equities Data Providers",
                   "Comparative Analysis of Data Licensing for AI Model Training",
                   "Technical Capabilities and Integration for Research Pipelines",
                   "Final Recommendations and Strategic Implementation Path"]
MARKET_HEADERS = {"open", "high", "low", "close", "volume", "ohlc", "adj_close", "adjusted_close"}
ALLOWED_EXTS = {".md", ".csv", ".json", ".py", ".txt"}

checks = []


def record(name, ok, detail):
    checks.append({"check": name, "status": "PASS" if ok else "FAIL", "detail": detail})


def read_csv(rel):
    with open(PACKAGE / rel, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        return reader.fieldnames, list(reader)


def md5_of(path):
    h = hashlib.md5()
    h.update(Path(path).read_bytes())
    return h.hexdigest()


def main():
    # 1. required files
    missing = [f for f in REQUIRED_FILES if not (PACKAGE / f).is_file()]
    record("required_files_exist", not missing,
           "missing=" + ",".join(missing) if missing else f"all {len(REQUIRED_FILES)} present")

    # 2. CSV headers + parse
    tables = {}
    header_problems = []
    for rel, expected in EXPECTED_HEADERS.items():
        try:
            fields, rows = read_csv(rel)
            tables[rel] = rows
            if fields != expected:
                header_problems.append(rel)
        except Exception as exc:  # noqa: BLE001
            header_problems.append(f"{rel} ({exc})")
    record("csv_headers_exact", not header_problems,
           "problems=" + ";".join(header_problems) if header_problems else "4/4 headers exact, all parse")

    # 3. no market-data shaped CSVs inside the package
    offenders = []
    for rel, rows_header in EXPECTED_HEADERS.items():
        fields, _ = read_csv(rel)
        bad = MARKET_HEADERS.intersection(f.lower() for f in fields)
        if bad:
            offenders.append(f"{rel}:{sorted(bad)}")
    record("no_market_data_columns", not offenders,
           "offenders=" + ";".join(offenders) if offenders else "no OHLCV-shaped columns in any package CSV")

    # 4. licensing vocabulary + URLs
    lic = tables.get("licensing/licensing_matrix.csv", [])
    bad_status = [r["status"] for r in lic if r["status"] not in ALLOWED_STATUSES]
    bad_url = [r["provider"] for r in lic if not r["evidence_url"].startswith("https://")]
    record("licensing_status_vocabulary", not bad_status and not bad_url,
           f"rows={len(lic)} bad_status={bad_status} bad_url={bad_url}")
    comp = tables.get("provider_research/provider_comparison_matrix.csv", [])
    bad_comp = [r["provider"] for r in comp
                if r["ai_training_status"] not in ALLOWED_STATUSES
                or r["redistribution_status"] not in ALLOWED_STATUSES]
    record("comparison_status_vocabulary", not bad_comp and len(comp) >= 13,
           f"providers={len(comp)} bad={bad_comp}")

    # 5. coverage vs Dataset C
    cov = tables.get("instrument_coverage/instrument_coverage.csv", [])
    cov_ids = {r["instrument_id"] for r in cov}
    c_ids, c_status = {}, {}
    if DATASET_C_INSTRUMENTS.is_file():
        with open(DATASET_C_INSTRUMENTS, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                c_ids[r["instrument_id"]] = r
                c_status[r["instrument_id"]] = r.get("verification_status", "")
    mismatch = []
    for iid, r in ((r["instrument_id"], r) for r in cov):
        if iid not in c_ids:
            mismatch.append(iid + ":not_in_C")
        elif r["verification_status_dataset_c"] != c_status.get(iid, ""):
            mismatch.append(iid + ":status")
    record("coverage_matches_dataset_c", cov_ids == set(c_ids) and not mismatch,
           f"coverage_rows={len(cov)} dataset_c_rows={len(c_ids)} mismatch={mismatch}")

    # 6. file-extension whitelist (no binaries/db/price files)
    odd = []
    for p in PACKAGE.rglob("*"):
        if p.is_file() and p.name not in {"SHA256SUMS.txt", "validation_results.json"} \
                and p.suffix.lower() not in ALLOWED_EXTS:
            odd.append(str(p.relative_to(PACKAGE)))
    record("package_contains_no_data_files", not odd,
           "odd=" + ",".join(odd) if odd else "only .md/.csv/.json/.py/.txt present")

    # 7. provenance manifest + Drive original hash agreement
    manifest_ok, mdetail = False, ""
    try:
        manifest = json.loads((PACKAGE / "provenance/source_manifest.json").read_text(encoding="utf-8"))
        entry = manifest["files"][0]
        local_md5 = md5_of(MIRROR) if MIRROR.is_file() else "MISSING"
        mirror_ok = MIRROR.is_file() and local_md5 == DRIVE_MD5 and entry["md5"] == DRIVE_MD5
        manifest_ok = bool(entry["role"] == "DATASET_A_PACKAGE_ORIGINAL" and mirror_ok
                           and entry["contains_market_data"] is False)
        mdetail = f"drive_md5={entry['md5']} local_mirror_md5={local_md5} role={entry['role']}"
    except Exception as exc:  # noqa: BLE001
        mdetail = f"error={exc}"
    record("provenance_manifest_and_original_hash", manifest_ok, mdetail)

    # 8. Drive mirror is the complete 5-section guide
    sections_ok, sdetail = False, "mirror missing"
    if MIRROR.is_file():
        text = MIRROR.read_text(encoding="utf-8", errors="replace")
        absent = [s for s in MIRROR_SECTIONS if s not in text]
        sections_ok = not absent
        sdetail = f"sections_present={len(MIRROR_SECTIONS) - len(absent)}/{len(MIRROR_SECTIONS)} absent={absent}"
    record("original_mirror_complete", sections_ok, sdetail)

    # 9. README honesty banner
    readme = (PACKAGE / "README.md").read_text(encoding="utf-8") if (PACKAGE / "README.md").is_file() else ""
    record("readme_no_market_data_banner", "CONTAINS NO MARKET DATA" in readme,
           "banner present" if "CONTAINS NO MARKET DATA" in readme else "banner MISSING")

    # 10. SHA-256 manifest (covers everything except itself and the generated results file)
    sums_path = PACKAGE / "SHA256SUMS.txt"
    excluded = {"SHA256SUMS.txt", "validation_results.json"}
    if not sums_path.is_file():
        record("sha256_manifest", False, "SHA256SUMS.txt missing (generate after first run)")
    else:
        listed, problems = {}, []
        for line in sums_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            digest, _, rel = line.partition("  ")
            listed[rel.strip()] = digest.strip()
            target = PACKAGE / rel.strip()
            if not target.is_file():
                problems.append(rel + ":missing")
            elif hashlib.sha256(target.read_bytes()).hexdigest() != digest.strip():
                problems.append(rel + ":hash_mismatch")
        present = {str(p.relative_to(PACKAGE)) for p in PACKAGE.rglob("*")
                   if p.is_file() and p.name not in excluded}
        unlisted = sorted(present - set(listed))
        if unlisted:
            problems.append("unlisted:" + ",".join(unlisted))
        record("sha256_manifest", not problems,
               f"listed={len(listed)} problems={problems or 'none'}")

    passed = sum(1 for c in checks if c["status"] == "PASS")
    results = {
        "generated_date": datetime.now(timezone.utc).date().isoformat(),
        "package": "datasets/dataset_a",
        "validator": "validation/validate_dataset_a_package.py",
        "checks": checks,
        "summary": {"total": len(checks), "pass": passed, "fail": len(checks) - passed},
    }
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(results["summary"], sort_keys=True))
    for c in checks:
        print(f"{c['status']:4s} {c['check']}: {c['detail']}")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
