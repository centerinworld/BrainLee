#!/usr/bin/env python3
"""Deduplicate data_fix_log only; dry-run is the default and rolls back."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from db_compat import connect_primary_db
from scripts.review.fixlog_concurrency import acquire_global_write_lock, release_global_write_lock

ROOT = Path(__file__).resolve().parents[2]
PLAN = ROOT / "research_outputs/fixlog_dedup_plan_20261106.json"
BACKUP = "data_fix_log_backup_20261106_dedup"
RUN_ID = "fixlog_dedup_20261106_v1"
APPROVAL = "agent_consensus_20261106_fixlog_dedup_20261106_v3"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def normalized(row):
    # row = id, fixed_at, table_name, scope, row_count, fix_rule, old, new, source, run_id
    return tuple(row[2:])


def verify_pair_contents(rows):
    """Verify the two rows in a plan pair match except id/fixed_at."""
    assert len(rows) == 2, f"pair_row_count:{len(rows)}"
    assert normalized(rows[0]) == normalized(rows[1]), "pair_content_mismatch"


def verify_rowcount(actual, expected, label):
    assert int(actual) == int(expected), f"{label}:{actual}!={expected}"


def load_plan():
    doc = json.loads(PLAN.read_text(encoding="utf-8"))
    assert doc["duplicate_keys"] == 204
    assert doc["delete_rows"] == 204
    assert len(doc["pairs"]) == 204
    return doc, sha256(PLAN)


def run(apply: bool, approval_ref: str | None):
    if apply and approval_ref != APPROVAL:
        raise SystemExit(f"approval_ref_required:{APPROVAL}")
    plan, plan_sha = load_plan()
    c = connect_primary_db(readonly=False, timeout=900)
    locked = False
    try:
        acquire_global_write_lock(c)
        locked = True
        c.execute("BEGIN")
        pair_ids = [i for p in plan["pairs"] for i in p["delete_ids"]]
        verify_rowcount(len(pair_ids), 204, "delete_id_count")
        assertions = {"plan_pairs": True, "backup_rowcount": False,
                      "pair_content": 0, "delete_rowcount": False,
                      "readback_keys": 0}
        # Dry-run uses a temporary backup table so rollback cannot leave an artifact.
        backup_name = BACKUP if apply else "tmp_fixlog_dedup_backup"
        if apply:
            exists = c.execute("SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name=%s", (BACKUP,)).fetchone()
            if exists:
                raise RuntimeError(f"backup_table_exists:{BACKUP}")
            c.execute(f"CREATE TABLE {BACKUP} AS SELECT * FROM data_fix_log WHERE false")
        else:
            c.execute(f"CREATE TEMP TABLE {backup_name} AS SELECT * FROM data_fix_log WHERE false")
        c.execute(f"INSERT INTO {backup_name} SELECT * FROM data_fix_log WHERE id=ANY(%s)", (pair_ids,))
        backup_count = int(c.execute(f"SELECT count(*) FROM {backup_name}").fetchone()[0])
        verify_rowcount(backup_count, 204, "backup_rowcount")
        assertions["backup_rowcount"] = True

        cols = "id,fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id"
        for p in plan["pairs"]:
            rows = [tuple(x) for x in c.execute(f"SELECT {cols} FROM data_fix_log WHERE id=ANY(%s) ORDER BY id", (p["ids"],)).fetchall()]
            verify_pair_contents(rows)
            assertions["pair_content"] += 1

        deleted = int(c.execute("DELETE FROM data_fix_log WHERE id=ANY(%s)", (pair_ids,)).rowcount)
        verify_rowcount(deleted, 204, "delete_rowcount")
        assertions["delete_rowcount"] = True
        for p in plan["pairs"]:
            rows = c.execute("SELECT id FROM data_fix_log WHERE run_id=%s AND scope=%s", (p["run_id"], p["scope"])).fetchall()
            assert len(rows) == 1 and int(rows[0][0]) == int(p["keep_id"]), p["scope"]
            assertions["readback_keys"] += 1

        c.execute("""INSERT INTO data_fix_log
          (fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id)
          VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
          (datetime.now(timezone.utc).isoformat(), "data_fix_log", "dedup:204 duplicate keys", 204,
           "dedup keep min(id); content identical asserted; backup+readback",
           "204 duplicate rows selected", "204 duplicate rows deleted; 204 keys read back as one row",
           f"approval_ref={approval_ref or 'DRY_RUN'}; plan_sha256={plan_sha}; backup_table={backup_name}", RUN_ID))

        result = {
            "run_id": RUN_ID, "mode": "apply" if apply else "dry-run", "approval_ref": approval_ref,
            "plan_sha256": plan_sha, "pairs": 204, "backup_rows": backup_count,
            "deleted_rows": deleted, "readback_keys": assertions["readback_keys"],
            "assertions": assertions, "assertions_pass": True,
            "ledger_access": False, "rollback": not apply,
        }
        c.rollback() if not apply else c.commit()
        print(json.dumps(result, ensure_ascii=False))
        return result
    except Exception:
        c.rollback()
        raise
    finally:
        if locked:
            try: release_global_write_lock(c)
            except Exception: pass
        c.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--approval-ref")
    args = ap.parse_args()
    run(args.apply, args.approval_ref)
