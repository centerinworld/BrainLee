#!/usr/bin/env python3
"""Read-only B-117 reclassification of the 37 remaining CapEx cells."""
import gzip
import json
import math
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT.parent / "data_raw" / "dart_fnltt"
INPUT = ROOT / "research_outputs" / "sessionA_capex_dbvalue46_reconciliation_20261109.json"
KPI = ROOT / "research_outputs" / "kpi_claude_check_20261110_postexc_baseline_dryrun.json"
OVERWRITE = ROOT / "research_outputs" / "sessionB_capex_q_overwrite37_v2_20261109.json"
OUTPUT = ROOT / "research_outputs" / "sessionB_b117_capex_dbvalue37_reclass_20261110.json"


def n(value):
    if value in (None, "", "-"):
        return None
    try:
        return abs(float(str(value).replace(",", "")))
    except (TypeError, ValueError):
        return None


def read_raw(path):
    if not path.exists():
        return None
    try:
        return json.loads(gzip.decompress(path.read_bytes()))
    except (OSError, ValueError, json.JSONDecodeError):
        return None


def aggregate_rows(rows):
    result = []
    for row in rows or []:
        if row.get("sj_div") != "CF":
            continue
        aid = str(row.get("account_id") or "")
        name = str(row.get("account_nm") or "")
        if "PurchaseOfPropertyPlantAndEquipment" in aid or name in {"유형자산의 취득", "유형자산 취득"}:
            result.append(row)
    return result


def raw_value(path):
    rows = read_raw(path)
    selected = aggregate_rows(rows)
    value = n(selected[0].get("thstrm_amount")) if selected else None
    evidence = [
        {
            "account_id": row.get("account_id"),
            "account_nm": row.get("account_nm"),
            "thstrm_amount": row.get("thstrm_amount"),
            "thstrm_add_amount": row.get("thstrm_add_amount"),
        }
        for row in selected
    ]
    return value, evidence, bool(rows), len(selected) > 0


def paths_for(code, year, quarter, report_type):
    base = RAW / str(code)
    if quarter == 0:
        return [base / f"{year}_0_{report_type}.json.gz"]
    if quarter in (2, 3):
        return [
            base / f"{year}_{quarter}_{report_type}.json.gz",
            base / f"{year}_{quarter - 1}_{report_type}.json.gz",
        ]
    if quarter == 4:
        return [
            base / f"{year}_0_{report_type}.json.gz",
            base / f"{year}_3_{report_type}.json.gz",
        ]
    return [base / f"{year}_1_{report_type}.json.gz"]


def recompute(key):
    code, year, quarter, report_type, _field = key
    paths = paths_for(code, year, quarter, report_type)
    values = []
    evidence = []
    file_rows = []
    for path in paths:
        value, accounts, has_rows, selected = raw_value(path)
        if value is None:
            return None, paths, evidence, "raw_missing_or_aggregate_value_missing", {
                "files": [p.exists() for p in paths],
                "has_json_rows": file_rows,
            }
        values.append(value)
        evidence.append({"path": str(path), "accounts": accounts})
        file_rows.append({"path": str(path), "has_json_rows": has_rows, "aggregate_found": selected})
    if quarter == 0:
        return values[0], paths, evidence, "annual direct aggregate PP&E", {"files": file_rows}
    if quarter == 1:
        return values[0], paths, evidence, "Q1 direct aggregate PP&E", {"files": file_rows}
    if quarter == 2:
        return values[0] - values[1], paths, evidence, "Q2 YTD minus Q1 YTD aggregate PP&E", {"files": file_rows}
    if quarter == 3:
        return values[0] - values[1], paths, evidence, "Q3 YTD minus Q2 YTD aggregate PP&E", {"files": file_rows}
    return values[0] - values[1], paths, evidence, "Q4 D-6 annual minus Q3 YTD aggregate PP&E", {"files": file_rows}


def close(a, b, tol=2_000_000):
    return a is not None and b is not None and abs(a - b) <= tol


def unit_ratio(db, policy):
    if db is None or policy in (None, 0):
        return None
    ratio = abs(db / policy)
    for scale in (1_000, 1_000_000, 1_000_000_000):
        if abs(ratio - scale) <= scale * 0.01:
            return scale
    return None


def main():
    source = json.loads(INPUT.read_text())
    rows = source["rows"]
    assert len(rows) == 37, f"expected 37 input rows, got {len(rows)}"

    overwrite = json.loads(OVERWRITE.read_text()).get("candidates", [])
    overwrite_keys = {(x["stock_code"], x["year"], x["quarter"], x["report_type"]) for x in overwrite}
    overlap = [x["key"] for x in rows if tuple(x["key"][:4]) in overwrite_keys]

    kpi_rows = json.loads(KPI.read_text())["rows"]
    kpi_map = {}
    for row in kpi_rows:
        if row[4] == "capex":
            kpi_map[(row[0], row[1], row[2], row[3])] = row

    output = []
    for original in rows:
        key = tuple(original["key"])
        code, year, quarter, fs, field = key
        kpi = kpi_map.get(key[:4])
        db = kpi[5] if kpi else original.get("db_value")
        fg = kpi[6] if kpi else original.get("fnguide_value")
        policy, paths, evidence, formula, meta = recompute(key)
        foreign = str(code).startswith("9") or str(code) == "008700"
        ratio = unit_ratio(db, policy)
        if foreign:
            classification = "외화(세션 F 담당)"
            reason = "외화 환율 경로가 필요해 본 분류에서 계산하지 않음"
        elif policy is None:
            classification = "원문 없음"
            reason = "필요 원문 파일 또는 합계 계정 값 없음"
        elif ratio is not None:
            classification = "단위 오류 후보"
            reason = f"DB/정책값 비율이 약 {ratio:g}배"
        elif quarter in (2, 3, 4) and policy < 0:
            classification = "SOURCE_INCONSISTENT 후보"
            reason = "누계 차분 또는 Q4 D-6 결과가 음수"
        elif close(policy, fg) and db is not None and not close(policy, db):
            classification = "DB 보정 후보"
            reason = "정책값이 FnGuide 허용오차 이내이고 DB와 불일치"
        elif close(policy, db) and fg is not None and not close(policy, fg):
            classification = "정의 차이 후보"
            reason = "DB가 정책값과 일치하고 FnGuide만 불일치"
        else:
            classification = "원인 조사"
            reason = "정책값·DB·FnGuide가 동일 기준으로 설명되지 않음"
        output.append({
            "key": list(key), "stock_code": code, "year": year, "quarter": quarter,
            "report_type": fs, "field": field, "db_value": db, "policy_value": policy,
            "fnguide_value": fg, "kpi_row_status": kpi[8] if kpi else None,
            "kpi_compared_column": kpi[15] if kpi else None,
            "classification": classification, "reason": reason,
            "raw_paths": [str(p) for p in paths], "raw_exists": [p.exists() for p in paths],
            "account_evidence": evidence, "formula": formula, "metadata": meta,
            "unit_ratio": ratio, "financial_field_unverifiable_checked": False,
            "financial_field_unverifiable_note": "DB 접속 없이 조회하지 않음",
            "overlap_with_overwrite37": tuple(key[:4]) in overwrite_keys,
        })
    counts = dict(Counter(x["classification"] for x in output))
    result = {
        "read_only": True, "db_writes": 0,
        "source_input": str(INPUT), "latest_kpi_source": str(KPI),
        "input_count": len(rows), "overwrite37_overlap_count": len(overlap),
        "overwrite37_overlap_keys": overlap, "classification_counts": counts,
        "sum_assert": sum(counts.values()) == len(output),
        "financial_field_unverifiable_direct_lookup": False,
        "candidate_file_created": False, "approval_requested": False,
        "rows": output,
    }
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"count": len(output), "overlap": len(overlap), "classification_counts": counts, "sum_assert": result["sum_assert"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
