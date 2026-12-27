#!/usr/bin/env python3
"""Gated migration for the normalized DART cash-flow detail table.

The default command is read-only.  ``--apply`` requires ``--approval-ref``;
startup and the backfill candidate builder never create this table.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

TABLE = "cash_flow_detail"
COLUMNS = (
    "stock_code", "year", "quarter", "report_type", "account_id", "label",
    "amount_ytd", "amount_3m", "rcept_no", "source",
    "amount_raw", "amount_cash_effect", "amount_raw_3m", "amount_cash_effect_3m",
    "category", "direction",
)

DDL = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
    id INTEGER PRIMARY KEY,
    stock_code TEXT NOT NULL,
    year INTEGER NOT NULL,
    quarter INTEGER NOT NULL,
    report_type TEXT NOT NULL,
    account_id TEXT NOT NULL,
    label TEXT NOT NULL,
    amount_ytd REAL,
    amount_3m REAL,
    rcept_no TEXT,
    source TEXT NOT NULL DEFAULT 'dart_cf_raw',
    amount_raw REAL,
    amount_cash_effect REAL,
    amount_raw_3m REAL,
    amount_cash_effect_3m REAL,
    category TEXT,
    direction TEXT,
    CONSTRAINT uq_cash_flow_detail_period_account
      UNIQUE (stock_code, year, quarter, report_type, account_id, label)
)
"""


def _columns(conn, table: str) -> set[str]:
    try:
        return {str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    except Exception:
        rows = conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name=?", (table,)
        ).fetchall()
        return {str(row[0]) for row in rows}


def plan(conn) -> dict:
    present = _columns(conn, TABLE)
    return {
        "mode": "dry-run",
        "db_writes": 0,
        "table": TABLE,
        "present": sorted(present & set(COLUMNS)),
        "missing": sorted(set(COLUMNS) - present) if present else list(COLUMNS),
        "table_present": bool(present),
    }


def apply_migration(conn, approval_ref: str) -> dict:
    approval_ref = str(approval_ref or "").strip()
    if not approval_ref:
        raise ValueError("--approval-ref is required with --apply")
    before = plan(conn)
    conn.execute(DDL)
    existing = _columns(conn, TABLE)
    for column in COLUMNS:
        if column not in existing:
            column_type = "TEXT" if column in {"category", "direction"} else "REAL"
            conn.execute(f"ALTER TABLE {TABLE} ADD COLUMN {column} {column_type}")
    conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_cash_flow_detail_code_period "
        f"ON {TABLE}(stock_code, year, quarter)"
    )
    conn.commit()
    after = plan(conn)
    return {
        "mode": "apply",
        "db_writes": 0 if before["table_present"] and not before["missing"] else 1,
        "approval_ref": approval_ref,
        "before": before,
        "after": after,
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
    parser.add_argument("--db-path", default="")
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
