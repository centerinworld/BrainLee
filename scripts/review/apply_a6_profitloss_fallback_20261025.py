#!/usr/bin/env python3
"""Apply the approved A6 ProfitLoss fallback batch.

Default is a read-only dry-run.  The 11 approved rows are deliberately
listed here; 296640/2022 is not an input and is fail-closed by the tests.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "review"))
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db

APPROVAL_REF = "user_approved_20261025_a6_rounding_batch11"
ADVISORY_LOCK_KEY = 20261025  # shared financial_data write lock for this batch
BACKUP_FD = "financial_data_backup_a6_profitloss_fallback_20261025"
BACKUP_CAN = "canonical_financial_data_backup_a6_profitloss_fallback_20261025"

# (stock_code, year): (approved old DB value, DART/ProfitLoss replacement)
APPROVED = {
    ("257720", 2022): (11200000000.0, 11155656520.0),
    ("268280", 2022): (64800000000.0, 64824227314.0),
    ("272550", 2022): (12100000000.0, 12090000000.0),
    ("322000", 2022): (60600000000.0, 60610132499.0),
    ("338220", 2022): (-15700000000.0, -15661891105.0),
    ("353200", 2022): (183900000000.0, 183925142573.0),
    ("353590", 2022): (-2400000000.0, -2411682822.0),
    ("357550", 2022): (4300000000.0, 4292737114.0),
    ("376290", 2021): (15300000000.0, 15305635633.0),
    ("376290", 2022): (3800000000.0, 3816787591.0),
    ("383310", 2022): (32400000000.0, 32362895640.0),
}


def approval_ok(ref: str | None) -> bool:
    return ref == APPROVAL_REF


def validate_value_state(current, old, new):
    if current not in (old, new):
        raise RuntimeError(f"DRIFT: current={current}, approved_old={old}, approved_new={new}")
    return current == new


def require_canonical(row):
    if row is None:
        raise RuntimeError("CANONICAL_MISSING: approved financial_data row has no canonical row")
    return row


def plan_rows(conn):
    plan = []
    for (code, year), (old, new) in APPROVED.items():
        rows = conn.execute(
            "SELECT id, net_income, data_source FROM financial_data "
            "WHERE stock_code=? AND year=? AND quarter=0 AND is_annual=1 AND report_type='CFS'",
            (code, year),
        ).fetchall()
        if len(rows) != 1:
            raise RuntimeError(f"target cardinality {code}/{year}: {len(rows)} (expected 1)")
        row = rows[0]
        current = float(row[1]) if row[1] is not None else None
        already_applied = validate_value_state(current, old, new)
        can = require_canonical(conn.execute("SELECT id, net_income FROM canonical_financial_data WHERE source_row_id=?", (row[0],)).fetchone())
        plan.append({"code": code, "year": year, "id": row[0], "old": old, "new": new,
                     "current": current, "already_applied": already_applied, "data_source": row[2],
                     "canonical_id": can[0], "canonical_current": float(can[1]) if can[1] is not None else None})
    return plan


def metadata():
    try:
        commit = subprocess.check_output(["git", "rev-parse", "--short=7", "HEAD"], cwd=ROOT, text=True).strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip())
        files = subprocess.check_output(["git", "status", "--porcelain", "--", "scripts/review/apply_a6_profitloss_fallback_20261025.py"], cwd=ROOT, text=True).splitlines()
    except Exception:
        commit, dirty, files = "unknown", None, []
    return {"git_commit": commit, "git_dirty": dirty, "related_dirty_files": files}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--approval-ref")
    args = ap.parse_args()
    if args.apply and not approval_ok(args.approval_ref):
        raise SystemExit(f"--apply requires --approval-ref={APPROVAL_REF}")
    run_id = f"a6_profitloss_fallback_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}_{uuid.uuid4().hex[:8]}"
    conn = connect_primary_db(timeout=600, readonly=not args.apply)
    try:
        plan = plan_rows(conn)
        print(json.dumps({"run_id": run_id, "mode": "apply" if args.apply else "dry-run",
                          "approval_ref": args.approval_ref, "target_count": len(plan),
                          "changes": sum(not x["already_applied"] for x in plan),
                          "excluded": ["296640/2022"], "metadata": metadata(), "plan": plan}, ensure_ascii=False, default=str))
        if not args.apply:
            return
        if not conn.execute("SELECT pg_try_advisory_xact_lock(?)", (ADVISORY_LOCK_KEY,)).fetchone()[0]:
            raise RuntimeError(f"advisory lock busy: {ADVISORY_LOCK_KEY}")
        # Backup tables intentionally mirror source schemas; run_id/approval_ref
        # are recorded in data_fix_log, avoiding schema-order/type ambiguity.
        conn.execute(f"CREATE TABLE IF NOT EXISTS {BACKUP_FD} AS SELECT * FROM financial_data WHERE false")
        conn.execute(f"CREATE TABLE IF NOT EXISTS {BACKUP_CAN} AS SELECT * FROM canonical_financial_data WHERE false")
        changed = 0
        for x in plan:
            if x["already_applied"]:
                continue
            conn.execute(f"INSERT INTO {BACKUP_FD} SELECT f.* FROM financial_data f WHERE f.id=? AND NOT EXISTS (SELECT 1 FROM {BACKUP_FD} b WHERE b.id=f.id)", (x["id"],))
            cur = conn.execute(f"UPDATE financial_data SET net_income=?, updated_at=CURRENT_TIMESTAMP WHERE id=? AND net_income=?", (x["new"], x["id"], x["old"]))
            if cur.rowcount != 1:
                raise RuntimeError(f"drift during update {x['code']}/{x['year']}")
            conn.execute(f"INSERT INTO {BACKUP_CAN} SELECT c.* FROM canonical_financial_data c WHERE c.id=? AND NOT EXISTS (SELECT 1 FROM {BACKUP_CAN} b WHERE b.id=c.id)", (x["canonical_id"],))
            conn.execute("UPDATE canonical_financial_data SET net_income=?, data_source=?, rule_version=?, decision_reason=?, updated_at=CURRENT_TIMESTAMP WHERE id=?", (x["new"], "dart_restatement+approved_a6_20261025", "a6_profitloss_fallback_v1", APPROVAL_REF, x["canonical_id"]))
            changed += 1
        if changed:
            conn.execute("INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES (CURRENT_TIMESTAMP,?,?,?,?,?,?,?,?)", ("financial_data", f"{changed} CFS annual rows", changed, "A6 approved ProfitLoss fallback; drift-checked", "approved rounded DB net_income", "DART ProfitLoss restated net_income", APPROVAL_REF, run_id))
        conn.commit()
        readback = 0
        canonical_readback = 0
        for x in plan:
            got = conn.execute("SELECT net_income FROM financial_data WHERE id=?", (x["id"],)).fetchone()
            if got and float(got[0]) == x["new"]:
                readback += 1
            cgot = conn.execute("SELECT net_income FROM canonical_financial_data WHERE id=?", (x["canonical_id"],)).fetchone()
            if cgot and float(cgot[0]) == x["new"]:
                canonical_readback += 1
        print(json.dumps({"readback": readback, "canonical_readback": canonical_readback, "changed": changed, "idempotent_rerun_expected": 0, "run_id": run_id}, ensure_ascii=False))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
