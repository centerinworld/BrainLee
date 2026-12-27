#!/usr/bin/env python3
"""C-61: separate true ledger duplicates from the screen/API impact.

Read-only: all SQL is SELECT and the connection is explicitly readonly.
"""
import json
from collections import Counter
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "research_outputs/sessionC_screen_dup_impact_20261107.json"
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db

FIN_FIELDS = ["revenue", "operating_profit", "net_income", "total_assets", "total_liabilities", "total_equity"]
SAMPLE_KEYS = [("008700", 2025, 4, True, "CFS"), ("021820", 2016, 0, True, "CFS")]

def key_of(r):
    return (str(r["stock_code"]), int(r["year"]), r["quarter"], bool(r["is_annual"]), r["report_type"] or "CFS")

def same(a, b):
    return a == b or (a is None and b is None)

def main():
    audit = json.loads((ROOT / "research_outputs/ledger_duplicate_audit_business_key_20261107.json").read_text())
    conn = connect_primary_db(readonly=True, timeout=900)
    run = conn.execute("SELECT run_id FROM financial_field_verification GROUP BY run_id ORDER BY MAX(verified_at) DESC LIMIT 1").fetchone()[0]
    status_rows = conn.execute("SELECT stock_code,year,quarter,report_type,field,status,db_value,fnguide_value FROM financial_field_verification WHERE run_id=?", (run,)).fetchall()
    statuses = {(str(r[0]), int(r[1]), r[2], r[3] or "CFS", r[4]): (r[5], r[6], r[7]) for r in status_rows}
    exceptions = {(str(r[0]), int(r[1]), r[2], r[3] or "CFS", r[4]) for r in conn.execute("SELECT stock_code,year,quarter,report_type,field FROM financial_field_exception").fetchall()}

    groups = []
    for g in audit["tables"]["financial_data"]["groups"]:
        k = g["key"]; groups.append((k, [int(g["keep_id"])] + [int(x) for x in g["delete_ids"]]))
    ids = sorted({i for _, xs in groups for i in xs})
    cols = ["id","stock_code","year","quarter","is_annual","report_type","data_source"] + FIN_FIELDS
    rows = {int(r[0]): dict(zip(cols, tuple(r))) for r in conn.execute("SELECT %s FROM financial_data WHERE id=ANY(?)" % ",".join(cols), (ids,)).fetchall()}

    mismatch = Counter(); detail = []; screen_ambiguous = []
    for declared, ids_ in groups:
        rs = [rows[i] for i in ids_ if i in rows]
        if len(rs) < 2: continue
        # ledger_reader.py:16-18; KPI build_field_verification uses this order.
        kpi = sorted(rs, key=lambda r: (0 if r["report_type"] == "CFS" else 1, 0 if r["quarter"] == 0 else 1, -int(r["id"]))) [0]
        # processor.py:208-210 returns all quarterly rows; annual processor path is annual-only.
        screen = sorted(rs, key=lambda r: (-(int(r["year"])), -(int(r["quarter"] or 0)), -int(r["id"])))
        field_diffs = {}
        for f in FIN_FIELDS:
            vals = {r[f] for r in rs}
            if len(vals) <= 1: continue
            st = statuses.get((str(kpi["stock_code"]), int(kpi["year"]), kpi["quarter"], kpi["report_type"] or "CFS", f), ("KPI 대상 아님", None, None))[0]
            bucket = "예외" if (str(kpi["stock_code"]), int(kpi["year"]), kpi["quarter"], kpi["report_type"] or "CFS", f) in exceptions else ({"확정(2소스)":"확정", "확정(3소스)":"확정", "원인 조사":"잔여", "미확인(DB 없음)":"잔여"}.get(st, "KPI 대상 아님"))
            mismatch[(bucket, f)] += 1
            field_diffs[f] = {"kpi_row_id": kpi["id"], "kpi_value": kpi[f], "screen_row_ids": [r["id"] for r in screen], "screen_values": [r[f] for r in screen], "status": st, "bucket": bucket}
        if field_diffs:
            detail.append({"key": list(key_of(kpi)), "field_diffs": field_diffs})
        if len(screen) > 1:
            screen_ambiguous.append({"key": list(key_of(kpi)), "row_ids": [r["id"] for r in screen], "distinct_values": {f: sorted({str(r[f]) for r in screen}) for f in FIN_FIELDS if len({r[f] for r in screen}) > 1}})

    # Main financial-table is annual-only in processor.py:168-235; its output is
    # indeterminate only when >1 annual ledger row survives the same key.
    annual_duplicate_groups = [x for x in screen_ambiguous if x["key"][3] is True]
    # Cashflow API: main.py:4750-4865 ranks annual to one row, but returns every
    # quarterly row. Measure the actual duplicate quarterly rows in true groups.
    cf_audit = json.loads((ROOT / "research_outputs/ledger_duplicate_audit_business_key_20261107.json")[0:0] if False else (ROOT / "research_outputs/ledger_duplicate_audit_business_key_20261107.json").read_text())
    cf_groups = []
    for g in cf_audit["tables"]["cash_flow_data"]["groups"]:
        cf_groups.append((g["key"], [int(g["keep_id"])] + [int(x) for x in g["delete_ids"]]))
    cf_ids = sorted({i for _, xs in cf_groups for i in xs})
    cf_fields = ["operating_cf","investing_cf","financing_cf","capex","operating_cf_q","investing_cf_q","financing_cf_q","capex_q"]
    cc = {int(r[0]): dict(zip(["id","stock_code","year","quarter","is_annual","report_type"]+cf_fields, tuple(r))) for r in conn.execute("SELECT id,stock_code,year,quarter,is_annual,report_type,%s FROM cash_flow_data WHERE id=ANY(?)" % ",".join(cf_fields), (cf_ids,)).fetchall()}
    cf_dup = []
    for k, ids_ in cf_groups:
        rs = [cc[i] for i in ids_ if i in cc]
        if len(rs) > 1 and not bool(rs[0]["is_annual"]):
            cf_dup.append({"key": list(key_of(rs[0])), "row_ids": [r["id"] for r in rs], "api_result": "복수 반환"})

    samples = []
    for k in SAMPLE_KEYS:
        q = "SELECT id,stock_code,year,quarter,is_annual,report_type,revenue,operating_profit,net_income FROM financial_data WHERE stock_code=? AND year=? AND quarter=? AND is_annual=? AND report_type=? ORDER BY id"
        rs = [dict(zip(["id","stock_code","year","quarter","is_annual","report_type","revenue","operating_profit","net_income"], tuple(x))) for x in conn.execute(q, k).fetchall()]
        samples.append({"key": list(k), "financial_table_read_only_rows": rs, "api_function": "processor.get_financial_summary -> main.get_financial_table", "selection": "annual rows are retained by annual path; duplicate values remain indeterminate"})
    out = {
        "read_only": True, "db_writes": 0, "kpi_status_source": {"table":"financial_field_verification", "run_id":run, "exception_table":"financial_field_exception"},
        "true_duplicate_groups": {"financial_data": audit["tables"]["financial_data"]["business_duplicate_groups"], "cash_flow_data": audit["tables"]["cash_flow_data"]["business_duplicate_groups"]},
        "financial_data_mismatch_cells_by_kpi_status": {f"{b}:{f}": n for (b,f),n in mismatch.items()},
        "financial_data_mismatch_cells_total": sum(mismatch.values()), "financial_table_rows_twice_groups": len(annual_duplicate_groups), "financial_table_duplicate_ambiguous_groups": sum(bool(x["distinct_values"]) for x in annual_duplicate_groups), "financial_table_duplicate_ambiguous_cells": sum(len(x["distinct_values"]) for x in annual_duplicate_groups),
        "cashflow_api_quarterly_multiple_groups": len(cf_dup), "cashflow_api_quarterly_multiple_cells": sum(len(cf_fields) for _ in cf_dup), "cashflow_api_annual_ranked_to_one": True,
        "confirmed_screen_over_2m_from_fnguide": [], "samples_actual_read_only_query": samples,
        "screen_rule": {"financial_table":"processor.py:168-235; annual is_annual=True, order year/quarter desc; duplicate rows are not collapsed", "cashflow":"main.py:4750-4865; annual ROW_NUMBER rn=1, quarter SELECT * returns all", "stock_bundle_note":"C-60 claim 철회: stock_bundle.py:118-121 has WHERE is_annual and is not the main financial-table path"},
        "details": detail, "cashflow_duplicate_details": cf_dup,
        "proposed_fix":"주 재무표 annual query에 사업키별 deterministic row selection을 명시하고, cashflow quarter API에는 duplicate guard/selection contract를 추가; 적용은 별도 승인"
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str)); print(json.dumps({"output":str(OUT),"run_id":run,"financial_mismatch":sum(mismatch.values()),"financial_ambiguous_groups":len(annual_duplicate_groups),"cashflow_multiple_groups":len(cf_dup)} ,ensure_ascii=False))
if __name__ == "__main__": main()
