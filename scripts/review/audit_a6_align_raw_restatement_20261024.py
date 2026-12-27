#!/usr/bin/env python3
"""Read-only A6 comparison using owner-attributable NI and restated evidence."""
from __future__ import annotations

import gzip
import json
import math
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
import importlib.util
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
_MAPPER_SPEC = importlib.util.spec_from_file_location(
    "dart_statement_account_mapper",
    ROOT / "collectors/dart_statement_account_mapper.py",
)
_MAPPER = importlib.util.module_from_spec(_MAPPER_SPEC)
assert _MAPPER_SPEC.loader is not None
_MAPPER_SPEC.loader.exec_module(_MAPPER)
resolve_statement_field = _MAPPER.resolve_statement_field

RAW = ROOT.parent / "data_raw" / "dart_fnltt"
OUTPUT = ROOT / "research_outputs/a6_align_raw_restatement_20261024.json"
TOLERANCE = 2_000_000.0


def psql_rows(sql: str) -> list[list[str]]:
    result = subprocess.run([
        "psql", "postgresql://stock_dashboard:REDACTED_DB_PASSWORD@127.0.0.1:5432/stock_dashboard",
        "-At", "-F", "\t", "-c", sql,
    ], check=True, capture_output=True, text=True)
    return [line.split("\t") for line in result.stdout.splitlines() if line]


def num(value) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def load_raw(code: str, year: int) -> dict:
    path = RAW / code / f"{year}_0_CFS.json.gz"
    if not path.exists():
        return {"path": str(path), "exists": False, "selected": {}, "has_nci": False}
    rows = json.load(gzip.open(path, "rt", encoding="utf-8"))
    revenue = []
    owners = []
    has_nci = any(
        "NonControllingInterests" in str(row.get("account_id") or "")
        or "비지배" in str(row.get("account_nm") or "")
        for row in rows
    )
    for row in rows:
        field = resolve_statement_field(
            row.get("account_id"), row.get("account_nm"),
            allow_total_net_income=not has_nci,
        )
        if field == "revenue":
            revenue.append(row)
        elif field == "net_income":
            owners.append(row)
    # Prefer the explicit IFRS owner-attributable account, never total profit.
    revenue.sort(key=lambda r: (str(r.get("account_id") or "") not in {"ifrs_Revenue", "ifrs-full_Revenue"}, len(str(r.get("account_nm") or ""))))
    owners.sort(key=lambda r: ("ProfitLossAttributableToOwnersOfParent" not in str(r.get("account_id") or ""), len(str(r.get("account_nm") or ""))))
    selected = {}
    if revenue:
        selected["revenue"] = revenue[0]
    if owners:
        selected["net_income"] = owners[0]
    return {"path": str(path), "exists": True, "rows": len(rows), "selected": selected, "has_nci": has_nci}


def evidence_for(code: str, year: int, field: str, current: dict, next_year: dict, next2: dict) -> list[dict]:
    evidence = []
    if current.get("exists") and field in current.get("selected", {}):
        row = current["selected"][field]
        evidence.append({"kind": "ORIGINAL", "path": current["path"], "column": "thstrm_amount", "value": num(row.get("thstrm_amount")), "account_id": row.get("account_id"), "account_nm": row.get("account_nm")})
    if next_year.get("exists") and field in next_year.get("selected", {}):
        row = next_year["selected"][field]
        evidence.append({"kind": "RESTATED_COMPARATIVE", "path": next_year["path"], "column": "frmtrm_amount", "value": num(row.get("frmtrm_amount")), "account_id": row.get("account_id"), "account_nm": row.get("account_nm")})
    if next2.get("exists") and field in next2.get("selected", {}):
        row = next2["selected"][field]
        evidence.append({"kind": "RESTATED_COMPARATIVE", "path": next2["path"], "column": "bfefrmtrm_amount", "value": num(row.get("bfefrmtrm_amount")), "account_id": row.get("account_id"), "account_nm": row.get("account_nm")})
    return evidence


def field_result(db_value: str, evidence: list[dict]) -> dict:
    db = num(db_value)
    if db is None or not evidence:
        return {"classification": "ACCOUNT_UNAVAILABLE", "db_value": db, "evidence": evidence, "matched_evidence": []}
    matches = [e for e in evidence if e["value"] is not None and abs(db - e["value"]) <= TOLERANCE]
    if not matches:
        rates = [abs(db - e["value"]) / abs(e["value"]) if e["value"] else math.inf for e in evidence if e["value"] is not None]
        return {"classification": "MISMATCH", "db_value": db, "evidence": evidence, "matched_evidence": [], "minimum_difference_rate": min(rates) if rates else None}
    kinds = {e["kind"] for e in matches}
    return {"classification": "MATCH_ORIGINAL" if "ORIGINAL" in kinds else "MATCH_RESTATED", "db_value": db, "evidence": evidence, "matched_evidence": matches, "minimum_difference_rate": 0.0}


def main() -> None:
    db_rows = psql_rows("""
        SELECT stock_code, year, COALESCE(revenue::text,''), COALESCE(net_income::text,''), data_source
        FROM financial_data
        WHERE report_type='CFS' AND COALESCE(quarter,0)=0
          AND data_source ILIKE '%align_raw_20261011%'
        ORDER BY stock_code, year
    """)
    rows = []
    counts = Counter()
    mismatch_rates = []
    for code, year_text, db_revenue, db_net_income, source in db_rows:
        year = int(year_text)
        current = load_raw(code, year)
        if not current.get("exists"):
            continue
        next_year = load_raw(code, year + 1)
        next2 = load_raw(code, year + 2)
        fields = {}
        for field, db_value in (("revenue", db_revenue), ("net_income", db_net_income)):
            evidence = evidence_for(code, year, field, current, next_year, next2)
            if field == "net_income" and any(x.get("has_nci") for x in (current, next_year, next2)):
                evidence = [e for e in evidence if e.get("account_id") not in {"ifrs_ProfitLoss", "ifrs-full_ProfitLoss"}]
            fields[field] = field_result(db_value, evidence)
            if fields[field].get("minimum_difference_rate") is not None and fields[field]["classification"] == "MISMATCH":
                mismatch_rates.append(fields[field]["minimum_difference_rate"])
        classifications = {f["classification"] for f in fields.values()}
        if "ACCOUNT_UNAVAILABLE" in classifications:
            row_class = "ACCOUNT_UNAVAILABLE"
        elif "MISMATCH" in classifications:
            row_class = "MISMATCH"
        elif "MATCH_RESTATED" in classifications:
            row_class = "MATCH_RESTATED"
        else:
            row_class = "MATCH_ORIGINAL"
        counts[row_class] += 1
        item = {"stock_code": code, "year": year, "quarter": 0, "data_source": source, "row_classification": row_class, "fields": fields}
        rows.append(item)
    mismatches = [r for r in rows if r["row_classification"] == "MISMATCH"]
    unavailable = [r for r in rows if r["row_classification"] == "ACCOUNT_UNAVAILABLE"]
    field_counts = {
        field: dict(Counter(r["fields"][field]["classification"] for r in rows))
        for field in ("revenue", "net_income")
    }
    # Stable deterministic sample for audit review.
    sample = mismatches[:10]
    out = {
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "read_only": True, "db_writes": 0, "tolerance_krw": TOLERANCE,
        "account_mapper": "collectors/dart_statement_account_mapper.py:v1",
        "basis": "owner-attributable ProfitLossAttributableToOwnersOfParent; original thstrm_amount plus next-year frmtrm_amount and two-year bfefrmtrm_amount",
        "input_rows": len(db_rows), "local_raw_rows_compared": len(rows),
        "classification_counts": dict(counts),
        "field_classification_counts": field_counts,
        "final_mismatch_count": len(mismatches),
        "difference_rate_distribution": {
            "min": min(mismatch_rates) if mismatch_rates else None,
            "median": sorted(mismatch_rates)[len(mismatch_rates)//2] if mismatch_rates else None,
            "p90": sorted(mismatch_rates)[int(len(mismatch_rates)*0.9)] if mismatch_rates else None,
            "max": max(mismatch_rates) if mismatch_rates else None,
        },
        "mismatch_candidates": mismatches,
        "account_unavailable_candidates": unavailable,
        "sample_10": sample,
        "self_check_003480_2016": next((r for r in rows if r["stock_code"] == "003480" and r["year"] == 2016), None),
    }
    OUTPUT.write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(OUTPUT), "input_rows": len(db_rows), "local_raw_rows_compared": len(rows), "classification_counts": dict(counts), "final_mismatch_count": len(mismatches), "db_writes": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()
