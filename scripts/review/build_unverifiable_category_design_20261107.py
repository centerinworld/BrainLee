#!/usr/bin/env python3
"""Build the read-only design/dry-run for the unverifiable KPI category.

This script reads existing research artifacts only.  It never connects to the
database and never registers an exception or unverifiable row.
"""
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "research_outputs" / "unverifiable_category_design_20261107.json"
KPI = ROOT / "research_outputs" / "da_kpi_split_fixed_preview_20261106_baseline_dryrun.json"
BASELINE = ROOT / "research_outputs" / "baseline_keys_B20261009.csv"
DART = ROOT / "research_outputs" / "session1_1_35_20261107.json"
FX = ROOT / "research_outputs" / "sessionC_foreign_fx_v3_20261106.json"
B36 = ROOT / "research_outputs" / "sessionB_capex_v36_20261107.json"
B39 = ROOT / "research_outputs" / "sessionB_capex_v39_20261107.json"


def _key(row):
    return tuple(row[:5])


def main():
    dart = json.loads(DART.read_text())
    fx = json.loads(FX.read_text())
    kpi = json.loads(KPI.read_text())
    dart_rows = dart["dart_013_exception_dry_run"]["rows"]
    dart_candidates = []
    for row in dart_rows:
        if row.get("verdict") != "candidate":
            continue
        code, year, quarter, fs = row["key"]
        dart_candidates.append({
            "key": [code, year, quarter, fs, "*"],
            "reason_code": "UNVERIFIABLE_DART_013",
            "evidence": {
                "queried_at": "2026-11-07T01:30:00+09:00",
                "endpoint": "https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json",
                "response_code": "013",
                "other_report_type_absent": True,
                "source_run": "dart_priority_fetch_20261107",
            },
            "source": "session1_1_35_20261107.json",
        })
    fx_candidates = []
    for row in fx["rows"]:
        if row.get("classification") != "unit_unverified":
            continue
        raw = row.get("raw") or {}
        fx_candidates.append({
            "key": [row["stock_code"], row["year"], row["quarter"], row["report_type"], row["field"]],
            "reason_code": "UNVERIFIABLE_FOREIGN_UNIT",
            "evidence": {
                "raw_path": raw["path"],
                "rcept_no": raw["rcept_no"],
                "currency": raw["currency"],
                "unit": raw["unit"],
                "raw_value": raw["raw_value"],
            },
            "source": "sessionC_foreign_fx_v3_20261106.json",
        })
    b36 = json.loads(B36.read_text())
    b39 = json.loads(B39.read_text())
    account_source_count = int(b36["stage_counts"].get("account_in_other_statement", 0))
    account_source_count_v39 = int(b39["account_in_other_statement_155"].get("combined_count", 0)) + int(b39["account_in_other_statement_155"].get("other_count", 0))

    candidates = dart_candidates + fx_candidates
    evidence_nulls = sum(
        1 for c in candidates for value in c["evidence"].values() if value in (None, "", [])
    )
    assert evidence_nulls == 0

    rows = kpi.get("rows", [])
    candidate_keys = {_key(c["key"]) for c in candidates if c["key"][4] != "*"}
    area_fields = {
        "손익·재무상태": {"revenue", "operating_profit", "net_income", "total_assets", "total_liabilities", "total_equity"},
        "현금흐름": {"operating_cf", "investing_cf", "financing_cf"},
        "CapEx": {"capex"},
    }
    projected = {}
    for area, fields in area_fields.items():
        scoped = [r for r in rows if r[4] in fields]
        excluded = [r for r in scoped if _key(r) in candidate_keys]
        source_summary = kpi.get("scope_summaries", {}).get("일반·고정분모", {}).get(area, {})
        confirmed = int(source_summary.get("confirmed", sum(str(r[8]).startswith("확정") for r in scoped)))
        source_remaining = int(source_summary.get("actual_remaining", 0))
        projected[area] = {
            "source_cells": int(source_summary.get("total_cells", len(scoped))),
            "confirmed_source": confirmed,
            "unverifiable_excluded": len(excluded),
            "projected_denominator": int(source_summary.get("total_cells", len(scoped))) - len(excluded),
            "projected_confirm_rate_pct": round(100 * confirmed / (int(source_summary.get("total_cells", len(scoped))) - len(excluded)), 6) if int(source_summary.get("total_cells", len(scoped))) > len(excluded) else None,
            "source_actual_remaining": source_remaining,
            "projected_actual_remaining": max(0, source_remaining - len(excluded)),
            "actual_remaining_requires_live_exception_read": True,
        }

    out = {
        "run_id": "unverifiable_category_design_20261107",
        "read_only": True,
        "db_writes": 0,
        "decision": "구조적으로 검증 출처가 없는 칸은 독립 KPI 분모에서 제외하고 별도 Open Item으로 보고",
        "reason_codes": [
            "UNVERIFIABLE_DART_013",
            "UNVERIFIABLE_FOREIGN_UNIT",
            "UNVERIFIABLE_ACCOUNT_NOT_DISCLOSED",
        ],
        "ddl_plan": {
            "table": "financial_field_unverifiable",
            "sql": "CREATE TABLE financial_field_unverifiable (stock_code TEXT, year INT, quarter INT, report_type TEXT, field TEXT, reason_code TEXT, evidence JSONB NOT NULL, registered_run_id TEXT NOT NULL, approval_ref TEXT, recheck_after DATE, PRIMARY KEY (stock_code,year,quarter,report_type,field))",
            "apply": False,
        },
        "kpi_metric_storage_plan": {
            "table": "data_quality_metrics_daily",
            "column": "unverifiable_cells INT NOT NULL DEFAULT 0",
            "sql": "ALTER TABLE data_quality_metrics_daily ADD COLUMN unverifiable_cells INT NOT NULL DEFAULT 0",
            "apply": False,
            "compatibility": "측정 코드는 컬럼이 없으면 0으로 읽고, 존재할 때만 기록한다.",
        },
        "candidate_dry_run": {
            "DART_013_observed_today": 27,
            "UNVERIFIABLE_DART_013_eligible_with_complete_evidence": len(dart_candidates),
            "UNVERIFIABLE_FOREIGN_UNIT": len(fx_candidates),
            "UNVERIFIABLE_ACCOUNT_NOT_DISCLOSED": 0,
            "account_not_disclosed_source_counts": {"B36": account_source_count, "B39": account_source_count_v39},
            "account_not_disclosed_deferred_reason": "현재 산출물에 원문 계정 목록 필드가 없어 증거 계약을 충족하지 못함; 추정 등록 금지",
            "report_level_candidate_count": len(dart_candidates),
            "materialized_cell_candidate_count": len(fx_candidates),
            "registration_key_grain_ready_count": len(fx_candidates),
            "evidence_null_field_count": evidence_nulls,
            "registration": False,
        },
        "kpi_dry_run": {
            "source_run": kpi.get("run_id"),
            "scope": "일반·고정분모",
            "projected_by_area": projected,
            "note": "기존 read-only snapshot에서 후보 키를 제외한 분모 미리보기. financial_field_exception 실시간 조인과 실제 잔여는 운영 DB SELECT가 가능할 때 재산출한다.",
        },
        "candidates": candidates,
        "open_item": {
            "status": "OPEN",
            "resolution_policy": "검증 불가를 해결 또는 설명된 예외로 세지 않음",
            "recheck": "DART 재조회·해외 원문 단위 확정·원문 계정 목록 보강 시 재판정",
        },
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(OUT), "candidates": len(candidates), "evidence_nulls": evidence_nulls, "db_writes": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()
