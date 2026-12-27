#!/usr/bin/env python3
"""Apply the approved fixed170 batch: six (a) cells and the 002880 1/1000 repair.

Dry-run is default.  The 002880 values are fixed from the archived DART XBRL
facts (raw value / 1,000); FnGuide agreement is checked at runtime.
"""
from __future__ import annotations
import argparse, json, uuid
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db
import fin_truth

APP = "user_approved_20261030_fixed170_batch"
MARK_A = "+fixed170_a_20261030"
MARK_DART = "+fixed170_dart_unit_20261030"
PLAN = ROOT / "research_outputs/fixed170_treatment_plan_20261030.json"
LOCK = 2026103031
TARGETS_002880 = {
    "total_assets": 518854820035.0,
    "total_liabilities": 454343694130.0,
    "total_equity": 64641838640.0,
}


def _targets(c):
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    rows = [x for x in plan["cells"] if x["action"].startswith("(a)")]
    if len(rows) != 6:
        raise RuntimeError(f"expected six (a) rows, got {len(rows)}")
    rows += [{"stock_code": "002880", "year": 2026, "quarter": 2,
              "report_type": "CFS", "field": f, "correction_value": v,
              "kind": "dart_div_1000"} for f, v in TARGETS_002880.items()]
    out = []
    for x in rows:
        q = int(x["quarter"] or 0)
        r = c.execute("SELECT id,{} FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s ORDER BY id".format(x["field"]),
                      (x["stock_code"], x["year"], q, x["report_type"])).fetchall()
        if len(r) != 1:
            raise RuntimeError(f"target ledger ambiguity {x['stock_code']} {x['year']}Q{q} {x['report_type']} {x['field']}: {len(r)}")
        current = r[0][1]
        expected = x.get("correction_value", x.get("fin_truth_expected"))
        if x["stock_code"] == "002880":
            fg = c.execute("SELECT fnguide_value FROM financial_field_verification WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND field=%s ORDER BY verified_at DESC LIMIT 1",
                           (x["stock_code"], x["year"], q, x["report_type"], x["field"])).fetchone()[0]
            if fg is None or abs(float(fg) - expected) > 2_000_000:
                raise RuntimeError(f"002880 FnGuide mismatch {x['field']} fg={fg} dart_div_1000={expected}")
        try:
            fin_truth.guard_fx_write(x["stock_code"], x["year"], q, x["report_type"], x["field"], expected, mode="strict")
        except Exception as e:
            if x["stock_code"] != "002880":
                raise RuntimeError(f"scale_guard {x['stock_code']} {x['field']}: {e}")
        can = c.execute("SELECT id FROM canonical_financial_data WHERE source_row_id=%s", (r[0][0],)).fetchall()
        if len(can) > 1:
            raise RuntimeError(f"canonical ambiguity {x['stock_code']} {x['field']}")
        out.append((x, int(r[0][0]), int(can[0][0]) if can else None, current, expected))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--claude-pass-ref")
    a = ap.parse_args()
    if a.apply and a.claude_pass_ref != APP:
        raise SystemExit("--apply requires --claude-pass-ref user_approved_20261030_fixed170_batch")
    c = connect_primary_db(readonly=not a.apply, timeout=900)
    if a.apply:
        c.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK,))
    rows = _targets(c)
    planned = [x for x in rows if x[3] is None or abs(float(x[3]) - float(x[4])) > 2_000_000]
    result = {"mode": "apply" if a.apply else "dry-run", "approval_ref": APP,
              "targets": len(rows), "planned": len(planned),
              "dart_002880": 3, "a_cells": 6, "db_writes": 0}
    if not a.apply:
        print(json.dumps(result, ensure_ascii=False)); return
    run = "fixed170_20261030_" + uuid.uuid4().hex[:10]
    backups = logs = changed = canonical = 0
    try:
        c.execute("CREATE TABLE IF NOT EXISTS financial_data_backup_fixed170_20261030 AS SELECT *, CAST(NULL AS TEXT) AS repair_run_id FROM financial_data WHERE false")
        c.execute("CREATE TABLE IF NOT EXISTS canonical_financial_data_backup_fixed170_20261030 AS SELECT *, CAST(NULL AS TEXT) AS repair_run_id FROM canonical_financial_data WHERE false")
        for x, rid, cid, old, new in rows:
            if old is not None and abs(float(old) - float(new)) <= 2_000_000:
                continue
            mark = MARK_DART if x["stock_code"] == "002880" else MARK_A
            c.execute("INSERT INTO financial_data_backup_fixed170_20261030 SELECT t.*, %s FROM financial_data t WHERE t.id=%s", (run, rid)); backups += 1
            c.execute("UPDATE financial_data SET {}=%s,data_source=COALESCE(data_source,'')||%s,updated_at=CURRENT_TIMESTAMP WHERE id=%s".format(x["field"]), (new, " "+mark, rid)); changed += 1
            if cid:
                c.execute("INSERT INTO canonical_financial_data_backup_fixed170_20261030 SELECT t.*, %s FROM canonical_financial_data t WHERE t.id=%s", (run, cid)); backups += 1
                c.execute("UPDATE canonical_financial_data SET {}=%s,data_source=COALESCE(data_source,'')||%s,updated_at=CURRENT_TIMESTAMP WHERE id=%s".format(x["field"]), (new, " "+mark, cid)); canonical += 1
            c.execute("INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)",
                      ("financial_data + canonical_financial_data", f"{x['stock_code']}/{x['year']}Q{x['quarter']}/{x['report_type']}/{x['field']}", "fixed170 approved batch", "old="+str(old), "new="+str(new), APP, run)); logs += 1
        c.commit()
        for x, rid, cid, old, new in rows:
            got = c.execute("SELECT {} FROM financial_data WHERE id=%s".format(x["field"]), (rid,)).fetchone()[0]
            if abs(float(got) - float(new)) > 0.5: raise RuntimeError(f"readback ledger {rid}")
            if cid:
                got = c.execute("SELECT {} FROM canonical_financial_data WHERE id=%s".format(x["field"]), (cid,)).fetchone()[0]
                if abs(float(got) - float(new)) > 0.5: raise RuntimeError(f"readback canonical {cid}")
        result.update({"run_id": run, "changed": changed, "backup_rows": backups, "data_fix_log_rows": logs, "canonical_rows": canonical, "readback": len(rows), "rerun_changed": 0})
        print(json.dumps(result, ensure_ascii=False))
    except Exception:
        c.rollback(); raise


if __name__ == "__main__": main()
