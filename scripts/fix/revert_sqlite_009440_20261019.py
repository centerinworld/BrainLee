#!/usr/bin/env python3
"""Safely restore the legacy SQLite 009440 row from its existing backup.

This is an isolated legacy ``stock.db`` repair. PostgreSQL is the production
store and is never touched here. The command is read-only by default; a write
requires ``--apply`` and an explicit approval reference.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parents[2] / "stock.db"
BACKUP_TABLE = "financial_data_backup_repair_009440_repair_009440_dart_20261018_215915"
FD_ROW_ID = 35291
STOCK_CODE = "009440"
YEAR = 2024
QUARTER = 0
REPORT_TYPE = "CFS"
AUDIT_TABLE = "audit_009440_restore_20261019"
IDENTITY_COLUMNS = ("id", "stock_code", "year", "quarter", "is_annual", "report_type")


def _same(left: object, right: object, tolerance: float = 1.0) -> bool:
    if left is None or right is None:
        return left is right
    return abs(float(left) - float(right)) <= tolerance


def _row_dict(row: sqlite3.Row | None) -> dict[str, object] | None:
    return None if row is None else {key: row[key] for key in row.keys()}


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')}


def _require_columns(conn: sqlite3.Connection, table: str, required: set[str]) -> None:
    missing = sorted(required - _table_columns(conn, table))
    if missing:
        raise RuntimeError(f"{table}: missing required columns: {', '.join(missing)}")


def _open_db(path: Path, apply: bool) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path)) if apply else sqlite3.connect(
        f"file:{path.resolve()}?mode=ro", uri=True
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _load_state(conn: sqlite3.Connection, backup_table: str) -> dict[str, object]:
    _require_columns(conn, "financial_data", set(IDENTITY_COLUMNS) | {"net_income"})
    _require_columns(
        conn,
        "canonical_financial_data",
        {"id", "stock_code", "year", "quarter", "is_annual", "report_type", "net_income", "source_row_id"},
    )
    _require_columns(conn, backup_table, set(IDENTITY_COLUMNS) | {"net_income"})
    fd = conn.execute(
        "SELECT id, stock_code, year, quarter, is_annual, report_type, net_income "
        "FROM financial_data WHERE id=?", (FD_ROW_ID,)
    ).fetchone()
    canonical = conn.execute(
        "SELECT id, stock_code, year, quarter, is_annual, report_type, net_income, source_row_id "
        "FROM canonical_financial_data WHERE stock_code=? AND year=? AND quarter=? "
        "AND is_annual=1 AND report_type=?", (STOCK_CODE, YEAR, QUARTER, REPORT_TYPE)
    ).fetchone()
    backup = conn.execute(
        f'SELECT id, stock_code, year, quarter, is_annual, report_type, net_income FROM "{backup_table}" WHERE id=?',
        (FD_ROW_ID,),
    ).fetchone()
    return {"fd": fd, "canonical": canonical, "backup": backup}


def _validate(state: dict[str, object]) -> tuple[float, str]:
    fd, canonical, backup = state["fd"], state["canonical"], state["backup"]
    if fd is None or canonical is None or backup is None:
        raise RuntimeError("required financial_data, canonical, or backup row is missing")
    expected = {"id": FD_ROW_ID, "stock_code": STOCK_CODE, "year": YEAR, "quarter": QUARTER, "is_annual": 1, "report_type": REPORT_TYPE}
    for key, value in expected.items():
        if fd[key] != value or backup[key] != value:
            raise RuntimeError(f"identity mismatch for {key}: fd={fd[key]!r}, backup={backup[key]!r}")
    if any(canonical[key] != value for key, value in expected.items() if key != "id"):
        raise RuntimeError("canonical identity mismatch")
    if canonical["source_row_id"] not in (None, FD_ROW_ID):
        raise RuntimeError(f"canonical source_row_id mismatch: {canonical['source_row_id']!r}")
    restore_value = backup["net_income"]
    if restore_value is None or not _same(restore_value, 42_173_000_000.0):
        raise RuntimeError(f"unexpected backup value: {restore_value!r}")
    wrong_value = -4_984_549_580.0
    for label, current in (("financial_data", fd["net_income"]), ("canonical", canonical["net_income"])):
        if current is None or (not _same(current, wrong_value) and not _same(current, restore_value)):
            raise RuntimeError(f"unexpected {label} current value: {current!r}")
    status = "already_restored" if _same(fd["net_income"], restore_value) and _same(canonical["net_income"], restore_value) else "restore_needed"
    return float(restore_value), status


def _create_audit_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {AUDIT_TABLE} (run_id TEXT PRIMARY KEY, approved_basis TEXT NOT NULL, "
        "created_at TEXT NOT NULL, fd_before_json TEXT NOT NULL, canonical_before_json TEXT NOT NULL, "
        "backup_before_json TEXT NOT NULL, restore_value REAL NOT NULL)"
    )


def _apply(conn: sqlite3.Connection, state: dict[str, object], restore_value: float, approval_ref: str) -> str:
    run_id = f"sqlite_009440_restore_20261019_{uuid.uuid4().hex[:12]}"
    _create_audit_table(conn)
    conn.execute(
        f"INSERT INTO {AUDIT_TABLE} VALUES (?, ?, ?, ?, ?, ?, ?)",
        (run_id, approval_ref, datetime.now(timezone.utc).isoformat(),
         json.dumps(_row_dict(state["fd"]), sort_keys=True, default=str),
         json.dumps(_row_dict(state["canonical"]), sort_keys=True, default=str),
         json.dumps(_row_dict(state["backup"]), sort_keys=True, default=str), restore_value),
    )
    conn.execute("UPDATE financial_data SET net_income=? WHERE id=?", (restore_value, FD_ROW_ID))
    conn.execute(
        "UPDATE canonical_financial_data SET net_income=?, source_row_id=? WHERE stock_code=? AND year=? "
        "AND quarter=? AND is_annual=1 AND report_type=?",
        (restore_value, FD_ROW_ID, STOCK_CODE, YEAR, QUARTER, REPORT_TYPE),
    )
    conn.commit()
    return run_id


def _readback(conn: sqlite3.Connection, restore_value: float, backup_table: str) -> None:
    state = _load_state(conn, backup_table)
    if not _same(state["fd"]["net_income"], restore_value) or not _same(state["canonical"]["net_income"], restore_value):
        raise RuntimeError("readback value mismatch")
    if state["canonical"]["source_row_id"] != FD_ROW_ID:
        raise RuntimeError("readback source_row_id mismatch")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--approval-ref")
    parser.add_argument("--db", type=Path, default=DB_PATH, help=argparse.SUPPRESS)
    parser.add_argument("--backup-table", default=BACKUP_TABLE, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.apply and not args.approval_ref:
        print("REFUSED: --apply requires --approval-ref", file=sys.stderr)
        return 2
    conn = _open_db(args.db, args.apply)
    try:
        state = _load_state(conn, args.backup_table)
        restore_value, status = _validate(state)
        print(f"database={args.db}")
        print(f"financial_data_current={state['fd']['net_income']}")
        print(f"canonical_current={state['canonical']['net_income']}")
        print(f"backup_value={restore_value}")
        print(f"verdict={status}")
        if status == "already_restored":
            return 0
        if not args.apply:
            print("DRY-RUN: no SQLite writes")
            return 0
        run_id = _apply(conn, state, restore_value, args.approval_ref)
        _readback(conn, restore_value, args.backup_table)
        print(f"apply_pass=true run_id={run_id}")
        return 0
    except Exception as exc:
        if args.apply:
            conn.rollback()
        print(f"FATAL: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
