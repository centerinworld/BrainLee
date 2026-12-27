"""Apply the explicitly approved Session A ISBS correction cells.

Read-only by default.  ``--apply`` is the only path that creates the full-row
backup, updates the approved field cells, records the audit row, and performs
post-commit readback.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db
from scripts.review._wpaudit_guard import require_approval
from write_protection import safe_update

RUN_ID = "isbs_restore_20261103_v2"
APPROVAL_REF = "isbs_restore_20261103_v2"
BACKUP_TABLE = "financial_data_backup_20261103_isbs_v5"
OUT = ROOT / f"research_outputs/sessionA_isbs_apply_{RUN_ID}.json"

TARGETS = [
    ("001500", 2026, 1, "CFS", "total_equity", 344379000000, 1438009000000),
    ("001740", 2026, 1, "CFS", "operating_profit", 59846000000, 33352000000),
    ("001740", 2026, 1, "CFS", "total_equity", 648654000000, 2056976000000),
    ("032680", 2026, 1, "CFS", "revenue", 2792141519, 10510145003),
    ("032680", 2026, 1, "CFS", "total_equity", 21196723600, 53042515729),
    ("054220", 2026, 1, "CFS", "net_income", -388570, 468493245),
    ("069330", 2026, 1, "CFS", "total_equity", 7095545500, 21803046862),
    ("069330", 2026, 2, "CFS", "total_equity", 1931193429, 24380420253),
    ("101670", 2026, 1, "CFS", "operating_profit", -34197433038, -3366438751),
    ("153890", 2026, 1, "CFS", "total_equity", 981725023, 10359808629),
    ("217590", 2026, 1, "CFS", "operating_profit", -42174973, 975372382),
    ("217590", 2026, 1, "CFS", "total_equity", 7286336550, 111587631638),
    ("387690", 2026, 2, "CFS", "total_equity", 12725860369, 15729209764),
    ("388210", 2026, 1, "CFS", "total_equity", 200848227239, 192384788779),
    ("417030", 2026, 2, "CFS", "total_equity", 5068215994, 6721276065),
]

def canon(v):
    return None if v is None else str(v)

def digest(rows, cols):
    payload = [{c: canon(r[i]) for i, c in enumerate(cols)} for r in rows]
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--approval-ref")
    args = ap.parse_args(argv)
    approval_ref = require_approval(args.apply, args.approval_ref)
    mode = "apply" if args.apply else "dry_run"
    conn = connect_primary_db(timeout=900, readonly=not args.apply)
    rows_out, selected = [], {}
    try:
        for code, year, quarter, rtype, field, before, after in TARGETS:
            cur = conn.execute(
                f"SELECT * FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s",
                (code, year, quarter, rtype))
            cols = [d[0] for d in cur.description]
            rows = cur.fetchall()
            rec = {"stock_code": code, "year": year, "quarter": quarter, "report_type": rtype,
                   "field": field, "expected_before": before, "after": after}
            if len(rows) != 1:
                rec.update(status="skipped_changed", reason=f"matching_rows={len(rows)} (expected 1)")
            else:
                row = rows[0]; actual = row[cols.index(field)]
                rec["before"] = actual
                rec["before_matches"] = actual == before
                rec["status"] = "eligible" if actual == before else "skipped_changed"
                if actual != before:
                    rec["reason"] = "current value differs from approved before"
                selected[(code, year, quarter, rtype)] = (cols, row)
            rows_out.append(rec)
        eligible = [r for r in rows_out if r["status"] == "eligible"]
        if not args.apply:
            result = {"mode": mode, "db_writes": 0, "run_id": RUN_ID, "approval_ref": APPROVAL_REF,
                      "backup_table": BACKUP_TABLE, "approval_ref": approval_ref, "backup_row_count": 0, "rows": rows_out,
                      "summary": {"eligible": len(eligible), "skipped_changed": len(rows_out)-len(eligible)}}
            OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str)+"\n")
            print(json.dumps(result["summary"], ensure_ascii=False))
            return
        if len(eligible) == 0:
            raise RuntimeError("no eligible cells")
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (BACKUP_TABLE,))
        exists = conn.execute("SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name=%s", (BACKUP_TABLE,)).fetchone()
        if exists:
            raise RuntimeError(f"backup table already exists: {BACKUP_TABLE}")
        conn.execute(f"CREATE TABLE {BACKUP_TABLE} AS SELECT * FROM financial_data WHERE false")
        keys = list(selected)
        for key in keys:
            code, year, quarter, rtype = key
            conn.execute(f"INSERT INTO {BACKUP_TABLE} SELECT * FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s", key)
        backup_rows = conn.execute(f"SELECT * FROM {BACKUP_TABLE} ORDER BY stock_code, year, quarter, report_type, id").fetchall()
        backup_cols = [d[0] for d in conn.execute(f"SELECT * FROM {BACKUP_TABLE} LIMIT 0").description]
        backup_checksum = digest(backup_rows, backup_cols)
        print(f"BACKUP table={BACKUP_TABLE} rows={len(backup_rows)} checksum={backup_checksum}")
        for r in eligible:
            row_id = int(selected[(r["stock_code"], r["year"], r["quarter"], r["report_type"])][1][0])
            if not safe_update(conn, "financial_data", row_id, {r["field"]: r["after"]}, approval_ref=approval_ref, writer=__name__).get("updated"):
                raise RuntimeError(f"safe_update_rejected id={row_id}")
        conn.commit()
        print(f"APPLY committed cells={len(eligible)} skipped_changed={len(rows_out)-len(eligible)}")
        mismatches = []
        for r in eligible:
            got = conn.execute(f"SELECT {r['field']} FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s", (r["stock_code"],r["year"],r["quarter"],r["report_type"])).fetchone()[0]
            r["readback"] = got
            if got != r["after"]: mismatches.append(r)
        print(f"READBACK checked={len(eligible)} mismatches={len(mismatches)}")
        if mismatches:
            conn.execute("BEGIN")
            for key in keys:
                code, year, quarter, rtype = key
                conn.execute(f"UPDATE financial_data f SET {', '.join(f'{c}=b.{c}' for c in backup_cols if c != 'id')} FROM {BACKUP_TABLE} b WHERE f.id=b.id AND f.stock_code=%s AND f.year=%s AND f.quarter=%s AND f.report_type=%s", key)
            conn.commit()
            raise RuntimeError(f"readback mismatch; restored from {BACKUP_TABLE}")
        conn.execute("INSERT INTO data_fix_log (fixed_at, table_name, scope, row_count, fix_rule, old_value_summary, new_value_summary, source, run_id) VALUES (CURRENT_TIMESTAMP,%s,%s,%s,%s,%s,%s,%s,%s)",
                     ("financial_data", "approved Session A ISBS v5 exact cells", len(eligible), "approved before gate; field-only UPDATE; KRW 원단위", json.dumps({"cells":len(TARGETS),"backup":BACKUP_TABLE}), json.dumps({"applied":len(eligible),"skipped_changed":len(rows_out)-len(eligible),"readback_mismatches":0}), f"FnGuide recheck; approval_ref={APPROVAL_REF}", RUN_ID))
        conn.commit()
        result = {"mode": mode, "db_writes": len(eligible), "run_id": RUN_ID, "approval_ref": APPROVAL_REF,
                  "backup_table": BACKUP_TABLE, "backup_row_count": len(backup_rows), "backup_checksum": backup_checksum,
                  "rows": rows_out, "summary": {"applied":len(eligible),"skipped_changed":len(rows_out)-len(eligible),"readback_mismatches":0}}
        OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str)+"\n")
        print(f"data_fix_log run_id={RUN_ID} approval_ref={APPROVAL_REF}")
    finally:
        conn.close()

if __name__ == "__main__": main()
