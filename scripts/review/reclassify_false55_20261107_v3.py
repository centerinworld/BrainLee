#!/usr/bin/env python3
"""Recheck false-confirmed cells through the production fin_truth path."""
import gzip, hashlib, inspect, json
from collections import Counter
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db
import fin_norm, fin_truth

SRC = ROOT / "research_outputs/false_confirmed_55_20261107.json"
OUT = ROOT / "research_outputs/sessionA_false55_reclass_20261107_v5.json"
TOL = 2_000_000.0


def load(path):
    if not path.exists():
        return []
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        value = json.load(fh)
    return value if isinstance(value, list) else value.get("list", [])


def raw_path(code, year, quarter, fs):
    by, bq = fin_norm.dart_key_for_fiscal(str(code), int(year), int(quarter))
    return fin_norm.RAW_DART / str(code) / f"{by}_{bq}_{fs}.json.gz"


def raw_hit(code, year, quarter, fs, field):
    # Q4 is a derived cell; its source file is the annual filing plus the Q3
    # cumulative filing, never a literal ``*_4_*.json.gz`` file.
    source_quarter = 0 if quarter == 4 else quarter
    path = raw_path(code, year, source_quarter, fs)
    rows = load(path)
    ids = {"revenue": {"ifrs-full_Revenue", "ifrs_Revenue"}, "operating_profit": {"ifrs-full_OperatingIncomeLoss", "ifrs_OperatingIncomeLoss", "dart_OperatingIncomeLoss"}, "net_income": {"ifrs-full_ProfitLoss", "ifrs_ProfitLoss", "ifrs-full_ProfitLossAttributableToOwnersOfParent"}, "total_assets": {"ifrs-full_Assets", "ifrs_Assets"}, "total_liabilities": {"ifrs-full_Liabilities", "ifrs_Liabilities"}, "total_equity": {"ifrs-full_Equity", "ifrs_Equity"}}[field]
    hits = [r for r in rows if r.get("account_id") in ids]
    if field == "net_income":
        parent = [r for r in hits if "OwnersOfParent" in str(r.get("account_id", "")) or "지배" in str(r.get("account_nm", ""))]
        if parent:
            hits = parent
    h = hits[0] if hits else None
    return {"file": str(path), "currency": h.get("currency") if h else None, "rcept_no": h.get("rcept_no") if h else next((r.get("rcept_no") for r in rows if r.get("rcept_no")), None), "account_id": h.get("account_id") if h else None, "account_nm": h.get("account_nm") if h else None, "amounts": {k: h.get(k) for k in ("thstrm_amount", "thstrm_add_amount", "frmtrm_amount", "frmtrm_q_amount")} if h else {}}


def close(a, b):
    return a is not None and b is not None and abs(float(a) - float(b)) <= TOL


def fx_info(code, year, quarter, fs, field, kind, expected):
    ccy = fin_truth.source_currency(code, year, 0 if kind in ("is_annual", "bs_annual", "is_derived_q4") else quarter, fs)
    info = {"currency": ccy, "source": "fin_truth._fx_rates()", "function": "fin_truth.expected_financial_fnguide_basis", "function_lines": "fin_truth.py:430-460; expected_financial_krw:362-395", "period_basis": "average" if kind.startswith("is_") else "period_end"}
    if ccy and ccy != "KRW":
        key = "JPY100" if ccy == "JPY" else ccy
        series = fin_truth._fx_rates().get(key)
        info["rate_table_key"] = key
        info["rate_table_points"] = int(len(series)) if series is not None else 0
        info["independent_table_available"] = series is not None and len(series) > 0
    else:
        info["rate_table_key"] = "KRW"
        info["independent_table_available"] = True
    if quarter == 4 and field in {"revenue", "operating_profit", "net_income"}:
        annual = fin_truth.expected_financial_fnguide_basis(code, year, 0, fs, field, "is_annual")
        q3 = fin_truth.expected_financial_fnguide_basis(code, year, 3, fs, field, "is_quarter")
        info.update({"annual_krw": annual, "q3_3m_krw": q3, "formula": "production expected_financial_fnguide_basis(is_derived_q4): annual - Q3 cumulative; direct function result retained", "q4_operating_result": expected})
    elif kind == "is_derived_q4":
        info["formula"] = "production D-6 path"
    else:
        info["formula"] = "production expected_financial_fnguide_basis -> expected_financial_krw"
    return info


def main():
    source = json.loads(SRC.read_text())
    conn = connect_primary_db(readonly=True, timeout=900)
    result = []
    for c in source["cells"]:
        code, year, quarter, fs, field = c["key"]
        # quarter=4 is a derived Q4 row, not an annual row.  Only q0 maps to
        # the annual source kind.
        kind = fin_truth.financial_column_kind({"quarter": quarter, "is_annual": quarter == 0}, field)
        expected = fin_truth.expected_financial_fnguide_basis(code, year, quarter, fs, field, kind)
        ev = [raw_hit(code, year, quarter, fs, field)]
        if quarter == 4:
            ev.append(raw_hit(code, year, 3, fs, field))
        db_quarter = 4 if quarter == 0 else quarter
        row = conn.execute("SELECT id FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND is_annual=%s ORDER BY id DESC LIMIT 1", (code, year, db_quarter, fs, quarter == 0)).fetchone()
        base = {"key": c["key"], "row_id": int(row[0]) if row else None, "db_value": c["db_value"], "fnguide_value": c["fnguide_value"], "naver_value": c["naver_value"], "kind": kind, "raw_evidence": ev, "operating_policy_value": expected, "fx": fx_info(code, year, quarter, fs, field, kind, expected), "db_basis": "financial_data stored KRW", "raw_basis": "DART raw evidence above"}
        if quarter == 4 and field in {"revenue", "operating_profit", "net_income"}:
            base["storage_route"] = {"file": "q4_d6_writer.py", "lines": "9-34", "calculation": "annual KRW expected - Q3 cumulative KRW expected", "writer_call": "expected_financial_fnguide_basis(..., kind=is_derived_q4)"}
        elif quarter == 0:
            base["storage_route"] = {"file": "scripts/ops/legacy_dart_recollect.py", "lines": "612-618, 624-625", "calculation": "annual policy source through fin_truth; annual row storage"}
        else:
            base["storage_route"] = {"file": "collectors/fnguide_financial_collector.py", "lines": "456-469", "calculation": "reported-period raw value through fin_truth FX path"}
        if expected is None or any(x["account_id"] is None for x in ev):
            base["classification"] = "정책 불명확"
            base["question"] = "운영 함수가 None을 반환하거나 정책 계정을 선택하지 못함"
        elif close(c["db_value"], expected) and not close(c["fnguide_value"], expected):
            base["classification"] = "FX_BASIS" if fin_truth.source_currency(code, year, 0 if kind in ("is_annual", "is_derived_q4") else quarter, fs) != "KRW" else "정책 불명확"
        elif not close(c["db_value"], expected):
            guard_reasons = []
            if quarter == 4 and base["fx"].get("annual_krw") is not None and abs(float(expected) - float(base["fx"]["annual_krw"])) <= 1.0:
                guard_reasons.append("Q4_EQUALS_ANNUAL")
            before_distance = abs(float(c["db_value"]) - float(c["fnguide_value"])) if c.get("fnguide_value") is not None else None
            after_distance = abs(float(expected) - float(c["fnguide_value"])) if c.get("fnguide_value") is not None else None
            if before_distance is not None and after_distance > before_distance:
                guard_reasons.append("FARTHER_FROM_FNGUIDE")
            if c.get("db_value") not in (None, 0) and not (0.5 <= abs(float(expected) / float(c["db_value"])) <= 2.0):
                guard_reasons.append("SCALE_OUTLIER")
            if guard_reasons:
                base["classification"] = "운영경로불일치_불변식위반"
                base["question"] = ";".join(guard_reasons)
                base["reproduction_failure_stage"] = "stored DB value differs from production fin_truth result; guard rejected proposed replacement"
            else:
                base["classification"] = "수정 후보"
                base["candidate"] = {"row_id": base["row_id"], "stock_code": code, "year": year, "quarter": quarter, "report_type": fs, "table": "financial_data", "field": field, "op": "UPDATE", "before": c["db_value"], "after": expected, "source": "dart_raw; fin_truth_production_path", "as_of": "2026-11-07", "rcept_no": ev[0]["rcept_no"], "account_id": ev[0]["account_id"], "formula": base["fx"]["formula"]}
        else:
            base["classification"] = "정책 불명확"
            base["question"] = "DB와 운영 정책값은 일치하나 외부값과의 차이 원인을 운영 경로만으로 확정할 수 없음"
        result.append(base)
    conn.close()
    candidates = [x["candidate"] for x in result if x.get("candidate")]
    counts = Counter(x["classification"] for x in result)
    assert len(result) == 55 and sum(counts.values()) == 55
    assert all(x["raw_evidence"][0]["rcept_no"] not in (None, "UNKNOWN") for x in result)
    assert all(x["raw_evidence"][0]["account_id"] not in (None, "UNKNOWN") for x in result)
    ch = hashlib.sha256(json.dumps(candidates, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
    payload = {"artifact": "sessionA_false55_reclass_20261107_v3", "read_only": True, "db_writes": 0, "source_run": source["run_id"], "function_path": {"production": "fin_truth.expected_financial_fnguide_basis", "locations": "fin_truth.py:430-460; expected_financial_krw:362-395"}, "count_assert": {"expected": 55, "actual": len(result), "pass": True}, "classification_counts": dict(counts), "cells": result, "candidates": candidates, "candidate_hash": ch, "summary": {"candidate_hash": ch, "candidate_cells": len(candidates)}, "candidate_dry_run": {"executed": False, "reason": "run apply_cell_fixes.py separately with this candidate list"}, "fx_basis_for_session1": [x for x in result if x["classification"] == "FX_BASIS"]}
    payload["artifact"] = "sessionA_false55_reclass_20261107_v5"
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n")
    print(json.dumps({"output": str(OUT), "classification_counts": dict(counts), "candidate_count": len(candidates), "candidate_hash": ch, "db_writes": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()
