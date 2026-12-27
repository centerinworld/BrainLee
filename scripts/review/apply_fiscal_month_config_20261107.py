#!/usr/bin/env python3
"""Prepare/apply DART fiscal-month settings; dry-run is the default."""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from apply_cell_fixes import approval_exists
from db_compat import connect_primary_db
from fixlog_concurrency import acquire_global_write_lock, release_global_write_lock

TABLE = "stock_collection_config"
KEY = "fs_quirk:fiscal_month"
APPROVAL_DB = "/Volumes/Realtek_NVME/stock_dashboard/agent_orchestrator/agent_bus.db"


def file_hash(path):
    doc = json.loads(Path(path).read_text())
    doc.pop("file_sha256", None)
    return hashlib.sha256(json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def candidate_hash(records):
    return hashlib.sha256(json.dumps(records, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


def _backup_name(approval_ref):
    tail = re.sub(r"[^A-Za-z0-9_]+", "_", approval_ref or "dryrun")[-32:]
    return f"stock_collection_config_backup_fiscal_month_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{tail}"


def _protected_codes(conn, codes):
    """The config table is not a CORRECTION_MARKERS table; honor explicit fix-log scopes."""
    if not codes:
        return set()
    rows = conn.execute(
        "SELECT scope FROM data_fix_log WHERE table_name=%s AND scope LIKE %s",
        (TABLE, f"{TABLE}/%/{KEY}"),
    ).fetchall()
    return {str(r[0]).split("/")[1] for r in rows if len(str(r[0]).split("/")) >= 3}


def _month(item):
    value = item.get("fiscal_month", item.get("acc_mt"))
    if value is None:
        raise RuntimeError("candidate_missing_fiscal_month")
    return int(value)


def run(candidate_json, approval_ref=None, apply=False, expected_candidate_hash=None):
    path = Path(candidate_json)
    doc = json.loads(path.read_text())
    candidates = doc.get("candidates", [])
    expected = doc.get("file_sha256")
    actual = file_hash(path)
    if expected != actual:
        raise RuntimeError("candidate_file_hash_mismatch")
    computed_candidate_hash = candidate_hash(candidates)
    if doc.get("candidate_hash") != computed_candidate_hash:
        raise RuntimeError("candidate_hash_mismatch")
    if expected_candidate_hash and expected_candidate_hash != computed_candidate_hash:
        raise RuntimeError("candidate_hash_argument_mismatch")
    if apply and (not approval_ref or not approval_exists(approval_ref, APPROVAL_DB)):
        raise RuntimeError("APPROVAL_NOT_FOUND")
    conn = connect_primary_db(readonly=False, timeout=900)
    locked = False
    try:
        acquire_global_write_lock(conn)
        locked = True
        existing = {}
        for row in conn.execute(
            "SELECT stock_code, config_value, source FROM stock_collection_config "
            "WHERE config_key=%s", (KEY,)
        ).fetchall():
            existing[str(row[0])] = {"value": str(row[1]), "source": row[2]}
        new_rows, conflicts = [], []
        for item in candidates:
            code = str(item["stock_code"])
            if code not in existing:
                new_rows.append(item)
            elif existing[code]["value"] != str(_month(item)):
                conflicts.append({
                    "stock_code": code, "existing": existing[code],
                    "candidate": _month(item),
                })
        protected = _protected_codes(conn, [str(x["stock_code"]) for x in new_rows])
        if protected:
            raise RuntimeError("PROTECTED_CONFIG_SCOPE:" + ",".join(sorted(protected)))
        result = {
            "mode": "apply" if apply else "dry-run",
            "candidate_file": str(path),
            "candidate_file_sha256": actual,
            "candidate_hash": computed_candidate_hash,
            "candidate_count": len(candidates),
            "new_count": len(new_rows),
            "conflict_count": len(conflicts),
            "new_rows": new_rows,
            "conflicts": conflicts,
            "db_writes": 0 if not apply else len(new_rows),
            "readback": 0,
            "rollback": not apply,
            "protected_scope_codes": sorted(protected),
        }
        conn.execute("BEGIN")
        backup = _backup_name(approval_ref)
        if conn.execute(
            "SELECT 1 FROM information_schema.tables "
            "WHERE table_schema='public' AND table_name=%s", (backup,)
        ).fetchone():
            raise RuntimeError("BACKUP_EXISTS:" + backup)
        conn.execute(f"CREATE {'TABLE' if apply else 'TEMP TABLE'} {backup} (LIKE {TABLE} INCLUDING ALL)")
        # Preserve all existing rows for the config key plus every candidate code.
        codes = sorted({str(x["stock_code"]) for x in candidates})
        conn.execute(
            f"INSERT INTO {backup} SELECT * FROM {TABLE} WHERE config_key=%s OR stock_code=ANY(%s)",
            (KEY, codes),
        )
        result["backup_table"] = backup
        result["backup_rows"] = conn.execute(f"SELECT count(*) FROM {backup}").fetchone()[0]
        now = datetime.now(timezone.utc)
        for item in new_rows:
            conn.execute(
                f"INSERT INTO {TABLE} "
                "(stock_code,config_key,config_value,reason,source,created_at,updated_at) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                (item["stock_code"], KEY, str(_month(item)),
                 item.get("reason", "DART company.json acc_mt"), item["source"], now, now),
            )
        result["readback"] = sum(
            1 for item in new_rows
            if conn.execute(
                "SELECT 1 FROM stock_collection_config WHERE stock_code=%s "
                "AND config_key=%s AND config_value=%s",
                (item["stock_code"], KEY, str(_month(item))),
            ).fetchone()
        )
        if result["readback"] != len(new_rows):
            raise RuntimeError("READBACK_MISMATCH")
        if apply:
            for item in new_rows:
                conn.execute(
                    "INSERT INTO data_fix_log "
                    "(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) "
                    "VALUES(%s,%s,%s,1,%s,%s,%s,%s,%s)",
                    (now, TABLE, f"{TABLE}/{item['stock_code']}/{KEY}",
                     "fiscal_month_config", "missing", str(_month(item)),
                     approval_ref, "fiscal_month_config_20261107_v1"),
                )
            conn.commit()
            result["rollback"] = False
        else:
            conn.rollback()
        return result
    except Exception:
        if apply:
            conn.rollback()
        raise
    finally:
        if locked:
            release_global_write_lock(conn)
        conn.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("candidate_json")
    p.add_argument("--candidate-hash", required=True)
    p.add_argument("--approval-ref")
    p.add_argument("--apply", action="store_true")
    args = p.parse_args()
    print(json.dumps(run(args.candidate_json, args.approval_ref, args.apply, args.candidate_hash),
                     ensure_ascii=False, indent=2))
