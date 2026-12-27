#!/usr/bin/env python3
"""Idempotent migration for P0 financial income-statement line items.

Default mode is read-only.  Applying the migration requires an explicit
``--apply --approval-ref <ref>`` pair.  This script is intentionally separate
from application startup so importing the new ORM model never mutates a live
database.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

TABLES = ("financial_data", "canonical_financial_data")
COLUMNS = ("gross_profit", "cost_of_sales", "pretax_income", "tax_expense",
           "discontinued_ops_income", "interest_expense")


def _columns(conn, table: str) -> set[str]:
    try:
        return {str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    except Exception:
        rows = conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name=?",
            (table,),
        ).fetchall()
        return {str(row[0]) for row in rows}


def plan(conn) -> dict:
    tables = {}
    for table in TABLES:
        present = _columns(conn, table)
        tables[table] = {
            "present": [column for column in COLUMNS if column in present],
            "missing": [column for column in COLUMNS if column not in present],
        }
    return {"mode": "dry-run", "db_writes": 0, "tables": tables}


def apply_migration(conn, approval_ref: str) -> dict:
    approval_ref = str(approval_ref or "").strip()
    if not approval_ref:
        raise ValueError("--approval-ref is required with --apply")
    before = plan(conn)
    applied = []
    for table in TABLES:
        present = _columns(conn, table)
        for column in COLUMNS:
            if column in present:
                continue
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} REAL")
            applied.append(f"{table}.{column}")
    conn.commit()
    return {
        "mode": "apply",
        "db_writes": len(applied),
        "approval_ref": approval_ref,
        "before": before,
        "applied": applied,
        "after": plan(conn),
    }


def _connect(args):
    if args.db_path:
        if args.apply:
            return sqlite3.connect(str(Path(args.db_path)))
        return sqlite3.connect(f"file:{Path(args.db_path).resolve()}?mode=ro", uri=True)
    from db_compat import connect_primary_db
    return connect_primary_db(timeout=60, readonly=not args.apply)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--approval-ref", default="")
    parser.add_argument("--db-path", default="", help="SQLite test/local database; otherwise use the primary DB connector")
    args = parser.parse_args(argv)
    if args.apply and not args.approval_ref.strip():
        parser.error("--approval-ref is required with --apply")
    conn = _connect(args)
    try:
        result = apply_migration(conn, args.approval_ref) if args.apply else plan(conn)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
