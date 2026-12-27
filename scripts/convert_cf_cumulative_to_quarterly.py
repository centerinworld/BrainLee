"""Convert reported YTD cash-flow rows into standalone quarterly fields.

Rules (fail closed):
  * Q1 = reported Q1 YTD;
  * Q2/Q3 are derived only when the immediately preceding YTD row exists;
  * Q4 is copied only from an explicit non-annual quarter-4 source row;
  * annual rows are validation evidence only, never a Q4 fallback or INSERT;
  * every operation is keyed by ``report_type`` so CFS and OFS never merge.

Default execution is read-only.  ``--apply --approval-ref REF`` is required for
backup/DDL/UPDATE statements, and every planned row passes the shared
``gate_cashflow_row`` check before the first write.

실행:
    python3 scripts/convert_cf_cumulative_to_quarterly.py --dry-run
    python3 scripts/convert_cf_cumulative_to_quarterly.py --apply --approval-ref REF
    python3 scripts/convert_cf_cumulative_to_quarterly.py --years 2020-2025
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import data_write_gate
from db_compat import connect_primary_db

logger = logging.getLogger(__name__)
DB_PATH = Path(__file__).resolve().parent.parent / "stock.db"

CUMULATIVE_RATIO_MAX = 1.05
VERIFY_TOLERANCE = 0.02

CF_COLS = ["operating_cf", "investing_cf", "financing_cf", "capex"]
# CapEx is deliberately excluded from this generic cumulative converter.  Its
# stored ``capex`` column has historical policy variants (PPE components,
# capitalised borrowing costs, and leases), so subtracting it as if it were the
# DART YTD PPE account can create a plausible but incorrect ``capex_q``.  The
# DART-specific capex writer is the owner of that field.
CONVERSION_COLS = ["operating_cf", "investing_cf", "financing_cf"]
Q_COLS = [f"{c}_q" for c in CF_COLS]
_DATA_SOURCE = "cashflow_q_conversion"


def col_exists(cur, table, col) -> bool:
    cur.execute(f"PRAGMA table_info({table})")
    return any(r[1] == col for r in cur.fetchall())


def _table_exists(cur, table: str) -> bool:
    return cur.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone() is not None


def step_1_backup(conn, run_id: str | None = None) -> str:
    """Create the apply-time backup table."""
    run_id = run_id or datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    backup_name = f"cash_flow_data_backup_{run_id}"
    cur = conn.cursor()
    suffix = 0
    while _table_exists(cur, backup_name):
        suffix += 1
        backup_name = f"cash_flow_data_backup_{run_id}_{suffix}"
    cur.execute(f"CREATE TABLE {backup_name} AS SELECT * FROM cash_flow_data")
    conn.commit()
    n = cur.execute(f"SELECT COUNT(*) FROM {backup_name}").fetchone()[0]
    logger.info(f"[1단계] 백업 생성: {backup_name} ({n:,}행)")
    return backup_name


def _record_conversion_log(conn, *, run_id: str, backup_name: str,
                           changed_row_ids: list[int]) -> bool:
    """Record the backup and changed row ids when the shared log is available."""
    cur = conn.cursor()
    if not _table_exists(cur, "data_fix_log"):
        return False
    scope = f"backup={backup_name}; changed_row_ids={','.join(map(str, changed_row_ids))}"
    cur.execute(
        "INSERT INTO data_fix_log "
        "(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,"
        "new_value_summary,source,run_id) VALUES (CURRENT_TIMESTAMP,?,?,?,?,?,?,?,?)",
        ("cash_flow_data", scope, len(changed_row_ids),
         "cash-flow cumulative-to-quarterly conversion", backup_name,
         scope, _DATA_SOURCE, run_id),
    )
    return True


def step_2_add_columns(conn, dry_run: bool = False) -> list[str]:
    """Add storage columns in apply mode; report missing columns in dry-run."""
    cur = conn.cursor()
    missing = []
    for col in Q_COLS + ["value_type"]:
        if col_exists(cur, "cash_flow_data", col):
            logger.info(f"[2단계] 컬럼 존재: cash_flow_data.{col} (스킵)")
            continue
        missing.append(col)
        if dry_run:
            logger.info(f"[2단계] 컬럼 추가 예정: cash_flow_data.{col}")
            continue
        ddl = "VARCHAR(20)" if col == "value_type" else "REAL"
        cur.execute(f"ALTER TABLE cash_flow_data ADD COLUMN {col} {ddl}")
        logger.info(f"[2단계] 컬럼 추가: cash_flow_data.{col}")
    if missing and not dry_run:
        conn.commit()
    return missing


def _is_cumulative(q1, q2, q3, yr) -> bool:
    """Accept YTD rows; annual is optional and never a Q4 input."""
    if None in (q1, q2, q3):
        return False
    if yr is None:
        return True
    if yr == 0:
        return False
    return abs(q3) <= abs(yr) * CUMULATIVE_RATIO_MAX


def _gate_payload(*, code, year, quarter, report_type, base, q_values):
    payload = {
        "stock_code": code, "year": year, "quarter": quarter, "is_annual": 0,
        "report_type": report_type, "data_source": _DATA_SOURCE,
    }
    payload.update({field: base.get(field) for field in CF_COLS})
    payload.update(q_values)
    return payload


def build_conversion_plan(conn, year_from: int, year_to: int) -> dict:
    """Read-only conversion plan.  It never creates a row for a missing period."""
    cur = conn.cursor()
    rows = cur.execute("""
        WITH cf AS (
            SELECT stock_code, year, COALESCE(report_type,'CFS') AS report_type,
                MAX(CASE WHEN quarter=1 AND is_annual=0 THEN id END) AS q1_id,
                MAX(CASE WHEN quarter=1 AND is_annual=0 THEN operating_cf END) AS q1_op,
                MAX(CASE WHEN quarter=1 AND is_annual=0 THEN investing_cf END) AS q1_inv,
                MAX(CASE WHEN quarter=1 AND is_annual=0 THEN financing_cf END) AS q1_fin,
                MAX(CASE WHEN quarter=1 AND is_annual=0 THEN capex END) AS q1_cap,
                MAX(CASE WHEN quarter=2 AND is_annual=0 THEN id END) AS q2_id,
                MAX(CASE WHEN quarter=2 AND is_annual=0 THEN operating_cf END) AS q2_op,
                MAX(CASE WHEN quarter=2 AND is_annual=0 THEN investing_cf END) AS q2_inv,
                MAX(CASE WHEN quarter=2 AND is_annual=0 THEN financing_cf END) AS q2_fin,
                MAX(CASE WHEN quarter=2 AND is_annual=0 THEN capex END) AS q2_cap,
                MAX(CASE WHEN quarter=3 AND is_annual=0 THEN id END) AS q3_id,
                MAX(CASE WHEN quarter=3 AND is_annual=0 THEN operating_cf END) AS q3_op,
                MAX(CASE WHEN quarter=3 AND is_annual=0 THEN investing_cf END) AS q3_inv,
                MAX(CASE WHEN quarter=3 AND is_annual=0 THEN financing_cf END) AS q3_fin,
                MAX(CASE WHEN quarter=3 AND is_annual=0 THEN capex END) AS q3_cap,
                MAX(CASE WHEN is_annual=1 THEN operating_cf END) AS yr_op
            FROM cash_flow_data
            WHERE year BETWEEN ? AND ?
            GROUP BY stock_code, year, COALESCE(report_type,'CFS')
        )
        SELECT * FROM cf
        WHERE q1_op IS NOT NULL AND q2_op IS NOT NULL
          AND q3_op IS NOT NULL
        ORDER BY stock_code, year, report_type
    """, (year_from, year_to)).fetchall()

    quarter_updates = []
    q4_source_updates = []
    covered_q1_ids = set()
    skipped_not_cumulative = 0
    skipped_no_prior = 0
    groups = 0

    for row in rows:
        (code, year, report_type, q1_id,
         q1_op, q1_inv, q1_fin, q1_cap, q2_id,
         q2_op, q2_inv, q2_fin, q2_cap, q3_id,
         q3_op, q3_inv, q3_fin, q3_cap, yr_op) = row
        if not _is_cumulative(q1_op, q2_op, q3_op, yr_op):
            skipped_not_cumulative += 1
            continue
        groups += 1
        by_quarter = {
            1: (q1_id, {"operating_cf": q1_op, "investing_cf": q1_inv,
                        "financing_cf": q1_fin, "capex": q1_cap}),
            2: (q2_id, {"operating_cf": q2_op, "investing_cf": q2_inv,
                        "financing_cf": q2_fin, "capex": q2_cap}),
            3: (q3_id, {"operating_cf": q3_op, "investing_cf": q3_inv,
                        "financing_cf": q3_fin, "capex": q3_cap}),
        }
        for quarter in (1, 2, 3):
            row_id, current = by_quarter[quarter]
            if row_id is None:
                continue
            prior = by_quarter[quarter - 1][1] if quarter in (2, 3) else None
            if quarter in (2, 3) and prior is None:
                skipped_no_prior += 1
                continue
            q_values = {}
            existing_q = dict(zip(Q_COLS, cur.execute(
                "SELECT operating_cf_q, investing_cf_q, financing_cf_q, capex_q "
                "FROM cash_flow_data WHERE id=?", (row_id,)
            ).fetchone()))
            for field in CONVERSION_COLS:
                value = current.get(field)
                if value is None or existing_q[f"{field}_q"] is not None:
                    continue
                if quarter == 1:
                    q_values[f"{field}_q"] = value
                else:
                    previous = prior.get(field)
                    if previous is not None:
                        q_values[f"{field}_q"] = value - previous
            if not q_values:
                continue
            value_type = "q1_standalone" if quarter == 1 else "cumulative→derived"
            quarter_updates.append({
                "kind": "quarter", "row_id": int(row_id), "stock_code": code,
                "year": year, "quarter": quarter, "report_type": report_type,
                "updates": {**q_values, "value_type": value_type},
                "payload": _gate_payload(
                    code=code, year=year, quarter=quarter, report_type=report_type,
                    base=current, q_values=q_values,
                ),
            })
            if quarter == 1:
                covered_q1_ids.add(int(row_id))

    # Explicit Q4 rows only.  The annual row is not read here.
    q4_rows = cur.execute("""
        SELECT id, stock_code, year, COALESCE(report_type,'CFS'),
               operating_cf, investing_cf, financing_cf, capex,
               operating_cf_q, investing_cf_q, financing_cf_q, capex_q
        FROM cash_flow_data
        WHERE year BETWEEN ? AND ? AND quarter=4 AND is_annual=0
          AND (operating_cf IS NOT NULL OR investing_cf IS NOT NULL
               OR financing_cf IS NOT NULL OR capex IS NOT NULL)
        ORDER BY stock_code, year, report_type, id
    """, (year_from, year_to)).fetchall()
    for (row_id, code, year, report_type, op, inv, fin, cap,
         op_q, inv_q, fin_q, cap_q) in q4_rows:
        base = {"operating_cf": op, "investing_cf": inv, "financing_cf": fin, "capex": cap}
        prior_q = {"operating_cf_q": op_q, "investing_cf_q": inv_q,
                   "financing_cf_q": fin_q, "capex_q": cap_q}
        q_values = {}
        for field in CONVERSION_COLS:
            if prior_q[f"{field}_q"] is None and base[field] is not None:
                q_values[f"{field}_q"] = base[field]
        if not q_values:
            continue
        q4_source_updates.append({
            "kind": "q4_source", "row_id": int(row_id), "stock_code": code,
            "year": year, "quarter": 4, "report_type": report_type,
            "updates": {**q_values, "value_type": "q4_source"},
            "payload": _gate_payload(
                code=code, year=year, quarter=4, report_type=report_type,
                base=base, q_values=q_values,
            ),
        })

    # Latest Q1-only rows are valid without Q2/Q3/annual.  They cannot already
    # be covered by the cumulative group plan above.
    q1_rows = cur.execute("""
        SELECT id, stock_code, year, COALESCE(report_type,'CFS'),
               operating_cf, investing_cf, financing_cf, capex
        FROM cash_flow_data
        WHERE year BETWEEN ? AND ? AND quarter=1 AND is_annual=0
          AND operating_cf IS NOT NULL AND operating_cf_q IS NULL
        ORDER BY stock_code, year, report_type, id
    """, (year_from, year_to)).fetchall()
    q1_standalone = []
    for row_id, code, year, report_type, op, inv, fin, cap in q1_rows:
        if int(row_id) in covered_q1_ids:
            continue
        base = {"operating_cf": op, "investing_cf": inv, "financing_cf": fin, "capex": cap}
        q_values = {f"{field}_q": value for field, value in base.items()
                    if field in CONVERSION_COLS and value is not None}
        if not q_values:
            continue
        q1_standalone.append({
            "kind": "q1_standalone", "row_id": int(row_id), "stock_code": code,
            "year": year, "quarter": 1, "report_type": report_type,
            "updates": {**q_values, "value_type": "q1_standalone"},
            "payload": _gate_payload(
                code=code, year=year, quarter=1, report_type=report_type,
                base=base, q_values=q_values,
            ),
        })

    return {
        "groups": groups,
        "quarter_updates": quarter_updates,
        "q4_source_updates": q4_source_updates,
        "q1_standalone": q1_standalone,
        "skipped_not_cumulative": skipped_not_cumulative,
        "skipped_no_prior": skipped_no_prior,
        "q4_inserted": 0,
    }


def _authorize_plan(conn, plan: dict, approval_ref: str | None) -> tuple[bool, str]:
    items = plan["quarter_updates"] + plan["q4_source_updates"] + plan["q1_standalone"]
    for item in items:
        ok, reason = data_write_gate.authorize_cashflow_apply(
            conn, path=__file__, apply=True, approval_ref=approval_ref,
            payload=item["payload"], write_audit=False,
        )
        if not ok:
            return False, reason
    return True, "OK"


def apply_conversion_plan(conn, plan: dict) -> dict:
    """Execute an already-authorized plan.  No INSERT and no annual fallback."""
    cur = conn.cursor()
    updated = 0
    q4_updated = 0
    q1_standalone_updated = 0
    changed_row_ids = []
    for item in plan["quarter_updates"]:
        columns = sorted(item["updates"])
        sql = f"UPDATE cash_flow_data SET {', '.join(f'{col}=?' for col in columns)} WHERE id=?"
        cur.execute(sql, [item["updates"][col] for col in columns] + [item["row_id"]])
        updated += int(cur.rowcount)
        if cur.rowcount:
            changed_row_ids.append(item["row_id"])
    for item in plan["q4_source_updates"]:
        columns = sorted(item["updates"])
        sql = f"UPDATE cash_flow_data SET {', '.join(f'{col}=?' for col in columns)} WHERE id=?"
        cur.execute(sql, [item["updates"][col] for col in columns] + [item["row_id"]])
        q4_updated += int(cur.rowcount)
        if cur.rowcount:
            changed_row_ids.append(item["row_id"])
    for item in plan["q1_standalone"]:
        columns = sorted(item["updates"])
        sql = f"UPDATE cash_flow_data SET {', '.join(f'{col}=?' for col in columns)} WHERE id=?"
        cur.execute(sql, [item["updates"][col] for col in columns] + [item["row_id"]])
        q1_standalone_updated += int(cur.rowcount)
        if cur.rowcount:
            changed_row_ids.append(item["row_id"])
    return {
        "quarter_rows_updated": updated,
        "q4_explicit_rows_updated": q4_updated,
        "q1_standalone_rows_updated": q1_standalone_updated,
        "changed_row_ids": changed_row_ids,
    }


def _summary(plan: dict, *, mode: str) -> dict:
    return {
        "mode": mode,
        "converted_groups": plan["groups"],
        "planned_quarter_updates": len(plan["quarter_updates"]),
        "planned_q4_explicit_updates": len(plan["q4_source_updates"]),
        "planned_q1_standalone_updates": len(plan["q1_standalone"]),
        "skipped_not_cumulative": plan["skipped_not_cumulative"],
        "skipped_no_prior": plan["skipped_no_prior"],
        "q4_inserted": 0,
        "cfS_ofs_separated": True,
    }


def limit_conversion_plan(plan: dict, limit: int | None) -> dict:
    """Return a deterministic prefix of the row plan for owner batching."""
    if limit is None:
        return plan
    if limit < 1:
        raise ValueError("--limit must be a positive integer")
    keys = ("quarter_updates", "q4_source_updates", "q1_standalone")
    remaining = limit
    limited = dict(plan)
    for key in keys:
        limited[key] = plan[key][:remaining]
        remaining -= len(limited[key])
    return limited


def step_3_convert(conn, year_from: int, year_to: int, dry_run: bool,
                   approval_ref: str | None = None) -> dict:
    """Compatibility entrypoint for the quarterly conversion plan."""
    plan = build_conversion_plan(conn, year_from, year_to)
    summary = _summary(plan, mode="dry-run" if dry_run else "apply")
    if dry_run:
        return summary
    ok, reason = data_write_gate.authorize_cashflow_apply(
        conn, path=__file__, apply=True, approval_ref=approval_ref,
    )
    if not ok:
        return {**summary, "ok": False, "reason": reason}
    ok, reason = _authorize_plan(conn, plan, approval_ref)
    if not ok:
        return {**summary, "ok": False, "reason": reason}
    summary.update(apply_conversion_plan(conn, plan))
    conn.commit()
    return {**summary, "ok": True}


def step_3b_convert_q1_standalone(conn, year_from: int, year_to: int, dry_run: bool,
                                  approval_ref: str | None = None) -> dict:
    """Compatibility wrapper; Q1-only conversion is part of the common plan."""
    plan = build_conversion_plan(conn, year_from, year_to)
    if dry_run:
        return {"q1_standalone_converted": len(plan["q1_standalone"]), "db_writes": 0}
    ok, reason = data_write_gate.authorize_cashflow_apply(
        conn, path=__file__, apply=True, approval_ref=approval_ref,
    )
    if not ok:
        return {"q1_standalone_converted": 0, "ok": False, "reason": reason}
    ok, reason = _authorize_plan(conn, plan, approval_ref)
    if not ok:
        return {"q1_standalone_converted": 0, "ok": False, "reason": reason}
    result = apply_conversion_plan(conn, plan)
    conn.commit()
    return {"q1_standalone_converted": result["q1_standalone_rows_updated"], "ok": True}


def step_4_validate(conn) -> dict:
    """Validate only explicit/complete Q1-Q4 rows; annual is the comparison."""
    cur = conn.cursor()
    rows = cur.execute("""
        WITH cf AS (
            SELECT stock_code, year, COALESCE(report_type,'CFS') AS report_type,
                MAX(CASE WHEN quarter=1 AND is_annual=0 THEN operating_cf_q END) AS d1,
                MAX(CASE WHEN quarter=2 AND is_annual=0 THEN operating_cf_q END) AS d2,
                MAX(CASE WHEN quarter=3 AND is_annual=0 THEN operating_cf_q END) AS d3,
                MAX(CASE WHEN quarter=4 AND is_annual=0 THEN operating_cf_q END) AS d4,
                MAX(CASE WHEN is_annual=1                THEN operating_cf END) AS yr
            FROM cash_flow_data
            GROUP BY stock_code, year, COALESCE(report_type,'CFS')
        )
        SELECT
            COUNT(*) AS rows_with_q,
            SUM(CASE WHEN ABS((d1+d2+d3+d4) - yr) <= ABS(yr)*? THEN 1 ELSE 0 END) AS within_tolerance
        FROM cf
        WHERE d1 IS NOT NULL AND d2 IS NOT NULL AND d3 IS NOT NULL AND d4 IS NOT NULL AND yr IS NOT NULL
    """, (VERIFY_TOLERANCE,)).fetchone()
    return {"rows_with_q_values": rows[0], "within_2pct": rows[1]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="cash-flow YTD-to-quarterly conversion (read-only by default)")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--approval-ref", default="")
    parser.add_argument("--dry-run", action="store_true", help="explicit read-only mode (default)")
    parser.add_argument("--years", default="2020-2025", help="형식: 2020-2025")
    parser.add_argument("--limit", type=int, default=None, help="최대 업데이트 행 수")
    parser.add_argument("--no-backup", action="store_true", help="지원하지 않음: apply는 항상 백업을 만든다")
    args = parser.parse_args(argv)
    if args.apply and os.getenv("OWNER_APPLY_TOKEN") != "YES-" + date.today().strftime("%Y%m%d"):
        print("REFUSED: --apply reason=OWNER_APPLY_TOKEN must equal YES-$(date +%Y%m%d)")
        return 2
    if args.apply and args.dry_run:
        print("REFUSED: --apply and --dry-run are mutually exclusive")
        return 2
    if args.apply and not args.approval_ref.strip():
        print("REFUSED: --apply requires --approval-ref")
        return 2
    if args.apply and args.no_backup:
        print("REFUSED: --apply always requires the pre-conversion backup")
        return 2

    try:
        yf, yt = (int(x) for x in args.years.split("-"))
    except ValueError:
        print("REFUSED: --years must be YYYY-YYYY")
        return 2
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    apply = bool(args.apply)

    conn = connect_primary_db(timeout=60, readonly=not apply)
    try:
        missing_columns = step_2_add_columns(conn, dry_run=True)
        plan = build_conversion_plan(conn, yf, yt)
        plan = limit_conversion_plan(plan, args.limit)
        summary = _summary(plan, mode="apply" if apply else "dry-run")
        summary.update({"years": [yf, yt], "missing_columns": missing_columns})
        if not apply:
            summary["db_writes"] = 0
            print(summary)
            return 0

        # Authorize every planned row before backup/DDL.  A rejection therefore
        # leaves both the ledger and the backup namespace untouched.
        ok, reason = data_write_gate.authorize_cashflow_apply(
            conn, path=__file__, apply=True, approval_ref=args.approval_ref,
        )
        if not ok:
            print({**summary, "ok": False, "reason": reason})
            return 3
        ok, reason = _authorize_plan(conn, plan, args.approval_ref)
        if not ok:
            print({**summary, "ok": False, "reason": reason})
            return 3

        run_id = datetime.now(timezone.utc).strftime("cf_conversion_%Y%m%d_%H%M%S_%f")
        backup_name = step_1_backup(conn, run_id)
        step_2_add_columns(conn, dry_run=False)
        result = apply_conversion_plan(conn, plan)
        _record_conversion_log(
            conn, run_id=run_id, backup_name=backup_name,
            changed_row_ids=result["changed_row_ids"],
        )
        conn.commit()
        validation = step_4_validate(conn)
        summary.update(result)
        summary.update({
            "ok": True,
            "db_writes": result["quarter_rows_updated"]
            + result["q4_explicit_rows_updated"]
            + result["q1_standalone_rows_updated"],
            "validation": validation,
        })
        print(summary)
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
