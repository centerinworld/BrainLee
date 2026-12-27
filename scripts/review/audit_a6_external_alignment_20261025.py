#!/usr/bin/env python3
"""Read-only A6 external-source alignment and account-mapping dry-run."""
from __future__ import annotations
import gzip, json, subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "research_outputs/a6_external_alignment_20261025.json"
A6 = ROOT / "research_outputs/a6_align_raw_restatement_20261024.json"
sys_path = str(ROOT)
import sys
sys.path.insert(0, sys_path)
from db_compat import connect_primary_db
from collectors.dart_statement_account_mapper import resolve_statement_field

def close(a, b):
    return a is not None and b is not None and abs(float(a)-float(b)) <= max(2_000_000, abs(float(b))*0.005)

def main():
    a6 = json.loads(A6.read_text())
    mismatches = [r for r in a6["mismatch_candidates"] if r["row_classification"] == "MISMATCH"]
    conn = connect_primary_db(timeout=900)
    keys = [(r["stock_code"], int(r["year"]), int(r.get("quarter", 0))) for r in mismatches]
    ext = {}
    for code, year, quarter in keys:
        rows = conn.execute("""SELECT field, db_value, fnguide_value, naver_value, status, cause
            FROM financial_field_verification
            WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type='CFS'""", (code, year, quarter)).fetchall()
        ext[(code, year, quarter)] = {str(x[0]): x for x in rows}
    source_counts = Counter(); field_counts = Counter(); rows_out = []
    for r in mismatches:
        key = (r["stock_code"], int(r["year"]), int(r.get("quarter", 0)))
        item = {"stock_code": key[0], "year": key[1], "quarter": key[2], "fields": {}}
        for field, detail in r["fields"].items():
            if detail["classification"] != "MISMATCH":
                continue
            v = ext.get(key, {}).get(field)
            db = detail.get("db_value")
            fg = v[2] if v else None
            nv = v[3] if v else None
            raw_vals = [e.get("value") for e in detail.get("evidence", []) if e.get("value") is not None]
            if close(db, fg) or close(db, nv):
                cls = "external_source_matches_db"
            elif raw_vals and (any(close(x, fg) for x in raw_vals if fg is not None) or any(close(x, nv) for x in raw_vals if nv is not None)):
                cls = "external_source_matches_raw"
            else:
                cls = "neither_external_nor_raw_matches"
            source_counts[cls] += 1; field_counts[field + ":" + cls] += 1
            item["fields"][field] = {"classification": cls, "db": db, "fnguide": fg, "naver": nv, "raw_evidence": raw_vals}
        rows_out.append(item)
    # Account-unavailable distribution is read from the existing audit output when present.
    # The current artifact intentionally keeps only mismatch candidates; this is a dry-run
    # marker and does not infer missing accounts from absent evidence.
    unavailable = a6.get("account_unavailable_candidates", [])
    account_dist = Counter(); candidate_fields = Counter()
    raw_root = ROOT.parent / "data_raw" / "dart_fnltt"
    for row in unavailable:
        for field, detail in row.get("fields", {}).items():
            if detail.get("classification") != "ACCOUNT_UNAVAILABLE": continue
            candidate_fields[field] += 1
            path = raw_root / row["stock_code"] / f"{int(row['year'])}_0_CFS.json.gz"
            if not path.exists(): continue
            for rr in json.load(gzip.open(path, "rt", encoding="utf-8")):
                nm = str(rr.get("account_nm") or "")
                # Keep the distribution useful for mapping review: component
                # income (이자수익/금융수익) is evidence, not total revenue.
                if field == "revenue" and any(x in nm for x in ("매출", "영업수익")):
                    account_dist[(field, str(rr.get("account_id") or ""), nm)] += 1
                if field == "net_income" and any(x in nm for x in ("당기순이익", "당기순손익", "순이익(손실)")):
                    account_dist[(field, str(rr.get("account_id") or ""), nm)] += 1
    top20 = [{"rank": i, "field": k[0], "account_id": k[1], "account_nm": k[2], "rows": v}
             for i, (k, v) in enumerate(account_dist.most_common(20), 1)]
    safe_name_candidates = [x for x in top20 if x["field"] == "net_income" and
                            ("지배기업" in x["account_nm"] or "지배주주" in x["account_nm"])]
    out = {"checked_at": datetime.now().isoformat(timespec="seconds"), "read_only": True, "db_writes": 0,
           "input_mismatch_rows": len(mismatches), "field_source_classification": dict(source_counts),
           "field_source_classification_detail": dict(field_counts), "rows": rows_out,
           "account_unavailable_field_counts": dict(candidate_fields),
           "account_candidate_distribution": [{"field": k[0], "account_id": k[1], "account_nm": k[2], "rows": v} for k, v in account_dist.most_common()],
           "account_candidate_distribution_top20": top20,
           "mapping_dry_run": {
               "status": "candidate_only",
               "matched_by_current_mapper": 0,
               "potential_name_candidates": sum(account_dist.values()),
               "safe_owner_name_candidates_in_top20": safe_name_candidates,
               "financial_sector_rule": "영업수익/수익(매출액)은 명시적 total revenue 후보로 검토; 이자수익·금융수익 단독 매핑 금지(구성요소)",
               "rule_changed": False,
           }}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str) + "\n")
    print(json.dumps({"output": str(OUT), "input_mismatch_rows": len(mismatches), "field_source_classification": dict(source_counts), "db_writes": 0}, ensure_ascii=False))

if __name__ == "__main__": main()
