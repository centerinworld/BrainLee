"""Add and backfill the ``data_source`` marker on financial/cash-flow ledgers.

Default execution is read-only.  ``--apply --approval-ref REF`` is required for
DDL or UPDATE statements; every target cash-flow row also passes the shared
``gate_cashflow_row`` check before the first write occurs.

결과(apply): verification/migration_datasource_YYYYMMDD_HHMMSS.json
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import uuid
from pathlib import Path

import data_write_gate
from db_compat import connect_primary_db


ROOT = Path(__file__).resolve().parent
VERIFY_DIR = Path(os.environ.get("MIGRATE_DATASOURCE_VERIFY_DIR", ROOT / "verification"))
_TABLES = ("financial_data", "cash_flow_data")
_CF_GATE_COLUMNS = (
    "operating_cf", "investing_cf", "financing_cf", "capex", "cash_end", "depreciation",
)


def log(msg):
    print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] {msg}")


def _table_columns(conn, table: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    columns = set()
    for row in rows:
        try:
            columns.add(str(row[1]))
        except (IndexError, TypeError):
            columns.add(str(row[0]))
    return columns


def _snapshot_match_sql(table: str, *, null_only: bool) -> str:
    source_clause = "t.data_source IS NULL AND " if null_only else ""
    return f"""
        SELECT COUNT(*)
        FROM {table} t
        WHERE {source_clause}(t.stock_code, t.year, t.quarter, t.is_annual, COALESCE(t.report_type, 'CFS')) IN (
            SELECT stock_code, year, quarter, is_annual, COALESCE(report_type, 'CFS')
            FROM financial_source_snapshot
            WHERE data_source = 'fnguide'
        )
    """


def _by_source(conn, table: str, has_source: bool) -> dict:
    if not has_source:
        row = conn.execute(
            f"SELECT COUNT(*), COUNT(DISTINCT stock_code) FROM {table}"
        ).fetchone()
        return {"unknown": {"records": int(row[0] or 0), "stocks": int(row[1] or 0)}}
    rows = conn.execute(f"""
        SELECT COALESCE(data_source,'unknown') AS src, COUNT(*) AS cnt,
               COUNT(DISTINCT stock_code) AS stocks
        FROM {table} GROUP BY 1
    """).fetchall()
    return {r[0]: {"records": int(r[1]), "stocks": int(r[2])} for r in rows}


def _cashflow_targets(conn, has_source: bool) -> list[dict]:
    source_select = "t.data_source" if has_source else "NULL"
    source_clause = "t.data_source IS NULL AND " if has_source else ""
    cf_select = ", ".join(f"t.{column}" for column in _CF_GATE_COLUMNS)
    rows = conn.execute(f"""
        SELECT t.id, t.stock_code, t.year, t.quarter, t.is_annual,
               COALESCE(t.report_type, 'CFS'), {source_select}, {cf_select}
        FROM cash_flow_data t
        WHERE {source_clause}(t.stock_code, t.year, t.quarter, t.is_annual, COALESCE(t.report_type, 'CFS')) IN (
            SELECT stock_code, year, quarter, is_annual, COALESCE(report_type, 'CFS')
            FROM financial_source_snapshot
            WHERE data_source = 'fnguide'
        )
        ORDER BY t.id
    """).fetchall()
    payloads = []
    for row in rows:
        values = {column: row[7 + i] for i, column in enumerate(_CF_GATE_COLUMNS)}
        payload = {
            "stock_code": str(row[1]), "year": row[2], "quarter": row[3],
            "is_annual": row[4], "report_type": row[5],
            "data_source": "fnguide", **values,
        }
        if row[6] is not None:
            payload["existing_data_source"] = row[6]
        payloads.append(payload)
    return payloads


def _is_postgres(conn) -> bool:
    paramstyle = str(getattr(conn, "paramstyle", "")).lower()
    module = str(type(conn).__module__).lower()
    return paramstyle in {"pyformat", "format"} or "psycopg" in module


def _has_data_fix_log(conn) -> bool:
    if _is_postgres(conn):
        return True
    try:
        return any(str(row[1]) == "data_fix_log" for row in conn.execute(
            "PRAGMA table_list"
        ).fetchall())
    except Exception:
        return False


def _write_run_audit(conn, *, run_id: str, rows_touched: int, approval_ref: str) -> None:
    """Record the apply run in the same transaction as the ledger changes."""
    sql = """
        INSERT INTO data_fix_log
            (fixed_at, table_name, scope, row_count, fix_rule,
             old_value_summary, new_value_summary, source, run_id)
        VALUES (CURRENT_TIMESTAMP, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT DO NOTHING
    """
    params = (
        "financial_data + cash_flow_data",
        "migrate_datasource",
        int(rows_touched),
        "mark NULL data_source as fnguide",
        "data_source=NULL",
        "data_source=fnguide",
        f"{Path(__file__).name}; approval_ref={approval_ref}",
        run_id,
    )
    if _is_postgres(conn):
        conn.execute(sql, params)
    else:
        conn.execute(sql.replace("%s", "?"), params)


def run(*, apply: bool = False, approval_ref: str | None = None) -> dict:
    mode = "apply" if apply else "dry-run"
    conn = connect_primary_db(timeout=60, readonly=not apply)
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    report = {
        "timestamp": timestamp, "mode": mode, "ok": True, "db_writes": 0,
        "approval_ref": approval_ref if apply else None, "steps": [],
    }
    run_id = str(uuid.uuid4()) if apply else None
    try:
        columns = {table: _table_columns(conn, table) for table in _TABLES}
        plans = {}
        for table in _TABLES:
            has_source = "data_source" in columns[table]
            plans[table] = {
                "add_column": not has_source,
                "targets": int(conn.execute(
                    _snapshot_match_sql(table, null_only=has_source)
                ).fetchone()[0]),
            }
        report["plan"] = plans

        if apply:
            ok, reason = data_write_gate.authorize_cashflow_apply(
                conn, path=__file__, apply=True, approval_ref=approval_ref,
            )
            if not ok:
                report.update(ok=False, reason=reason, gate_status=reason)
                return report

            # Gate every cash-flow target before DDL/UPDATE so a rejection cannot
            # leave a partially migrated ledger.
            cf_targets = _cashflow_targets(conn, "data_source" in columns["cash_flow_data"])
            for payload in cf_targets:
                ok, reason = data_write_gate.authorize_cashflow_apply(
                    conn, path=__file__, apply=True, approval_ref=approval_ref,
                    payload=payload, write_audit=False,
                )
                if not ok:
                    report.update(ok=False, reason=reason, gate_status=reason)
                    return report

            for table in _TABLES:
                if not plans[table]["add_column"]:
                    report["steps"].append({"step": f"alter_{table}", "result": "already_exists"})
                    continue
                conn.execute(f"ALTER TABLE {table} ADD COLUMN data_source TEXT")
                report["steps"].append({"step": f"alter_{table}", "result": "added"})

            fin_cur = conn.execute("""
                UPDATE financial_data
                SET data_source = 'fnguide'
                WHERE data_source IS NULL
                  AND (stock_code, year, quarter, is_annual, COALESCE(report_type, 'CFS')) IN (
                      SELECT stock_code, year, quarter, is_annual, COALESCE(report_type, 'CFS')
                      FROM financial_source_snapshot
                      WHERE data_source = 'fnguide'
                  )
            """)
            cf_cur = conn.execute("""
                UPDATE cash_flow_data
                SET data_source = 'fnguide'
                WHERE data_source IS NULL
                  AND (stock_code, year, quarter, is_annual, COALESCE(report_type, 'CFS')) IN (
                      SELECT stock_code, year, quarter, is_annual, COALESCE(report_type, 'CFS')
                      FROM financial_source_snapshot
                      WHERE data_source = 'fnguide'
                  )
            """)
            report["steps"].extend([
                {"step": "mark_financial_fnguide", "rows_marked": int(fin_cur.rowcount)},
                {"step": "mark_cashflow_fnguide", "rows_marked": int(cf_cur.rowcount)},
            ])
            rows_touched = int(fin_cur.rowcount) + int(cf_cur.rowcount)
            if _has_data_fix_log(conn):
                _write_run_audit(
                    conn, run_id=run_id, rows_touched=rows_touched,
                    approval_ref=approval_ref or "",
                )
                report["audit"] = {
                    "table": "data_fix_log", "run_id": run_id,
                    "rows_touched": rows_touched,
                    "approval_ref": approval_ref,
                }
            conn.commit()
            report["db_writes"] = rows_touched + sum(
                1 for p in plans.values() if p["add_column"]
            )
            columns = {table: _table_columns(conn, table) for table in _TABLES}

        stats = {table: _by_source(conn, table, "data_source" in columns[table]) for table in _TABLES}
        report["stats"] = {
            "financial_data_by_source": stats["financial_data"],
            "cash_flow_data_by_source": stats["cash_flow_data"],
        }
        if "data_source" in columns["financial_data"]:
            fn_null = conn.execute("""
                SELECT
                    SUM(CASE WHEN revenue IS NULL THEN 1 ELSE 0 END),
                    SUM(CASE WHEN operating_profit IS NULL THEN 1 ELSE 0 END),
                    SUM(CASE WHEN net_income IS NULL THEN 1 ELSE 0 END),
                    SUM(CASE WHEN total_assets IS NULL THEN 1 ELSE 0 END),
                    COUNT(*)
                FROM financial_data WHERE data_source = 'fnguide'
            """).fetchone()
            if fn_null:
                report["stats"]["fnguide_null_check"] = {
                    "total": int(fn_null[4] or 0), "rev_null": int(fn_null[0] or 0),
                    "op_null": int(fn_null[1] or 0), "ni_null": int(fn_null[2] or 0),
                    "asset_null": int(fn_null[3] or 0),
                }
    except Exception:
        if apply:
            conn.rollback()
        raise
    finally:
        conn.close()

    if apply:
        VERIFY_DIR.mkdir(parents=True, exist_ok=True)
        report_path = VERIFY_DIR / f"migration_datasource_{timestamp}.json"
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        report["report_path"] = str(report_path)
        log(f"완료! 리포트 저장: {report_path}")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="data_source marker migration (read-only by default)")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--approval-ref", default="")
    parser.add_argument("--dry-run", action="store_true", help="explicit read-only mode (default)")
    args = parser.parse_args(argv)
    if args.apply and args.dry_run:
        print(json.dumps({"ok": False, "reason": "APPLY_AND_DRY_RUN_CONFLICT"}, ensure_ascii=False))
        return 2
    if args.apply and not args.approval_ref.strip():
        print(json.dumps({"ok": False, "reason": "APPROVAL_REQUIRED"}, ensure_ascii=False))
        return 2
    result = run(apply=args.apply, approval_ref=args.approval_ref)
    print(json.dumps(result, ensure_ascii=False, default=str))
    if result.get("ok"):
        return 0
    # Any gate/authorization rejection is exit 3; an unexpected runtime error is 1.
    return 3 if result.get("gate_status") else 1


if __name__ == "__main__":
    sys.exit(main())
