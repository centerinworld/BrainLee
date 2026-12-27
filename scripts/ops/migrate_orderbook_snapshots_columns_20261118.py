"""Add only collector-required orderbook snapshot columns, dry-run by default."""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Any

COLLECTOR = Path(__file__).resolve().parents[2] / "collectors" / "kis_orderbook_daily.py"
TABLE = "orderbook_snapshots"
RUN_TABLE = "orderbook_collection_runs"
SNAPSHOT_INDEX = "uq_orderbook_snapshot_v1"
RUN_INDEX = "uq_orderbook_collection_runs_run_id"
_INSERT = re.compile(r"INSERT\s+INTO\s+orderbook_snapshots\s*\((.*?)\)\s*VALUES", re.I | re.S)
_TYPE_OVERRIDES = {
    "observed_at": "TIMESTAMPTZ", "observed_at_bucket": "TIMESTAMPTZ",
    "universe_asof": "DATE", "raw_json": "JSONB",
}
RUN_COLUMNS = {
    "run_id": "TEXT",
    "target_date": "DATE",
    "universe_run_id": "TEXT",
    "universe_asof": "DATE",
    "universe_count": "INTEGER",
    "complete_count": "INTEGER DEFAULT 0",
    "incomplete_count": "INTEGER DEFAULT 0",
    "retryable_failure_count": "INTEGER DEFAULT 0",
    "permanent_failure_count": "INTEGER DEFAULT 0",
}


def collector_insert_columns(path: Path = COLLECTOR) -> list[str]:
    match = _INSERT.search(path.read_text(encoding="utf-8"))
    if not match:
        raise RuntimeError(f"could not find orderbook INSERT in {path}")
    return [part.strip() for part in match.group(1).split(",") if part.strip()]


def _column_type(column: str) -> str:
    return _TYPE_OVERRIDES.get(column, "TEXT")


def missing_columns(conn: Any, columns: list[str]) -> list[str]:
    rows = conn.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = current_schema() AND table_name = %s",
        (TABLE,),
    ).fetchall()
    present = {str(row[0]) for row in rows}
    return [column for column in columns if column not in present]


def alter_statements(columns: list[str]) -> list[str]:
    return [f'ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS "{column}" {_column_type(column)}' for column in columns]


def _table_exists(conn: Any, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM information_schema.tables WHERE table_schema = current_schema() AND table_name = %s",
        (table,),
    ).fetchone()
    return bool(row)


def _columns(conn: Any, table: str) -> set[str]:
    rows = conn.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = current_schema() AND table_name = %s",
        (table,),
    ).fetchall()
    return {str(row[0]) for row in rows}


def _has_index(conn: Any, table: str, columns: list[str]) -> bool:
    rows = conn.execute(
        "SELECT indexdef FROM pg_indexes WHERE schemaname = current_schema() AND tablename = %s",
        (table,),
    ).fetchall()
    wanted = ", ".join(columns)
    return any(wanted in str(row[0]).replace('"', '') for row in rows)


def _run_create() -> str:
    return (f"CREATE TABLE IF NOT EXISTS {RUN_TABLE} ("
            "run_id TEXT PRIMARY KEY, target_date DATE NOT NULL, universe_run_id TEXT NOT NULL, "
            "universe_asof DATE NOT NULL, universe_count INTEGER NOT NULL, "
            "complete_count INTEGER NOT NULL DEFAULT 0, incomplete_count INTEGER NOT NULL DEFAULT 0, "
            "retryable_failure_count INTEGER NOT NULL DEFAULT 0, "
            "permanent_failure_count INTEGER NOT NULL DEFAULT 0, "
            "created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP)")


def migrate(conn: Any, *, approval_ref: str | None = None) -> dict[str, Any]:
    columns = collector_insert_columns()
    missing = missing_columns(conn, columns)
    snapshot_index_exists = _has_index(conn, TABLE, ["stock_code", "observed_at_bucket", "source", "schema_version"])
    run_exists = _table_exists(conn, RUN_TABLE)
    run_missing = sorted(set(RUN_COLUMNS) - _columns(conn, RUN_TABLE)) if run_exists else list(RUN_COLUMNS)
    run_index_exists = _has_index(conn, RUN_TABLE, ["run_id"]) if run_exists else False
    statements = alter_statements(missing)
    if not snapshot_index_exists:
        statements.append(f"CREATE UNIQUE INDEX IF NOT EXISTS {SNAPSHOT_INDEX} ON {TABLE}(stock_code, observed_at_bucket, source, schema_version)")
    if not run_exists:
        statements.append(_run_create())
    else:
        statements.extend(f'ALTER TABLE {RUN_TABLE} ADD COLUMN IF NOT EXISTS "{c}" {RUN_COLUMNS[c]}' for c in run_missing)
    if not run_index_exists:
        statements.append(f"CREATE UNIQUE INDEX IF NOT EXISTS {RUN_INDEX} ON {RUN_TABLE}(run_id)")
    if approval_ref is None:
        return {"dry_run": True, "table": TABLE, "missing_columns": missing,
                "snapshot_unique_index_exists": snapshot_index_exists,
                "run_table": {"exists": run_exists, "missing_columns": run_missing,
                               "unique_run_id_index_exists": run_index_exists},
                "statements": statements}
    if not approval_ref.strip():
        raise ValueError("approval_ref must be non-empty")
    try:
        for statement in statements:
            conn.execute(statement)
        remaining = missing_columns(conn, columns)
        if remaining:
            raise RuntimeError(f"readback found missing columns: {remaining}")
        if not _has_index(conn, TABLE, ["stock_code", "observed_at_bucket", "source", "schema_version"]):
            raise RuntimeError("readback found missing snapshot unique index")
        if not _table_exists(conn, RUN_TABLE) or _columns(conn, RUN_TABLE) < set(RUN_COLUMNS):
            raise RuntimeError("readback found incomplete orderbook_collection_runs")
        if not _has_index(conn, RUN_TABLE, ["run_id"]):
            raise RuntimeError("readback found missing run_id unique index")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"applied": True, "approval_ref": approval_ref, "table": TABLE, "added_columns": missing}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--approval-ref")
    args = parser.parse_args(argv)
    if args.apply and not args.approval_ref:
        parser.error("--apply requires --approval-ref")
    from db_compat import connect_primary_db
    conn = connect_primary_db()
    try:
        print(migrate(conn, approval_ref=args.approval_ref if args.apply else None))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
