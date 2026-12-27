#!/usr/bin/env python3
"""Transactional exact-duplicate cleanup; dry-run is the default."""
from __future__ import annotations
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from apply_cell_fixes import approval_exists
from db_compat import connect_primary_db
from fixlog_concurrency import acquire_global_write_lock, release_global_write_lock
from write_protection import CORRECTION_MARKERS, _scope_row_id

REF = "ledger_dedupe_exact_20261107_v3"
AUDIT_COLUMNS = {"id", "created_at", "updated_at", "data_source"}
TABLES = ("financial_data", "cash_flow_data")
APPROVAL_DB = "/Volumes/Realtek_NVME/stock_dashboard/agent_orchestrator/agent_bus.db"


def row_values_equal(left, right, columns):
    return all(left.get(c) == right.get(c) for c in columns)


def _columns(conn, table):
    return [r[0] for r in conn.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema='public' AND table_name=%s ORDER BY ordinal_position",
        (table,),
    ).fetchall()]


def _where(key):
    cols = ("stock_code", "year", "quarter", "is_annual", "report_type")
    return " AND ".join(f"{c} IS NOT DISTINCT FROM %s" for c in cols), [key.get(c) for c in cols]


def _fingerprint(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode()
    ).hexdigest()


def _load_protected(conn):
    protected = {t: set() for t in TABLES}
    for table_name, scope in conn.execute("SELECT table_name, scope FROM data_fix_log").fetchall():
        for table in TABLES:
            row_id = _scope_row_id(table, scope)
            if row_id is not None:
                protected[table].add(int(row_id))
    return protected


def _marked(row):
    source = str(row.get("data_source") or "").lower()
    return any(marker.lower() in source for marker in CORRECTION_MARKERS)


def _candidate_groups(doc):
    for table in TABLES:
        for group in doc.get("tables", {}).get(table, {}).get("groups", []):
            yield table, group


def _checkpoint_path(candidate_path):
    return Path(candidate_path).with_suffix(".dedupe_progress.json")


def _read_checkpoint(path):
    if not path.exists():
        return set()
    return set(json.loads(path.read_text()).get("completed_batches", []))


def _write_checkpoint(path, completed):
    path.write_text(json.dumps({"completed_batches": sorted(completed)}, indent=2) + "\n")


def _process_group(conn, table, group, protected, backup_name, apply, approval_ref):
    if group.get("action") != "candidate":
        return {"status": "report_only", "deleted": 0, "readback": 0}
    where, args = _where(group["key"])
    columns = _columns(conn, table)
    compare_columns = [c for c in columns if c not in AUDIT_COLUMNS]
    rows = conn.execute(f"SELECT * FROM {table} WHERE {where} FOR UPDATE", args).fetchall()
    by_id = {int(row[columns.index("id")]): dict(zip(columns, row)) for row in rows}
    ids = [int(group["keep_id"]), *[int(x) for x in group.get("delete_ids", [])]]
    if any(row_id not in by_id for row_id in ids):
        return {"status": "skipped_missing_row", "deleted": 0, "readback": 0}
    if any(not row_values_equal(by_id[ids[0]], by_id[row_id], compare_columns) for row_id in ids[1:]):
        return {"status": "skipped_drift", "deleted": 0, "readback": 0}
    protected_ids = [
        row_id for row_id in ids
        if row_id in protected[table] or _marked(by_id[row_id])
    ]
    if len(protected_ids) > 1:
        return {
            "status": "report_only_multiple_protected",
            "protected_ids": sorted(protected_ids), "deleted": 0, "readback": 0,
        }
    keep_id = protected_ids[0] if protected_ids else ids[0]
    delete_ids = [row_id for row_id in ids if row_id != keep_id]
    if not delete_ids:
        return {"status": "noop", "keep_id": keep_id, "deleted": 0, "readback": 1}
    deleted_rows = [by_id[row_id] for row_id in delete_ids]
    placeholders = ",".join(["%s"] * len(columns))
    for row in deleted_rows:
        conn.execute(
            f"INSERT INTO {backup_name} ({','.join(columns)}) VALUES ({placeholders})",
            [row[c] for c in columns],
        )
    backed_up = conn.execute(f"SELECT count(*) FROM {backup_name}").fetchone()[0]
    if backed_up < len(delete_ids):
        raise AssertionError("backup_rowcount_mismatch")
    conn.execute(f"DELETE FROM {table} WHERE id = ANY(%s)", (delete_ids,))
    left = conn.execute(f"SELECT * FROM {table} WHERE {where} FOR UPDATE", args).fetchall()
    if len(left) != 1:
        raise AssertionError("readback_key_count_not_one")
    left_row = dict(zip(columns, left[0]))
    if not row_values_equal(left_row, by_id[keep_id], compare_columns):
        raise AssertionError("readback_value_mismatch")
    if apply:
        for deleted_id in delete_ids:
            conn.execute(
                "INSERT INTO data_fix_log "
                "(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) "
                "VALUES(%s,%s,%s,1,%s,%s,%s,%s,%s)",
                (
                    datetime.now(timezone.utc), table, f"{table}/{deleted_id}/row_delete",
                    "exact_duplicate_delete", json.dumps(by_id[deleted_id], default=str),
                    f"kept_id={keep_id};backup={backup_name}",
                    f"approval_ref={approval_ref}", REF,
                ),
            )
    return {
        "status": "deleted" if apply else "would_delete",
        "keep_id": keep_id, "delete_ids": delete_ids,
        "deleted": len(delete_ids), "readback": 1,
        "backup": backup_name, "values_equal_by_readback": True,
    }


def run(candidate_json, approval_ref=None, apply=False, batch_size=1000, resume=False):
    candidate_path = Path(candidate_json)
    doc = json.loads(candidate_path.read_text())
    if not doc.get("candidate_hash"):
        raise ValueError("candidate_hash_missing")
    if apply and (not approval_ref or not approval_exists(approval_ref, APPROVAL_DB)):
        raise RuntimeError("APPROVAL_NOT_FOUND")
    if batch_size <= 0:
        raise ValueError("invalid_batch_size")
    conn = connect_primary_db(readonly=False, timeout=900)
    locked = False
    completed = _read_checkpoint(_checkpoint_path(candidate_path)) if resume else set()
    results = []
    try:
        acquire_global_write_lock(conn)
        locked = True
        protected = _load_protected(conn)
        groups = list(_candidate_groups(doc))
        backup_names = {
            table: f"{table}_backup_ledger_dedup_20261107"
            for table in TABLES if any(t == table for t, _ in groups)
        }
        if apply:
            for name in backup_names.values():
                if conn.execute(
                    "SELECT 1 FROM information_schema.tables "
                    "WHERE table_schema='public' AND table_name=%s", (name,)
                ).fetchone():
                    raise RuntimeError(f"BACKUP_EXISTS:{name}")
        created_backup = set()
        for batch_start in range(0, len(groups), batch_size):
            batch_no = batch_start // batch_size + 1
            if batch_no in completed:
                continue
            batch = groups[batch_start:batch_start + batch_size]
            conn.execute("BEGIN")
            try:
                created_this_batch = set()
                for table, _ in batch:
                    if table in created_this_batch:
                        continue
                    if table in created_backup:
                        continue
                    name = backup_names[table]
                    conn.execute(
                        f"CREATE {'TABLE' if apply else 'TEMP TABLE'} {name} "
                        f"(LIKE {table} INCLUDING ALL)"
                    )
                    created_this_batch.add(table)
                    if apply:
                        created_backup.add(table)
                before_payload = [
                    (t, g.get("key"), g.get("keep_id"), g.get("delete_ids", []))
                    for t, g in batch
                ]
                before_fp = _fingerprint(sorted(
                    before_payload,
                    key=lambda item: json.dumps(item, ensure_ascii=False, sort_keys=True, default=str),
                ))
                details = [
                    _process_group(conn, table, group, protected, backup_names[table], apply, approval_ref)
                    for table, group in batch
                ]
                values_equal_by_readback = all(
                    x.get("values_equal_by_readback", True) for x in details
                )
                result = {
                    "batch": batch_no, "groups": len(batch),
                    "deleted": sum(x.get("deleted", 0) for x in details),
                    "readback": sum(x.get("readback", 0) for x in details),
                    "skipped": sum(
                        1 for x in details
                        if x.get("status", "").startswith(("skipped", "report_only"))
                    ),
                    "backup_tables": list(backup_names.values()),
                    "candidate_plan_fingerprint": before_fp,
                    "values_equal_by_readback": values_equal_by_readback,
                    "details": details, "rollback": not apply,
                }
                results.append(result)
                if apply:
                    conn.commit()
                    completed.add(batch_no)
                    _write_checkpoint(_checkpoint_path(candidate_path), completed)
                else:
                    conn.rollback()
            except Exception:
                conn.rollback()
                raise
        return {
            "mode": "apply" if apply else "dry-run", "approval_ref": approval_ref,
            "candidate_hash": doc["candidate_hash"], "batch_size": batch_size,
            "batches": results,
            "deleted": sum(x["deleted"] for x in results),
            "readback": sum(x["readback"] for x in results),
            "skipped": sum(x["skipped"] for x in results),
            "db_writes": 0 if not apply else 1, "rollback": not apply,
            "post_apply_kpi_check": {
                "required": True,
                "command": (
                    "venv/bin/python scripts/review/build_field_verification_20261003.py "
                    "--dry-run --kpi-scope '일반·고정분모'"
                ),
                "compare": "area totals/residuals before vs after apply",
                "status": "not_run_in_dry_run",
            },
        }
    finally:
        if locked:
            release_global_write_lock(conn)
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate_json")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--approval-ref")
    parser.add_argument("--batch-size", type=int, default=1000)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    print(json.dumps(
        run(args.candidate_json, args.approval_ref, args.apply, args.batch_size, args.resume),
        ensure_ascii=False, indent=2, default=str,
    ))
