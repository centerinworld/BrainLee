#!/usr/bin/env python3
"""Apply the reviewed P12 PostgreSQL correction plan, fail closed.

Dry-run is the default. ``--apply`` also requires a non-empty
``--approval-ref`` that identifies the owner's explicit approval. The script
updates only the 20 legacy validation flags; it never changes financial or
cash-flow ledger values.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLAN = ROOT / "research_outputs/financial_rereview_20261002/p12_postgres_correction_plan_20261018.csv"
BACKUP = "cf_validation_flags_backup_p12_20261018"
EXPECTED_ROWS = 20
sys.path.insert(0, str(ROOT))

from db_compat import connect_primary_db  # noqa: E402


def _number(value: str):
    return None if value == "" else float(value)


def _same_number(left, right, tolerance: float = 0.001) -> bool:
    if (left is None) != (right is None):
        return False
    return left is None or abs(float(left) - float(right)) <= tolerance


def _target(row: dict) -> dict:
    status = row["proposed_status"]
    if status == "CONFIRMED":
        dart_value = _number(row["confirmed_db_value"])
        fnguide_value = _number(row["confirmed_fnguide_value"])
        resolved_value = dart_value
    else:
        # Null flag_type rows use the legacy cash-flow convention: million KRW.
        current_dart = _number(row["current_dart_value"])
        current_fnguide = _number(row["current_fnguide_value"])
        dart_value = None if current_dart is None else current_dart / 1_000_000
        fnguide_value = None if current_fnguide is None else current_fnguide / 1_000_000
        resolved_value = None
    return {
        "status": status,
        "dart_value": dart_value,
        "fnguide_value": fnguide_value,
        "resolved_value": resolved_value,
        "ai_reasoning": f"P12 2026-10-18 재검증: {row['reason']}",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--approval-ref", default="")
    args = parser.parse_args()
    invalid_placeholders = {"<ref>", "ref", "todo", "tbd", "changeme"}
    approval_ref = args.approval_ref.strip()
    if args.apply and (not approval_ref or approval_ref.lower() in invalid_placeholders):
        print("REFUSED: --apply requires a real approval reference; placeholder values are not accepted")
        return 2

    plan = list(csv.DictReader(PLAN.open(encoding="utf-8")))
    if len(plan) != EXPECTED_ROWS or {row["proposed_status"] for row in plan} - {"CONFIRMED", "STRUCTURAL"}:
        print({"refused": "unexpected_plan_shape", "rows": len(plan)})
        return 2

    ids = [int(row["id"]) for row in plan]
    conn = connect_primary_db(timeout=300, readonly=not args.apply)
    cols = [
        row[0]
        for row in conn.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name='cf_validation_flags' "
            "ORDER BY ordinal_position"
        ).fetchall()
    ]
    live_rows = conn.execute(
        f"SELECT {','.join(cols)} FROM cf_validation_flags "
        f"WHERE id IN ({','.join('?' * len(ids))}) ORDER BY id",
        ids,
    ).fetchall()
    live = {int(row[0]): dict(zip(cols, row)) for row in live_rows}

    drift = []
    changes = []
    for row in plan:
        row_id = int(row["id"])
        old = live.get(row_id)
        if old is None:
            drift.append((row_id, "missing_live_row"))
            continue
        if str(old.get("status") or "").upper() != "AMBIGUOUS":
            drift.append((row_id, f"status={old.get('status')}"))
        for column, csv_column in (
            ("dart_value", "legacy_dart_value"),
            ("fnguide_value", "legacy_fnguide_value"),
            ("seibro_value", "legacy_seibro_value_million"),
        ):
            if not _same_number(old.get(column), _number(row[csv_column])):
                drift.append((row_id, f"{column}_changed"))
        changes.append((old, _target(row)))

    result = {
        "mode": "apply" if args.apply else "dry_run",
        "plan_rows": len(plan),
        "live_rows": len(live),
        "drift_count": len(drift),
        "drift_sample": drift[:20],
        "status_targets": {
            status: sum(target["status"] == status for _, target in changes)
            for status in ("CONFIRMED", "STRUCTURAL")
        },
        "ledger_rows_changed": 0,
    }
    if drift:
        print(json.dumps(result, ensure_ascii=False, default=str))
        conn.close()
        return 2
    if not args.apply:
        result["db_writes"] = 0
        print(json.dumps(result, ensure_ascii=False, default=str))
        conn.close()
        return 0

    now = datetime.now().isoformat(timespec="seconds")
    run_id = f"p12_postgres_correction_{datetime.now():%Y%m%d_%H%M%S}"
    try:
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS {BACKUP} "
            "(run_id TEXT, backed_up_at TEXT, row_json TEXT)"
        )
        conn.executemany(
            f"INSERT INTO {BACKUP} (run_id, backed_up_at, row_json) VALUES (?,?,?)",
            [
                (run_id, now, json.dumps(old, ensure_ascii=False, default=str))
                for old, _ in changes
            ],
        )
        for old, target in changes:
            conn.execute(
                "UPDATE cf_validation_flags SET dart_value=?, fnguide_value=?, "
                "status=?, resolved_value=?, resolved_at=?, ai_verdict=NULL, "
                "ai_reasoning=? WHERE id=? AND status='AMBIGUOUS'",
                (
                    target["dart_value"], target["fnguide_value"], target["status"],
                    target["resolved_value"], now, target["ai_reasoning"], old["id"],
                ),
            )
        conn.execute("SELECT setval('data_fix_log_id_seq',(SELECT MAX(id) FROM data_fix_log))")
        conn.execute(
            "INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,"
            "old_value_summary,new_value_summary,source,run_id) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                now, "cf_validation_flags", "P12 PostgreSQL residual 20 rows", len(changes),
                "absolute 2m field verification; current CFS source count; single-source fail-closed",
                "AMBIGUOUS=20",
                json.dumps(result["status_targets"], ensure_ascii=False),
                f"scripts/review/apply_p12_postgres_correction_plan_20261018.py; approval={args.approval_ref}",
                run_id,
            ),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    readback_rows = conn.execute(
        f"SELECT id,dart_value,fnguide_value,status,resolved_value,ai_reasoning "
        f"FROM cf_validation_flags WHERE id IN ({','.join('?' * len(ids))}) ORDER BY id",
        ids,
    ).fetchall()
    readback = {int(row[0]): row for row in readback_rows}
    mismatch = []
    for old, target in changes:
        got = readback.get(int(old["id"]))
        if (
            got is None
            or got[3] != target["status"]
            or not _same_number(got[1], target["dart_value"])
            or not _same_number(got[2], target["fnguide_value"])
            or not _same_number(got[4], target["resolved_value"])
            or got[5] != target["ai_reasoning"]
        ):
            mismatch.append(old["id"])
    result.update(
        {
            "db_writes": len(changes),
            "run_id": run_id,
            "backup_table": BACKUP,
            "readback_rows": len(readback),
            "readback_mismatch": mismatch,
            "pass": len(readback) == len(changes) and not mismatch,
        }
    )
    print(json.dumps(result, ensure_ascii=False, default=str))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
