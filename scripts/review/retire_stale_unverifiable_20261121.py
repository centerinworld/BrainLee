"""Retire stale financial_field_unverifiable rows; dry-run is the default.

A NULL-state registration (evidence.db_state == 'NULL') becomes stale when a verified
fix later fills the cell; build_field_verification then fails closed with
INVALID_UNVERIFIABLE_EVIDENCE:DB_ROW_MISMATCH.  This command takes an explicit, hashed
candidate package (it never discovers candidates), re-checks every row live, archives it
to financial_field_unverifiable_retired, deletes it and logs data_fix_log.  ``--apply``
requires the newest approval row for --approval-ref to be approved.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
APPROVAL_DB = ROOT.parent / "agent_orchestrator" / "agent_bus.db"


def rows_hash(rows):
    raw = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def latest_approval(approval_ref, db_path=APPROVAL_DB):
    try:
        with sqlite3.connect(f"file:{Path(db_path)}?mode=ro", uri=True) as db:
            row = db.execute("SELECT decision FROM approvals WHERE approval_ref=? ORDER BY id DESC LIMIT 1", (approval_ref,)).fetchone()
        return bool(row and str(row[0]).lower() in {"approve", "approved"})
    except Exception:
        return False


def live_check(conn, cand):
    """Return None when the row is still stale exactly as described, else a reason."""
    r = conn.execute("""SELECT stock_code,year,quarter,report_type,field,reason_code,evidence
                        FROM financial_field_unverifiable WHERE id=%s""", (cand["id"],)).fetchone()
    if r is None:
        return "registration_missing"
    if [r[0], int(r[1]), int(r[2]), r[3], r[4]] != [cand["stock_code"], cand["year"], cand["quarter"], cand["report_type"], cand["field"]]:
        return "registration_key_mismatch"
    ev = r[6] if isinstance(r[6], dict) else json.loads(r[6] or "{}")
    if ev.get("db_state") != "NULL" or int(ev.get("db_row_id", -1)) != int(cand["db_row_id"]) or r[4] != "capex":
        return "evidence_mismatch"
    col = "capex" if int(r[2]) == 0 else "capex_q"
    v = conn.execute(f"SELECT {col} FROM cash_flow_data WHERE id=%s", (cand["db_row_id"],)).fetchone()
    if v is None:
        return "ledger_row_missing"
    if v[0] is None:
        return "ledger_still_null"
    if abs(float(v[0]) - float(cand["ledger_value_now"])) > 1:
        return "ledger_value_changed"
    return None


def run(path, expected_hash, approval_ref, apply=False, approval_db=APPROVAL_DB):
    from db_utils import connect_stock_db
    doc = json.loads(Path(path).read_text())
    rows = doc["candidates"]
    h = rows_hash(rows)
    if h != doc["summary"]["candidate_hash"] or not h.startswith(expected_hash):
        raise SystemExit("candidate_hash_mismatch")
    if apply and not latest_approval(approval_ref, approval_db):
        raise SystemExit("APPROVAL_REQUIRED")
    conn = connect_stock_db(readonly=not apply)
    problems = {c["id"]: p for c in rows if (p := live_check(conn, c))}
    if problems:
        conn.close()
        raise SystemExit(f"LIVE_CHECK_FAILED:{json.dumps(problems)}")
    if not apply:
        conn.close()
        return {"mode": "dry-run", "candidates": len(rows), "candidate_hash": h, "db_writes": 0}
    run_id = "retire_unverifiable_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS financial_field_unverifiable_retired (LIKE financial_field_unverifiable INCLUDING DEFAULTS)")
        for name in ("retired_at", "retire_run_id", "retire_approval_ref", "retire_reason"):
            conn.execute(f"ALTER TABLE financial_field_unverifiable_retired ADD COLUMN IF NOT EXISTS {name} TEXT")
        # Do not use ``u.*`` here: after the ALTERs above, the archive table
        # contains the four retirement columns too, which would make a
        # positional ``SELECT u.*, ...`` insert fail (or mis-map columns).
        base_columns = (
            "id, stock_code, year, quarter, report_type, field, reason_code, "
            "evidence, approved_basis, approval_ref, run_id, created_at"
        )
        archive_columns = (
            f"{base_columns}, retired_at, retire_run_id, "
            "retire_approval_ref, retire_reason"
        )
        for c in rows:
            conn.execute(
                f"""INSERT INTO financial_field_unverifiable_retired ({archive_columns})
                    SELECT {base_columns}, %s, %s, %s, %s
                    FROM financial_field_unverifiable WHERE id=%s""",
                (datetime.now(timezone.utc).isoformat(), run_id, approval_ref, c["reason"], c["id"]),
            )
            n = conn.execute("DELETE FROM financial_field_unverifiable WHERE id=%s", (c["id"],)).rowcount
            if n != 1:
                raise RuntimeError(f"delete_rowcount:{c['id']}:{n}")
            conn.execute("""INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id)
                VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)""",
                         ("financial_field_unverifiable", f"financial_field_unverifiable/{c['id']}/retire", "retire_stale_unverifiable",
                          "db_state=NULL", f"ledger={c['ledger_value_now']}", "approval=" + approval_ref, run_id))
        left = conn.execute("SELECT count(*) FROM financial_field_unverifiable WHERE id = ANY(%s)", ([c["id"] for c in rows],)).fetchone()[0]
        if left:
            raise RuntimeError(f"readback_remaining:{left}")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"mode": "apply", "retired": len(rows), "run_id": run_id, "candidate_hash": h}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("candidate_json"); p.add_argument("--candidate-hash", required=True); p.add_argument("--approval-ref", required=True)
    p.add_argument("--apply", action="store_true")
    a = p.parse_args()
    print(json.dumps(run(a.candidate_json, a.candidate_hash, a.approval_ref, a.apply), ensure_ascii=False))


if __name__ == "__main__":
    main()
