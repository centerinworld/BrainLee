"""Dry-run and approved migration for exact duplicates in dart_major_holders."""
# MIGFIX bundle pin target: keep this migration payload reviewable and stable.
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[2]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

TABLE = "dart_major_holders"
KEY_COLUMNS = (
    "stock_code", "rcept_no", "repror", "stkqy", "stkrt",
    "ctr_stkqy", "ctr_stkrt", "report_tp", "stk_diff", "rt_diff",
)
KEY_SQL = ", ".join(KEY_COLUMNS)
INDEX_NAME = "ux_dart_major_holders_natural_key_20261125"


def _row_value(row, key, index=0):
    try:
        return row[key]
    except (KeyError, TypeError, IndexError):
        return row[index]


def dry_run(conn) -> dict:
    before = conn.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone()[0]
    groups = conn.execute(
        f"SELECT {KEY_SQL}, COUNT(*) AS duplicate_count "
        f"FROM {TABLE} GROUP BY {KEY_SQL} HAVING COUNT(*) > 1 "
        "ORDER BY duplicate_count DESC"
    ).fetchall()
    top10 = conn.execute(
        f"SELECT grouped.stock_code, SUM(grouped.duplicate_count - 1) AS removable_rows "
        f"FROM (SELECT {KEY_SQL}, COUNT(*) AS duplicate_count FROM {TABLE} "
        f"GROUP BY {KEY_SQL} HAVING COUNT(*) > 1) AS grouped "
        "GROUP BY grouped.stock_code ORDER BY removable_rows DESC, grouped.stock_code LIMIT 10"
    ).fetchall()
    return {
        "mode": "dry-run",
        "table": TABLE,
        "rows_before": before,
        "duplicate_groups": len(groups),
        "rows_after": before - sum(int(_row_value(row, "duplicate_count", len(KEY_COLUMNS))) - 1 for row in groups),
        "top_10_stocks": [
            {"stock_code": _row_value(row, "stock_code"),
             "removable_rows": int(_row_value(row, "removable_rows", 1))}
            for row in top10
        ],
        "db_writes": 0,
    }


def _index_sql(conn) -> str:
    server_version = None
    try:
        server_version = int(conn.execute("SHOW server_version_num").fetchone()[0])
    except Exception:
        pass
    if server_version is not None and server_version >= 150000:
        return f"CREATE UNIQUE INDEX {INDEX_NAME} ON {TABLE} ({KEY_SQL}) NULLS NOT DISTINCT"
    if server_version is not None:
        # PostgreSQL < 15 needs a typed expression index to make NULLs collide.
        text_cols = ("stock_code", "rcept_no", "repror", "report_tp")
        numeric_cols = tuple(c for c in KEY_COLUMNS if c not in text_cols)
        expressions = [f"COALESCE({c}, '__NULL__')" for c in text_cols]
        expressions += [f"COALESCE({c}, -1e308)" for c in numeric_cols]
        return f"CREATE UNIQUE INDEX {INDEX_NAME} ON {TABLE} ({', '.join(expressions)})"
    return f"CREATE UNIQUE INDEX {INDEX_NAME} ON {TABLE} ({KEY_SQL})"


def apply(conn) -> dict:
    result = dry_run(conn)
    conn.execute(f"CREATE TABLE IF NOT EXISTS {TABLE}_backup_20261125 AS SELECT * FROM {TABLE}")
    conn.execute(
        f"DELETE FROM {TABLE} AS doomed WHERE doomed.id NOT IN "
        f"(SELECT MIN(kept.id) FROM {TABLE} AS kept GROUP BY {KEY_SQL})"
    )
    conn.execute(_index_sql(conn))
    conn.execute(
        "INSERT INTO data_fix_log "
        "(fixed_at, table_name, scope, row_count, fix_rule, old_value_summary, "
        "new_value_summary, source, run_id) "
        "VALUES (CURRENT_TIMESTAMP, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            TABLE,
            "exact natural-key duplicates",
            result["rows_before"] - result["rows_after"],
            "dedup_exact_rows",
            json.dumps({"rows_before": result["rows_before"]}),
            json.dumps({"rows_after": result["rows_after"]}),
            __file__,
            "dedup_dart_major_holders_20261125",
        ),
    )
    conn.commit()
    result.update({"mode": "apply", "db_writes": 1})
    return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="backup, dedupe, index, and log")
    args = parser.parse_args(argv)
    from db_compat import connect_primary_db
    conn = connect_primary_db(timeout=60, readonly=not args.apply)
    try:
        result = apply(conn) if args.apply else dry_run(conn)
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
