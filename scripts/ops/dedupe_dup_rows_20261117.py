#!/usr/bin/env python3
"""Audit and, with explicit approval, deduplicate selected PostgreSQL tables.

This is intentionally PostgreSQL-only.  It never deletes a duplicate group if
any non-key value differs.  For fully identical groups it keeps the lowest
``ctid`` (the inspected authoritative models have no ``updated_at`` column).
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from db_compat import connect_primary_db  # noqa: E402
from config import IS_POSTGRES  # noqa: E402


TABLES: dict[str, tuple[str, ...]] = {
    "financial_data": ("stock_code", "year", "quarter", "is_annual", "report_type"),
    "cash_flow_data": ("stock_code", "year", "quarter", "is_annual", "report_type"),
    "dart_employee_count": ("stock_code", "year", "reprt_code", "acmtn_dscd"),
    "tenbagger_results": ("run_time", "stock_code"),
}
APPLY_TABLES = ('dart_employee_count', 'tenbagger_results')
BACKUP_SUFFIX = "_backup_dedupe_20261117"
ADVISORY_LOCK = 2026111701


def _ident(value: str) -> str:
    if not value.replace("_", "a").isalnum() or value[0].isdigit():
        raise ValueError(f"unsafe identifier: {value}")
    return '"' + value.replace('"', '""') + '"'


def _key_sql(keys: tuple[str, ...], alias: str = "t") -> str:
    return ", ".join(f"{alias}.{_ident(k)}" for k in keys)


def _value_expr(table: str, alias: str = "t") -> str:
    keys = TABLES[table]
    removed = ["id", *keys]
    remove_sql = ", ".join("'" + x.replace("'", "''") + "'" for x in removed)
    return f"to_jsonb({alias}) - ARRAY[{remove_sql}]"


def _stats_sql(table: str) -> str:
    keys = TABLES[table]
    key_group = _key_sql(keys)
    value_expr = _value_expr(table)
    return f"""
WITH groups AS MATERIALIZED (
    SELECT {key_group}, COUNT(*) AS row_count,
           COUNT(DISTINCT {value_expr}) AS value_versions
    FROM {_ident(table)} t
    GROUP BY {key_group}
    HAVING COUNT(*) > 1
)
SELECT COUNT(*) AS duplicate_groups,
       COALESCE(SUM(row_count - 1) FILTER (WHERE value_versions = 1), 0) AS rows_to_delete,
       COALESCE(SUM(row_count - 1), 0) AS excess_rows,
       COUNT(*) FILTER (WHERE value_versions > 1) AS differing_groups,
       COUNT(*) FILTER (WHERE value_versions = 1) AS identical_groups
FROM groups
"""


def _target_sql(table: str) -> str:
    """Return ctids to remove, excluding every group with differing values."""
    keys = TABLES[table]
    key_group = _key_sql(keys)
    key_match = " AND ".join(
        f"t.{_ident(k)} IS NOT DISTINCT FROM g.{_ident(k)}" for k in keys
    )
    value_expr = _value_expr(table)
    # ctid is the only physical tie-breaker available in the authoritative
    # schemas.  ORDER BY ctid keeps the lowest ctid and removes later copies.
    return f"""
WITH groups AS MATERIALIZED (
    SELECT {key_group}, COUNT(*) AS row_count,
           COUNT(DISTINCT {value_expr}) AS value_versions
    FROM {_ident(table)} t
    GROUP BY {key_group}
    HAVING COUNT(*) > 1 AND COUNT(DISTINCT {value_expr}) = 1
), ranked AS (
    SELECT t.ctid AS row_ctid,
           ROW_NUMBER() OVER (PARTITION BY {key_group} ORDER BY t.ctid) AS rn
    FROM {_ident(table)} t
    JOIN groups g ON {key_match}
)
SELECT row_ctid AS target_ctid FROM ranked WHERE rn > 1
"""


def _one(row: Any, name: str, index: int) -> Any:
    try:
        return row[name]
    except (KeyError, TypeError, IndexError):
        return row[index]


def inspect_table(conn: Any, table: str) -> dict[str, Any]:
    row = conn.execute(_stats_sql(table)).fetchone()
    values = {
        "duplicate_groups": int(_one(row, "duplicate_groups", 0) or 0),
        "rows_to_delete": int(_one(row, "rows_to_delete", 1) or 0),
        "excess_rows": int(_one(row, "excess_rows", 2) or 0),
        "differing_groups": int(_one(row, "differing_groups", 3) or 0),
        "identical_groups": int(_one(row, "identical_groups", 4) or 0),
    }
    return {
        "table": table,
        "natural_key": list(TABLES[table]),
        "duplicate_groups": values["duplicate_groups"],
        "rows_to_delete": values["rows_to_delete"],
        "excess_rows": values["excess_rows"],
        "duplicate_rows_differ_in_value": values["differing_groups"] > 0,
        "differing_groups": values["differing_groups"],
        "identical_groups": values["identical_groups"],
        "survivor_rule": "keep lowest ctid; no authoritative updated_at exists",
    }


def _table_exists(conn: Any) -> bool:
    row = conn.execute(
        "SELECT COUNT(*) FROM information_schema.tables "
        "WHERE table_schema=current_schema() AND table_name='data_fix_log'"
    ).fetchone()
    return bool(_one(row, "count", 0))


def apply_table(conn: Any, table: str, approval_ref: str, run_id: str) -> dict[str, Any]:
    backup = f"{table}{BACKUP_SUFFIX}"
    # A pre-existing fixed-name backup must not be silently reused or mixed.
    exists = conn.execute(
        "SELECT COUNT(*) FROM information_schema.tables "
        "WHERE table_schema=current_schema() AND table_name=%s", (backup,)
    ).fetchone()
    if bool(_one(exists, "count", 0)):
        raise RuntimeError(f"backup table already exists: {backup}")

    temp = f"_dedupe_targets_{table}_{uuid.uuid4().hex[:8]}"
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (ADVISORY_LOCK,))
    conn.execute(f'LOCK TABLE {_ident(table)} IN SHARE ROW EXCLUSIVE MODE')
    conn.execute(f"CREATE TEMP TABLE {_ident(temp)} ON COMMIT DROP AS {_target_sql(table)}")
    target_count = int(_one(conn.execute(f"SELECT COUNT(*) FROM {_ident(temp)}").fetchone(), "count", 0) or 0)
    conn.execute(
        f"CREATE TABLE {_ident(backup)} AS "
        f"SELECT t.* FROM {_ident(table)} t JOIN {_ident(temp)} d ON t.ctid=d.target_ctid"
    )
    deleted = conn.execute(
        f"DELETE FROM {_ident(table)} t USING {_ident(temp)} d WHERE t.ctid=d.target_ctid"
    ).rowcount
    backup_count = int(_one(conn.execute(f"SELECT COUNT(*) FROM {_ident(backup)}").fetchone(), "count", 0) or 0)
    remaining = int(_one(conn.execute(
        f"SELECT COUNT(*) FROM {_ident(table)} t JOIN {_ident(temp)} d ON t.ctid=d.target_ctid"
    ).fetchone(), "count", 0) or 0)
    if deleted != target_count or backup_count != target_count or remaining != 0:
        raise RuntimeError(
            f"readback mismatch {table}: target={target_count} deleted={deleted} "
            f"backup={backup_count} remaining={remaining}"
        )

    if _table_exists(conn):
        conn.execute(
            "INSERT INTO data_fix_log "
            "(table_name, scope, row_count, fix_rule, old_value_summary, "
            "new_value_summary, source, run_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            (table, "duplicate natural-key rows", deleted,
             "delete fully identical duplicates; keep lowest ctid",
             f"backup={backup}", "duplicates removed", approval_ref, run_id),
        )
    return {"table": table, "deleted": deleted, "backup_table": backup, "readback_remaining": remaining}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--approval-ref")
    args = parser.parse_args(argv)
    if args.apply and not args.approval_ref:
        parser.error("--apply requires --approval-ref")
    if not IS_POSTGRES:
        raise RuntimeError("dedupe_dup_rows_20261117.py requires PostgreSQL")

    conn = connect_primary_db(timeout=120, readonly=not args.apply)
    try:
        reports = [inspect_table(conn, table) for table in TABLES]
        result: dict[str, Any] = {
            "mode": "apply" if args.apply else "dry-run",
            "tables": reports,
            "skipped_report_only": ["financial_data", "cash_flow_data"],
            "db_writes": 0,
        }
        if args.apply:
            run_id = f"dedupe_dup_rows_20261117_{uuid.uuid4().hex[:10]}"
            # canonical_* tables reference financial_data/cash_flow_data ids via source_row_id.
            result["apply_results"] = [apply_table(conn, table, args.approval_ref, run_id) for table in APPLY_TABLES]
            conn.commit()
            result["db_writes"] = sum(x["deleted"] for x in result["apply_results"])
        print(json.dumps(result, ensure_ascii=False, default=str))
        print("VERDICT=" + ("APPLIED" if args.apply else "DRY_RUN_ONLY"))
        print("DONE")
        return 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
