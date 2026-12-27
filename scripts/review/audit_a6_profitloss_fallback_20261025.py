#!/usr/bin/env python3
"""Read-only sample audit of ProfitLoss fallback rows against full DART statements."""
import gzip, json, sys
import shutil
import subprocess
import hashlib
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.review.audit_a6_align_raw_restatement_20261024 import psql_rows, RAW

OUT = Path(__file__).resolve().parents[2] / "research_outputs/a6_profitloss_fallback_review_20261025.json"
ROOT = OUT.parents[1]

def basis_from_path(path):
    name = Path(path).name
    for basis in ("CFS", "OFS"):
        if f"_0_{basis}.json.gz" in name:
            return basis
    return None

def source_metadata():
    script = Path(__file__)
    return {
        "script_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "script_hash": hashlib.sha256(script.read_bytes()).hexdigest(),
        "git_dirty": bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip()),
    }

def classify_window(statements, target_basis):
    """Classify only the financial-statement basis used by the evidence."""
    if target_basis not in {"CFS", "OFS"}:
        return "UNKNOWN_BASIS"
    target_rows = [x for x in statements if target_basis not in x.get("missing_basis", [])]
    if not target_rows:
        return "UNKNOWN_MISSING_SOURCE"
    if any(target_basis in x.get("missing_basis", []) for x in statements):
        return "UNKNOWN_MISSING_SOURCE"
    if any(x.get("nci_accounts_by_basis", {}).get(target_basis) for x in statements):
        return "FALLBACK_INELIGIBLE_NCI_IN_WINDOW"
    return "FALLBACK_ELIGIBLE_NO_NCI_IN_WINDOW"

def inspect(code, year):
    years = []
    for y in (year, year + 1, year + 2):
        by_basis = {}
        for basis in ("CFS", "OFS"):
            p = RAW / code / f"{y}_0_{basis}.json.gz"
            if p.exists():
                rows = json.load(gzip.open(p, "rt", encoding="utf-8"))
                by_basis[basis] = [
                    {"account_id": r.get("account_id"), "account_nm": r.get("account_nm")}
                    for r in rows
                    if "NonControllingInterests" in str(r.get("account_id") or "") or "비지배" in str(r.get("account_nm") or "")
                ]
        years.append({"year": y, "nci_accounts_by_basis": by_basis,
                      "missing_basis": [b for b in ("CFS", "OFS") if b not in by_basis]})
    return years

def main():
    audit = json.loads((Path(__file__).resolve().parents[2] / "research_outputs/a6_align_raw_restatement_20261024.json").read_text())
    candidates = []
    classification_counts = {}
    for row in audit.get("mismatch_candidates", []):
        ni = row.get("fields", {}).get("net_income", {})
        if ni.get("classification") == "MISMATCH" and any(e.get("account_id") in {"ifrs_ProfitLoss", "ifrs-full_ProfitLoss"} for e in ni.get("evidence", [])):
            key = (row["stock_code"], int(row["year"]))
            basis = next((basis_from_path(e.get("path", "")) for e in ni.get("evidence", []) if basis_from_path(e.get("path", ""))), None)
            if not any(x[:2] == key for x in candidates): candidates.append((key[0], key[1], basis))
    sample = []
    for code, year, basis in candidates:
        if len(sample) >= 25: break
        evidence = inspect(code, year)
        classification = classify_window(evidence, basis)
        target = evidence[0].get("nci_accounts_by_basis", {}).get(basis, []) if basis else []
        window_nci = any(x["nci_accounts_by_basis"].get(basis, []) for x in evidence) if basis else False
        classification_counts[classification] = classification_counts.get(classification, 0) + 1
        sample.append({"stock_code": code, "year": year, "statements": evidence,
                       "target_basis": basis, "nci_present_target": bool(target),
                       "nci_present_anywhere_in_window": window_nci,
                       "classification": classification})
    out = {"checked_at": datetime.now().isoformat(timespec="seconds"), "read_only": True,
           **source_metadata(),
           "db_writes": 0, "candidate_count": len(candidates), "sample_size": len(sample),
           "classification_counts": classification_counts,
           "window_basis_rationale": "year..year+2 is checked because the next annual DART report carries prior-year comparative columns; missing source is never treated as no NCI.",
           "sample": sample,
           "rule_result": "fallback is safe only when nci_present_anywhere is false; any true case must return ACCOUNT_UNAVAILABLE",
           "approval_required": "ELIGIBLE rows are candidates only; ledger application requires separate approval."}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    versioned = OUT.with_name(f"{OUT.stem}_{out['checked_at'].replace(':','').replace('-','')}_{out['script_commit'][:7]}.json")
    shutil.copy2(OUT, versioned)
    print(json.dumps({"output": str(OUT), "candidate_count": len(candidates), "sample_size": len(sample),
                      "target_nci_present": sum(x["nci_present_target"] for x in sample),
                      "window_nci_present": sum(x["nci_present_anywhere_in_window"] for x in sample),
                      "classification_counts": classification_counts, "db_writes": 0}, ensure_ascii=False))

if __name__ == "__main__": main()
