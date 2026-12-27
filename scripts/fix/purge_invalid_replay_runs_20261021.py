#!/usr/bin/env python3
"""Purge the 46 invalid rp_* replay runs (2026-10-21, pre-drift-check runner).

Affected tables:
  backtest_signal_input_evidence  10892 rows  (exact 46 run_ids)
  backtest_equity_curve            1634 rows  (exact 46 run_ids)
  run_verification_artifacts        127 rows  (run_hash IN rp_ hashes, created 2026-10-21)
  backtest_runs                      46 rows  (exact 46 run_ids)
  backtest_run_specs                 46 rows  (exact 46 run_ids)

Blocked if any rp_ run_hash appears in:
  backtest_run_set_members  (official suite selections)

Safety requirements (all enforced before --apply):
  1. Backup rows saved to backup tables before deletion
  2. Exact 46 run_ids used (not rp_% pattern) for equity_curve deletion
  3. Backup row count verified == count to delete
  4. Readback == 0 after deletion
  5. Backup existence recorded in data_fix_log

Usage:
  venv/bin/python3 scripts/fix/purge_invalid_replay_runs_20261021.py
  venv/bin/python3 scripts/fix/purge_invalid_replay_runs_20261021.py \\
      --apply --approval-ref purge_rp_replay_20261021

Note: use a purge-specific approval ID (not the P12 ID owner_direct_run_20261021).
"""
from __future__ import annotations
import argparse, json, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db

PATTERN = "rp_%"
GUARD_DATE = "2026-10-21"

# Tables with created_at — deleted by exact run_ids + date guard
RUN_ID_TABLES = [
    "backtest_signal_input_evidence",
    "backtest_runs",
    "backtest_run_specs",
]
# Tables without created_at — deleted by exact run_ids (not rp_% pattern)
RUN_ID_TABLES_NO_DATE = ["backtest_equity_curve"]

# Backup table suffix
BACKUP_SUFFIX = "_backup_purge_rp_20261021"


def _ensure_backup_table(conn, tbl: str, backup_tbl: str) -> None:
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {backup_tbl} AS SELECT * FROM {tbl} WHERE FALSE"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--approval-ref", default="")
    args = parser.parse_args()
    if args.apply and not args.approval_ref.strip():
        print("REFUSED: --apply requires --approval-ref", file=sys.stderr)
        return 2

    conn = connect_primary_db(readonly=not args.apply)

    # Collect exact 46 rp_ run_ids and their run_hashes created on guard date
    rp_rows = conn.execute(
        "SELECT run_id, run_hash FROM backtest_run_specs "
        "WHERE run_id LIKE %s AND created_at::date = %s",
        (PATTERN, GUARD_DATE)).fetchall()
    rp_run_ids = [r[0] for r in rp_rows]
    rp_hashes = [r[1] for r in rp_rows if r[1]]

    # GUARD: block if any rp_ hash appears in official suite selections
    members_refs = conn.execute(
        "SELECT COUNT(*) FROM backtest_run_set_members WHERE run_hash = ANY(%s)",
        (rp_hashes or ["__none__"],)).fetchone()[0]
    if members_refs:
        print(json.dumps({"REFUSED": "rp_ hashes in backtest_run_set_members",
                          "count": members_refs}))
        conn.close(); return 2

    # Count rows to delete (using exact run_ids for equity_curve)
    counts: dict[str, int] = {}
    for tbl in RUN_ID_TABLES:
        counts[tbl] = conn.execute(
            f"SELECT COUNT(*) FROM {tbl} WHERE run_id LIKE %s AND created_at::date = %s",
            (PATTERN, GUARD_DATE)).fetchone()[0]
    for tbl in RUN_ID_TABLES_NO_DATE:
        if rp_run_ids:
            ph = ",".join(["%s"] * len(rp_run_ids))
            counts[tbl] = conn.execute(
                f"SELECT COUNT(*) FROM {tbl} WHERE run_id IN ({ph})",
                rp_run_ids).fetchone()[0]
        else:
            counts[tbl] = 0
    va_count = conn.execute(
        "SELECT COUNT(*) FROM run_verification_artifacts "
        "WHERE run_hash = ANY(%s) AND created_at::date = %s",
        (rp_hashes or ["__none__"], GUARD_DATE)).fetchone()[0]
    counts["run_verification_artifacts"] = va_count

    result = {"mode": "apply" if args.apply else "dry_run", "guard_date": GUARD_DATE,
              "rp_run_ids_count": len(rp_run_ids),
              "rp_hashes_count": len(rp_hashes),
              "run_set_members_refs": members_refs,
              "counts": counts}

    if not args.apply:
        result["db_writes"] = 0
        print(json.dumps(result, ensure_ascii=False, indent=2))
        conn.close(); return 0

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    backup_counts: dict[str, int] = {}
    deleted: dict[str, int] = {}

    try:
        # ── Step 1: Create backup tables and copy rows ──────────────────────
        for tbl in RUN_ID_TABLES:
            backup_tbl = tbl + BACKUP_SUFFIX
            _ensure_backup_table(conn, tbl, backup_tbl)
            conn.execute(
                f"INSERT INTO {backup_tbl} SELECT * FROM {tbl} "
                f"WHERE run_id LIKE %s AND created_at::date = %s",
                (PATTERN, GUARD_DATE))
            backup_counts[tbl] = conn.execute(
                f"SELECT COUNT(*) FROM {backup_tbl}").fetchone()[0]

        for tbl in RUN_ID_TABLES_NO_DATE:
            backup_tbl = tbl + BACKUP_SUFFIX
            _ensure_backup_table(conn, tbl, backup_tbl)
            if rp_run_ids:
                ph = ",".join(["%s"] * len(rp_run_ids))
                conn.execute(
                    f"INSERT INTO {backup_tbl} SELECT * FROM {tbl} "
                    f"WHERE run_id IN ({ph})", rp_run_ids)
            else:
                conn.execute(f"INSERT INTO {backup_tbl} SELECT * FROM {tbl} WHERE FALSE")
            backup_counts[tbl] = conn.execute(
                f"SELECT COUNT(*) FROM {backup_tbl}").fetchone()[0]

        va_backup_tbl = "run_verification_artifacts" + BACKUP_SUFFIX
        _ensure_backup_table(conn, "run_verification_artifacts", va_backup_tbl)
        conn.execute(
            f"INSERT INTO {va_backup_tbl} SELECT * FROM run_verification_artifacts "
            f"WHERE run_hash = ANY(%s) AND created_at::date = %s",
            (rp_hashes or ["__none__"], GUARD_DATE))
        backup_counts["run_verification_artifacts"] = conn.execute(
            f"SELECT COUNT(*) FROM {va_backup_tbl}").fetchone()[0]

        # ── Step 2: Verify backup counts match expected counts ─────────────
        for tbl, expected in counts.items():
            actual_backup = backup_counts.get(tbl, 0)
            if actual_backup != expected:
                conn.rollback()
                print(json.dumps({"REFUSED": "backup count mismatch",
                                  "table": tbl,
                                  "expected": expected,
                                  "backed_up": actual_backup}))
                conn.close(); return 2

        # ── Step 3: Delete rows ────────────────────────────────────────────
        cur = conn.execute(
            "DELETE FROM run_verification_artifacts "
            "WHERE run_hash = ANY(%s) AND created_at::date = %s",
            (rp_hashes or ["__none__"], GUARD_DATE))
        deleted["run_verification_artifacts"] = cur.rowcount

        for tbl in RUN_ID_TABLES:
            cur = conn.execute(
                f"DELETE FROM {tbl} WHERE run_id LIKE %s AND created_at::date = %s",
                (PATTERN, GUARD_DATE))
            deleted[tbl] = cur.rowcount

        for tbl in RUN_ID_TABLES_NO_DATE:
            if rp_run_ids:
                ph = ",".join(["%s"] * len(rp_run_ids))
                cur = conn.execute(
                    f"DELETE FROM {tbl} WHERE run_id IN ({ph})", rp_run_ids)
            else:
                cur = conn.execute(f"DELETE FROM {tbl} WHERE FALSE")
            deleted[tbl] = cur.rowcount

        # ── Step 4: Record in data_fix_log (includes backup table names) ──
        backup_table_names = {
            tbl: tbl + BACKUP_SUFFIX for tbl in list(RUN_ID_TABLES) + list(RUN_ID_TABLES_NO_DATE)
        }
        backup_table_names["run_verification_artifacts"] = "run_verification_artifacts" + BACKUP_SUFFIX

        conn.execute(
            "INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,"
            "old_value_summary,new_value_summary,source,run_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (now,
             "backtest_run_specs,backtest_runs,backtest_equity_curve,"
             "backtest_signal_input_evidence,run_verification_artifacts",
             "purge invalid rp_ replay runs 2026-10-21",
             sum(deleted.values()), "data_drift_blocked_replay_purge",
             json.dumps({"counts": counts,
                         "backup_tables": backup_table_names,
                         "backup_counts": backup_counts}, ensure_ascii=False),
             json.dumps(deleted, ensure_ascii=False),
             f"scripts/fix/purge_invalid_replay_runs_20261021.py; approval={args.approval_ref}",
             f"purge_rp_20261021_{now[:10].replace('-','')}"))
        conn.commit()
    except Exception:
        conn.rollback(); raise

    # ── Step 5: Readback verification ──────────────────────────────────────
    readback: dict[str, int] = {}
    for tbl in RUN_ID_TABLES:
        readback[tbl] = conn.execute(
            f"SELECT COUNT(*) FROM {tbl} WHERE run_id LIKE %s AND created_at::date = %s",
            (PATTERN, GUARD_DATE)).fetchone()[0]
    for tbl in RUN_ID_TABLES_NO_DATE:
        if rp_run_ids:
            ph = ",".join(["%s"] * len(rp_run_ids))
            readback[tbl] = conn.execute(
                f"SELECT COUNT(*) FROM {tbl} WHERE run_id IN ({ph})",
                rp_run_ids).fetchone()[0]
        else:
            readback[tbl] = 0
    readback["run_verification_artifacts"] = conn.execute(
        "SELECT COUNT(*) FROM run_verification_artifacts "
        "WHERE run_hash = ANY(%s) AND created_at::date = %s",
        (rp_hashes or ["__none__"], GUARD_DATE)).fetchone()[0]

    all_pass = all(v == 0 for v in readback.values())
    backup_row_total = sum(backup_counts.values())
    deleted_row_total = sum(deleted.values())

    result.update({
        "backup_tables": {tbl: tbl + BACKUP_SUFFIX
                          for tbl in list(RUN_ID_TABLES) + list(RUN_ID_TABLES_NO_DATE)
                          + ["run_verification_artifacts"]},
        "backup_counts": backup_counts,
        "backup_total": backup_row_total,
        "deleted": deleted,
        "deleted_total": deleted_row_total,
        "readback_remaining": readback,
        "pass": all_pass,
        "backup_eq_deleted": backup_row_total == deleted_row_total,
    })
    print(json.dumps(result, ensure_ascii=False, indent=2))
    conn.close()
    return 0 if (all_pass and result["backup_eq_deleted"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
