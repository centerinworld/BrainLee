"""Retire stale financial exceptions; dry-run is the safe default.

The command never discovers live candidates.  The input evidence is an explicit,
hashed review package.  ``--apply`` is intentionally separate and requires the
latest approval row to be approved.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
APPROVAL_DB = ROOT.parent / "agent_orchestrator" / "agent_bus.db"
KEY_FIELDS = ("stock_code", "year", "quarter", "report_type", "field")


def rows_hash(rows: list[dict[str, Any]]) -> str:
    raw = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def latest_approval(approval_ref: str, db_path: str | os.PathLike[str] = APPROVAL_DB) -> bool:
    """Use only the newest approval row; missing/unreadable DB is fail-closed."""
    try:
        with sqlite3.connect(f"file:{Path(db_path)}?mode=ro", uri=True) as db:
            row = db.execute(
                "SELECT decision FROM approvals WHERE approval_ref=? ORDER BY id DESC LIMIT 1",
                (approval_ref,),
            ).fetchone()
        return bool(row and str(row[0]).lower() in {"approve", "approved"})
    except Exception:
        return False


def _ph(conn: Any) -> str:
    return "?" if isinstance(conn, sqlite3.Connection) else "%s"


def _exec(conn: Any, sql: str, params=()):
    if isinstance(conn, sqlite3.Connection):
        return conn.execute(sql.replace("%s", "?"), params)
    return conn.execute(sql, params)


def _columns(conn: Any, table: str) -> list[str]:
    if isinstance(conn, sqlite3.Connection):
        return [r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]
    return [r[0] for r in _exec(conn, "SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=%s ORDER BY ordinal_position", (table,)).fetchall()]


def _connect(db_path: str | None):
    if db_path:
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        return conn
    from db_compat import connect_primary_db
    return connect_primary_db(readonly=False, timeout=900)


def _evidence_ok(row: dict[str, Any]) -> None:
    for k in (*KEY_FIELDS, "db_value", "fnguide_value", "exception_row", "approval_number"):
        if k not in row:
            raise SystemExit(f"MISSING_EVIDENCE:{k}")
    dbv, fgv = row["db_value"], row["fnguide_value"]
    if dbv is None or fgv is None:
        raise SystemExit("MISSING_VALUE_EVIDENCE")
    tol = max(2_000_000.0, abs(float(fgv)) * 0.005) if row.get("foreign") else 2_000_000.0
    if abs(float(dbv) - float(fgv)) > tol:
        raise SystemExit(f"DB_FNGUIDE_MISMATCH:{row['stock_code']}:{row['field']}")


def _key_where(row: dict[str, Any]) -> tuple[str, tuple[Any, ...]]:
    sep = " AND ".join(f"{k}=%s" for k in KEY_FIELDS)
    return sep, tuple(row[k] for k in KEY_FIELDS)


def _live_value(conn: Any, row: dict[str, Any]):
    """Re-read the ledger value using the same annual/quarter row selection contract."""
    table = "cash_flow_data" if row["field"] in {"capex", "capex_q", "depreciation", "depreciation_q", "operating_cf", "investing_cf", "financing_cf"} else "financial_data"
    if row["field"].endswith("_q"):
        sql = f"SELECT id, {row['field']} FROM {table} WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND is_annual=FALSE ORDER BY id DESC LIMIT 1"
        params=(row["stock_code"],row["year"],row["quarter"],row["report_type"])
    else:
        sql = f"SELECT id, {row['field']} FROM {table} WHERE stock_code=%s AND year=%s AND report_type=%s AND is_annual=TRUE AND quarter IN (0,4) ORDER BY CASE WHEN report_type='CFS' THEN 0 ELSE 1 END, CASE WHEN quarter=0 THEN 0 ELSE 1 END, id DESC LIMIT 1"
        params=(row["stock_code"],row["year"],row["report_type"])
    got=_exec(conn,sql,params).fetchone()
    if not got or got[1] is None: raise SystemExit(f"LIVE_VALUE_MISSING:{row['stock_code']}:{row['year']}:{row['quarter']}:{row['field']}")
    return got[1], got[0]


def run(candidate_json: str | os.PathLike[str], candidate_hash: str, approval_ref: str,
        *, apply: bool = False, db_path: str | None = None,
        approval_db_path: str | os.PathLike[str] = APPROVAL_DB) -> dict[str, Any]:
    doc = json.loads(Path(candidate_json).read_text(encoding="utf-8"))
    rows = doc.get("rows", doc.get("candidates", []))
    if not isinstance(rows, list) or rows_hash(rows) != candidate_hash:
        raise SystemExit("CANDIDATE_HASH_MISMATCH")
    if apply and not latest_approval(approval_ref, approval_db_path):
        raise SystemExit("APPROVAL_NOT_FOUND_OR_NOT_APPROVED")
    for row in rows:
        _evidence_ok(row)

    conn = _connect(db_path)
    locked = False
    try:
        # A PostgreSQL advisory lock is used in production; sqlite tests use an
        # immediate transaction, which gives the same single-writer property.
        try:
            from fixlog_concurrency import acquire_global_write_lock, release_global_write_lock
            acquire_global_write_lock(conn); locked = True
        except Exception:
            if not isinstance(conn, sqlite3.Connection):
                raise
        cols = _columns(conn, "financial_field_exception")
        if not cols:
            raise SystemExit("EXCEPTION_TABLE_MISSING")
        archive = "financial_field_exception_retired"
        if isinstance(conn, sqlite3.Connection):
            _exec(conn, f"CREATE TABLE IF NOT EXISTS {archive} AS SELECT * FROM financial_field_exception WHERE 0")
            for name, typ in (("retired_at", "TEXT"), ("retired_by", "TEXT"), ("approval_ref", "TEXT"), ("reason", "TEXT")):
                if name not in _columns(conn, archive): _exec(conn, f"ALTER TABLE {archive} ADD COLUMN {name} {typ}")
        else:
            _exec(conn, f"CREATE TABLE IF NOT EXISTS {archive} (LIKE financial_field_exception INCLUDING ALL)")
            for name in ("retired_at", "retired_by", "approval_ref", "reason"):
                _exec(conn, f"ALTER TABLE {archive} ADD COLUMN IF NOT EXISTS {name} TEXT")
        if isinstance(conn, sqlite3.Connection): conn.execute("BEGIN IMMEDIATE")
        planned = []
        for row in rows:
            where, params = _key_where(row)
            cur = _exec(conn, f"SELECT * FROM financial_field_exception WHERE {where}", params).fetchall()
            archived = _exec(conn, f"SELECT 1 FROM {archive} WHERE {where} LIMIT 1", params).fetchone()
            if archived: raise SystemExit(f"ALREADY_RETIRED:{row['stock_code']}:{row['year']}:{row['field']}")
            if len(cur) != 1: raise SystemExit(f"EXCEPTION_ROW_COUNT:{row['stock_code']}:{len(cur)}")
            live, live_id = _live_value(conn, row)
            if float(live) != float(row["db_value"]): raise SystemExit(f"EVIDENCE_STALE:{row['stock_code']}:{row['year']}:{row['quarter']}:{row['field']}")
            tol = max(2_000_000.0, abs(float(row["fnguide_value"])) * 0.005) if row.get("foreign") else 2_000_000.0
            if abs(float(live) - float(row["fnguide_value"])) > tol: raise SystemExit(f"LIVE_DB_FNGUIDE_MISMATCH:{row['stock_code']}:{row['year']}:{row['quarter']}:{row['field']}")
            planned.append((row, cur[0]))
        if not apply:
            conn.rollback()
            return {"mode":"dry-run", "planned":len(planned), "updated":0, "deleted":0, "readback":0, "rollback":True, "candidate_hash":candidate_hash, "db_writes":0}
        retired_at = datetime.now(timezone.utc).isoformat()
        archive_cols = _columns(conn, archive)
        base_cols = [c for c in cols if c in archive_cols]
        ins_cols = base_cols + [c for c in ("retired_at", "retired_by", "approval_ref", "reason") if c in archive_cols]
        marks = ",".join(["%s"] * len(ins_cols))
        for row, old in planned:
            vals = [old[c] for c in base_cols]  # sqlite3.Row and db_compat.CompatRow both support name access
            vals += [retired_at, "retire_stale_exceptions_20261111.py", approval_ref, "stale_exception_db_matches_fnguide"]
            _exec(conn, f"INSERT INTO {archive} ({','.join(ins_cols)}) VALUES ({marks})", tuple(vals))
            where, params = _key_where(row)
            _exec(conn, f"DELETE FROM financial_field_exception WHERE {where}", params)
            table_names = (x[0] for x in _exec(conn, "SELECT table_name FROM information_schema.tables WHERE table_schema='public'" if not isinstance(conn, sqlite3.Connection) else "SELECT name FROM sqlite_master WHERE type='table'").fetchall())
            if "data_fix_log" in table_names:
                _exec(conn, "INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)", (retired_at, "financial_field_exception", "/".join(str(row[k]) for k in KEY_FIELDS), 1, "retire_stale_exception", str(row["db_value"]), "RETIRED", "retire_stale_exceptions_20261111.py", approval_ref))
        for row in rows:
            where, params = _key_where(row)
            if not _exec(conn, f"SELECT 1 FROM {archive} WHERE {where} LIMIT 1", params).fetchone(): raise SystemExit("ARCHIVE_READBACK_FAILED")
        if isinstance(conn, sqlite3.Connection): conn.commit()
        else: conn.commit()
        return {"mode":"apply", "planned":len(rows), "updated":len(rows), "deleted":len(rows), "readback":len(rows), "rollback":False, "candidate_hash":candidate_hash, "db_writes":len(rows)}
    except Exception:
        conn.rollback()
        raise
    finally:
        if locked:
            try:
                from fixlog_concurrency import release_global_write_lock
                release_global_write_lock(conn)
            except Exception: pass
        conn.close()


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("candidate_json"); p.add_argument("--candidate-hash", required=True); p.add_argument("--approval-ref", required=True)
    p.add_argument("--db-path"); p.add_argument("--approval-db-path", default=str(APPROVAL_DB)); p.add_argument("--apply", action="store_true")
    a = p.parse_args()
    print(json.dumps(run(a.candidate_json, a.candidate_hash, a.approval_ref, apply=a.apply, db_path=a.db_path, approval_db_path=a.approval_db_path), ensure_ascii=False))


if __name__ == "__main__": main()
