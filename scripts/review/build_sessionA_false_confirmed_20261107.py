#!/usr/bin/env python3
"""Direct raw-DART recheck of the persisted 55 false-confirmed IS/BS cells."""
import gzip, hashlib, json, sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db
import fin_norm
import fin_truth

FIELDS = {"revenue", "operating_profit", "net_income", "total_assets", "total_liabilities", "total_equity"}
IDS = {
    "revenue": {"ifrs-full_Revenue", "ifrs_Revenue"},
    "operating_profit": {"ifrs-full_OperatingIncomeLoss", "ifrs_OperatingIncomeLoss", "dart_OperatingIncomeLoss"},
    "net_income": {"ifrs-full_ProfitLoss", "ifrs_ProfitLoss", "ifrs-full_ProfitLossAttributableToOwnersOfParent"},
    "total_assets": {"ifrs-full_Assets", "ifrs_Assets"},
    "total_liabilities": {"ifrs-full_Liabilities", "ifrs_Liabilities"},
    "total_equity": {"ifrs-full_Equity", "ifrs_Equity"},
}
TOL = 2_000_000.0


def raw_path(code, year, quarter, fs):
    by, bq = fin_norm.dart_key_for_fiscal(str(code), int(year), int(quarter))
    return fin_norm.RAW_DART / str(code) / f"{by}_{bq}_{fs}.json.gz"


def load(path):
    if not path.exists():
        return []
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        value = json.load(fh)
    return value if isinstance(value, list) else value.get("list", [])


def num(value):
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def pick(rows, field):
    hits = [r for r in rows if r.get("account_id") in IDS[field] and r.get("sj_div") in (None, "IS", "CIS")]
    if field == "net_income":
        parent = [r for r in hits if "OwnersOfParent" in str(r.get("account_id", "")) or "지배" in str(r.get("account_nm", ""))]
        if parent:
            return parent[0]
    return hits[0] if hits else None


def evidence(code, year, quarter, fs, field):
    periods = [(year, 0, "annual") if quarter in (0, 4) else (year, quarter, "quarter")]
    if quarter == 4:
        periods.append((year, 3, "q3_cumulative"))
    out = []
    for yy, qq, basis in periods:
        path = raw_path(code, yy, qq, fs)
        rows = load(path)
        hit = pick(rows, field)
        out.append({
            "file": str(path),
            "exists": path.exists(),
            "basis": basis,
            "rcept_no": hit.get("rcept_no") if hit else next((r.get("rcept_no") for r in rows if r.get("rcept_no")), None),
            "account_id": hit.get("account_id") if hit else None,
            "account_nm": hit.get("account_nm") if hit else None,
            "thstrm_amount": num(hit.get("thstrm_amount")) if hit else None,
            "thstrm_add_amount": num(hit.get("thstrm_add_amount")) if hit else None,
            "frmtrm_amount": num(hit.get("frmtrm_amount")) if hit else None,
            "frmtrm_q_amount": num(hit.get("frmtrm_q_amount")) if hit else None,
        })
    return out


def close(a, b):
    return a is not None and b is not None and abs(float(a) - float(b)) <= TOL


def main():
    source = json.loads((ROOT / "research_outputs/false_confirmed_55_20261107.json").read_text())
    conn = connect_primary_db(readonly=True, timeout=900)
    checked, candidates, exceptions = [], [], []
    counts = Counter()
    for cell in source["cells"]:
        code, year, quarter, fs, field = cell["key"]
        raw = evidence(code, year, quarter, fs, field)
        missing = any(not x["exists"] or x["account_id"] is None for x in raw)
        kind = fin_truth.financial_column_kind({"quarter": quarter, "is_annual": quarter in (0, 4)}, field)
        expected = None if missing else fin_truth.expected_financial_fnguide_basis(code, year, quarter, fs, field, kind)
        row = conn.execute(f"SELECT id FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s", (code, year, quarter, fs)).fetchone()
        row_id = int(row[0]) if row else None
        base = {**cell, "row_id": row_id, "kind": kind, "raw_evidence": raw, "policy_expected_krw": expected, "db_basis": "financial_data value", "raw_basis": "DART policy + fin_truth FX conversion"}
        if missing or expected is None:
            base["classification"] = "raw_missing"
        elif close(expected, cell["fnguide_value"]) and not close(expected, cell["db_value"]):
            base["classification"] = "candidate"
            hit = raw[0]
            candidates.append({"row_id": row_id, "table": "financial_data", "field": field, "op": "UPDATE", "before": cell["db_value"], "after": expected, "source": "dart_raw_policy", "as_of": "2026-11-07", "rcept_no": hit["rcept_no"], "account_id": hit["account_id"], "formula": kind})
        elif close(expected, cell["db_value"]) and not close(expected, cell["fnguide_value"]):
            if cell.get("naver_value") is not None and close(cell["naver_value"], cell["fnguide_value"]):
                base["classification"] = "external_agree_against_db"
            else:
                base["classification"] = "D-1_exception"
                base["reason_code"] = "FNGUIDE_ONLY_DIFF"
                base["approved_basis"] = "D-1 조건부 승인(사용자 10-09)"
                base["tolerance"] = {"absolute": TOL}
                exceptions.append(base)
        else:
            base["classification"] = "other"
            base["reason"] = "raw policy value did not uniquely agree with DB or FnGuide"
        counts[base["classification"]] += 1
        checked.append(base)
    conn.close()
    payload = {"artifact": "sessionA_false_confirmed_55_20261107", "read_only": True, "db_writes": 0, "source": source["run_id"], "count_assert": {"expected": 55, "actual": len(checked), "pass": len(checked) == 55}, "classification_counts": dict(counts), "cells": checked, "candidates": candidates, "exceptions": exceptions, "candidate_hash": hashlib.sha256(json.dumps(candidates, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest(), "generated_at": datetime.now(timezone.utc).isoformat()}
    out = ROOT / "research_outputs/sessionA_false_confirmed_55_20261107.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n")
    print(json.dumps({"output": str(out), "classification_counts": dict(counts), "candidate_count": len(candidates), "db_writes": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()
