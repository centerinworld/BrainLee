"""All-or-nothing, dry-run-by-default revert for one apply_cell_fixes run."""
import argparse, hashlib, json, re, sys, uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).resolve().parent))
from db_compat import connect_primary_db
from fixlog_concurrency import acquire_global_write_lock, release_global_write_lock
from write_protection import safe_update

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

def _same(a, b):
    if a is None or b is None: return a is None and b is None
    try: return float(a) == float(b)
    except (TypeError, ValueError): return str(a) == str(b)

def _candidate_hash(rows):
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()

def _approval_exists(ref):
    import sqlite3
    ledger = "/Volumes/Realtek_NVME/stock_dashboard/agent_orchestrator/agent_bus.db"
    with sqlite3.connect(f"file:{ledger}?mode=ro", uri=True) as db:
        row = db.execute("SELECT decision FROM approvals WHERE approval_ref=? ORDER BY id DESC LIMIT 1", (ref,)).fetchone()
    return bool(row and str(row[0]).lower() == "approve")

def _load_candidate(path, expected_count=142):
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = doc.get("candidates", doc.get("candidates_dry_run", []))
    assert doc.get("summary", {}).get("candidate_count") == len(rows), "candidate_count_mismatch"
    assert _candidate_hash(rows) == doc["summary"]["candidate_hash"], "candidate_hash_mismatch"
    if expected_count is not None:
        assert len(rows) == expected_count, "unexpected_candidate_count"
    seen = set()
    for r in rows:
        assert r.get("table") == "cash_flow_data" and r.get("field") == "depreciation_q", "unsupported_cell"
        assert r.get("op") == "UPDATE" and r.get("after") is None, "not_a_null_revert"
        assert isinstance(r.get("row_id"), int), "row_id_required"
        key = (r["table"], r["row_id"], r["field"])
        assert key not in seen, "duplicate_candidate"
        seen.add(key)
    return doc, rows

def run(path, run_id, approval_ref, apply=False):
    doc, candidates = _load_candidate(path)
    assert run_id and approval_ref, "run_and_approval_required"
    if apply: assert _approval_exists(approval_ref), "approval_not_found_or_not_approved"
    conn = connect_primary_db(readonly=False, timeout=900); locked = False
    new_run = f"revert_cell_fixes_{uuid.uuid4()}"
    try:
        if hasattr(conn, "autocommit"): conn.autocommit = False
        acquire_global_write_lock(conn); locked = True
        prepared = []
        # Complete validation happens before the first UPDATE, so a mismatch
        # cannot produce a partial revert. The same transaction covers audit rows.
        for r in candidates:
            scope = f"cash_flow_data/{r['row_id']}/depreciation_q"
            logged = conn.execute("SELECT new_value_summary, source FROM data_fix_log WHERE run_id=%s AND table_name=%s AND scope=%s ORDER BY id DESC LIMIT 1", (run_id, "cash_flow_data", scope)).fetchone()
            assert logged and _same(logged[0], r["before"]), "original_log_mismatch"
            assert approval_ref in str(logged[1] or ""), "approval_chain_mismatch"
            m = re.search(r"backup=([A-Za-z_][A-Za-z0-9_]*)", str(logged[1]))
            assert m and m.group(1).startswith("cash_flow_data_bk_"), "backup_missing"
            backup = m.group(1)
            assert conn.execute("SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name=%s", (backup,)).fetchone(), "backup_missing"
            current = conn.execute("SELECT depreciation_q FROM cash_flow_data WHERE id=%s FOR UPDATE", (r["row_id"],)).fetchone()
            assert current and _same(current[0], logged[0]), "current_value_drift"
            old = conn.execute(f"SELECT depreciation_q FROM {backup} WHERE id=%s", (r["row_id"],)).fetchone()
            assert old and old[0] is None, "backup_value_not_null"
            prepared.append((r, backup))
        conn.execute("BEGIN")
        for r, backup in prepared:
            result = safe_update(conn, "cash_flow_data", r["row_id"], {"depreciation_q": None}, approval_ref=approval_ref, writer="scripts/review/revert_cell_fixes", revert_backup_table=backup, revert_run_id=run_id)
            assert result.get("updated"), result
            conn.execute("INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(%s,%s,%s,1,%s,%s,%s,%s,%s)", (datetime.now(timezone.utc).isoformat(), "cash_flow_data", f"cash_flow_data/{r['row_id']}/depreciation_q", "revert_cell_fixes", str(r["before"]), "None", f"{approval_ref}; original_run={run_id}; backup={backup}; source={r['source']}", new_run))
        result = {"mode": "apply" if apply else "dry-run", "run_id": new_run, "original_run_id": run_id, "approval_ref": approval_ref, "candidate_hash": doc["summary"]["candidate_hash"], "planned_cells": len(candidates), "updated_rows": len(prepared), "rollback": not apply, "db_writes": 0 if not apply else len(candidates) * 2, "all_or_nothing": True}
        conn.rollback() if not apply else conn.commit()
        return result
    except Exception:
        conn.rollback(); raise
    finally:
        if locked:
            try: release_global_write_lock(conn)
            except Exception: pass
        conn.close()

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("candidate_json"); ap.add_argument("--revert-run", required=True); ap.add_argument("--approval-ref", required=True); ap.add_argument("--apply", action="store_true"); args = ap.parse_args()
    print(json.dumps(run(args.candidate_json, args.revert_run, args.approval_ref, args.apply), ensure_ascii=False))
