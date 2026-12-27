#!/usr/bin/env python3
"""Read-only audit of FnGuide snapshot/raw period-mapping conflicts."""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db
import fin_norm
import fin_truth
from scripts.review.build_field_verification_20261003 import (
    KPI_AREAS,
    snapshot_conflicts_with_raw,
)

OUT = ROOT / "research_outputs/fnguide_snapshot_conflict_audit_20261106.json"
IS_FIELDS = set(KPI_AREAS["손익·재무상태"])
CF_FIELDS = {"operating_cf", "investing_cf", "financing_cf", "capex", "depreciation"}
SNAP_FIELDS = ["revenue", "operating_profit", "net_income", "total_assets", "total_liabilities",
               "total_equity", "operating_cf", "investing_cf", "financing_cf", "capex"]


def close(a, b):
    return a is not None and b is not None and abs(float(a) - float(b)) <= max(2_000_000, abs(float(b)) * 0.005)


def dart_path(code, year, quarter, report_type):
    by, bq = fin_norm.dart_key_for_fiscal(str(code), int(year), int(quarter))
    return str(ROOT.parent / "data_raw" / "dart_fnltt" / str(code) / f"{by}_{bq}_{report_type}.json.gz")


def main():
    conn = connect_primary_db(readonly=True, timeout=900)
    try:
        raw_history = {
            tuple(r[:5]): r[5]
            for r in conn.execute("""SELECT DISTINCT ON (stock_code,year,quarter,report_type,field)
                stock_code,year,quarter,report_type,field,fnguide_value
                FROM financial_field_verification_history
                WHERE fnguide_source='fnguide_wcomp_raw' AND fnguide_value IS NOT NULL
                ORDER BY stock_code,year,quarter,report_type,field,verified_at DESC,run_id DESC""").fetchall()
        }
        snapshots = conn.execute("""SELECT DISTINCT ON (stock_code,year,quarter,report_type)
                stock_code,year,quarter,report_type,fetched_at,revenue,operating_profit,net_income,
                total_assets,total_liabilities,total_equity,operating_cf,investing_cf,financing_cf,capex
                FROM financial_source_snapshot
                WHERE data_source='fnguide' AND source_url LIKE 'https://wcomp.fnguide.com/%'
                ORDER BY stock_code,year,quarter,report_type,fetched_at DESC""").fetchall()
        verification = {
            tuple(r[:5]): r[5]
            for r in conn.execute("SELECT stock_code,year,quarter,report_type,field,status FROM financial_field_verification").fetchall()
        }
        exceptions = {
            tuple(r[:5]): r[5]
            for r in conn.execute("SELECT stock_code,year,quarter,report_type,field,reason_code FROM financial_field_exception").fetchall()
        }
        prior_runs = conn.execute("SELECT run_id,max(verified_at) FROM financial_field_verification_history GROUP BY run_id ORDER BY max(verified_at) DESC LIMIT 2").fetchall()
        previous = {}
        if len(prior_runs) > 1:
            previous = {tuple(r[:5]): r[5] for r in conn.execute(
                "SELECT stock_code,year,quarter,report_type,field,status FROM financial_field_verification_history WHERE run_id=?",
                (prior_runs[1][0],)).fetchall()}
        logs = conn.execute("SELECT id,run_id,source,scope,old_value_summary,new_value_summary FROM data_fix_log ORDER BY id").fetchall()
        financial = {}
        for r in conn.execute("""SELECT stock_code,year,quarter,report_type,revenue,operating_profit,net_income,
                total_assets,total_liabilities,total_equity,data_source FROM financial_data ORDER BY id DESC""").fetchall():
            financial.setdefault(tuple(r[:4]), r)
        cash = {}
        for r in conn.execute("""SELECT stock_code,year,quarter,report_type,operating_cf,operating_cf_q,
                investing_cf,investing_cf_q,financing_cf,financing_cf_q,capex,capex_q,depreciation,depreciation_q,data_source
                FROM cash_flow_data ORDER BY id DESC""").fetchall():
            cash.setdefault(tuple(r[:4]), r)
    finally:
        conn.close()

    conflicts = []
    for row in snapshots:
        code, year, quarter, fs, fetched = tuple(row[:5])
        q = int(quarter or 0)
        for field, snapshot_value in zip(SNAP_FIELDS, row[5:]):
            if snapshot_value is None:
                continue
            key = (code, int(year), q, fs, field)
            raw_value = raw_history.get(key)
            if not snapshot_conflicts_with_raw(snapshot_value, raw_value):
                continue
            if field in IS_FIELDS:
                dbrow = financial.get((code, int(year), q, fs))
                idx = {f: i for i, f in enumerate(("revenue", "operating_profit", "net_income", "total_assets", "total_liabilities", "total_equity"))}.get(field)
                db_value = dbrow[4 + idx] if dbrow and idx is not None else None
                db_source = dbrow[-1] if dbrow else None
            else:
                dbrow = cash.get((code, int(year), q, fs))
                base_idx = {"operating_cf": 4, "investing_cf": 6, "financing_cf": 8, "capex": 10, "depreciation": 12}.get(field)
                db_value = dbrow[base_idx + (1 if q not in (0, 4) else 0)] if dbrow and base_idx is not None else None
                db_source = dbrow[-1] if dbrow else None
            try:
                dart_value = fin_truth.expected_financial_fnguide_basis(str(code), int(year), q, str(fs), field)
            except Exception:
                dart_value = None
            status = verification.get(key)
            if status and status.startswith("확정") and close(db_value, snapshot_value) and not close(db_value, raw_value) and not close(db_value, dart_value):
                classification = "false_confirmed_risk"
            elif status and status.startswith("확정") and close(db_value, raw_value) and close(db_value, dart_value):
                classification = "confirmed_ok"
            elif not status or not status.startswith("확정"):
                classification = "unresolved_already"
            else:
                classification = "other"
            log_matches = []
            needle = str(code)
            for log in logs:
                text = " ".join(str(x or "") for x in log[2:])
                if needle in text and field in text:
                    log_matches.append({"id": int(log[0]), "run_id": log[1], "source": log[2]})
            previous_status = previous.get(key)
            conflicts.append({
                "stock_code": str(code), "year": int(year), "quarter": q, "report_type": fs, "field": field,
                "db_value": db_value, "db_data_source": db_source, "snapshot_value": snapshot_value,
                "raw_value": raw_value, "dart_policy_value": dart_value, "dart_raw_path": dart_path(code, year, q, fs),
                "kpi_status": status, "previous_kpi_status": previous_status,
                "classification": classification, "data_fix_log_matches": log_matches,
                "correction_candidate": ({"after": dart_value if dart_value is not None else raw_value,
                                            "source": "dart_policy" if dart_value is not None else "fnguide_wcomp_raw",
                                            "evidence": dart_path(code, year, q, fs)}
                                           if classification == "false_confirmed_risk" else None),
            })

    false = [x for x in conflicts if x["classification"] == "false_confirmed_risk"]
    status_changed = [x for x in conflicts if x["kpi_status"] != x["previous_kpi_status"] and x["previous_kpi_status"] is not None]
    area_counts = {"손익·재무상태": 0, "현금흐름": 0, "CapEx": 0, "D&A(분리·Open Item)": 0}
    for x in false:
        if x["field"] in IS_FIELDS: area_counts["손익·재무상태"] += 1
        elif x["field"] == "capex": area_counts["CapEx"] += 1
        elif x["field"] in CF_FIELDS: area_counts["현금흐름"] += 1
        else: area_counts["D&A(분리·Open Item)"] += 1
    impact = {}
    for area, fields in {"손익·재무상태": IS_FIELDS, "현금흐름": {"operating_cf", "investing_cf", "financing_cf"}, "CapEx": {"capex"}}.items():
        scoped = [x for x in conflicts if x["field"] in fields and x["kpi_status"] and x["kpi_status"] != "해당 없음"]
        total = len(scoped)
        confirmed = sum(x["kpi_status"].startswith("확정") for x in scoped)
        explained = sum(exceptions.get((x["stock_code"],x["year"],x["quarter"],x["report_type"],x["field"])) not in (None,"NOT_APPLICABLE") for x in scoped if not x["kpi_status"].startswith("확정"))
        risk = sum(x["classification"] == "false_confirmed_risk" for x in scoped)
        impact[area] = {"conflict_scope_cells": total, "current_confirmed": confirmed, "false_confirmed_risk": risk,
                        "current_resolution_rate": round(100*(confirmed+explained)/total,6) if total else None,
                        "after_removing_false_confirmed_rate": round(100*(confirmed-risk+explained)/total,6) if total else None}
    out = {"run_id":"fnguide_snapshot_conflict_audit_20261106", "read_only":True, "db_writes":0,
           "method":"snapshot_conflicts_with_raw()", "conflict_count":len(conflicts),
           "classification_counts":dict(Counter(x["classification"] for x in conflicts)),
           "false_confirmed_risk":{"count":len(false),"by_area":area_counts,"sample":false[:10],"impact":impact},
           "kpi_status_changed":{"count":len(status_changed),"sample":status_changed[:10]},
           "kpi_source_check":{"uses_snapshot_as_fallback":True,"raw_priority_lines":[288,316],
                                "snapshot_conflict_guard_lines":[298,326],"snapshot_assignment_lines":[300,328],
                                "finding":"raw가 있으면 snapshot을 건너뛰고, raw가 없을 때만 snapshot fallback을 사용하며 과거 raw 충돌값은 guard에서 제외된다.",
                                "unapplied_diff_proposal":"합의 후 snapshot fallback 자체를 금지하려면 ext[k]가 비어 있을 때 snapshot을 추가하지 않고 원인 조사로 남긴다.",
                                "test":"tests/test_fnguide_snapshot_period_guard_20261106.py"},
           "previous_history_run":prior_runs[1][0] if len(prior_runs)>1 else None,
           "reprocess_plan":{"apply":False,"steps":["DART 정책값과 원문 파일을 칸별 독립 재검증","false_confirmed_risk만 정정 후보 검토","합의·승인 후 별도 적용기 실행"]},
           "rows":conflicts}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=1,default=str)+"\n")
    print(json.dumps({"output":str(OUT),"conflict_count":len(conflicts),"classification_counts":out["classification_counts"],"false_confirmed":len(false),"area_counts":area_counts,"status_changed":len(status_changed),"db_writes":0},ensure_ascii=False))


if __name__ == "__main__":
    main()
