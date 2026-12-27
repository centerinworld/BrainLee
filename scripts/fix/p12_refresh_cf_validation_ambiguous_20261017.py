#!/usr/bin/env python3
"""Audit P12 status in live PostgreSQL; obsolete automatic apply is disabled.

The former script read and wrote ``stock.db`` even though PostgreSQL is the
primary store. It also promoted rows with a 10% relative tolerance, which is
incompatible with the current 2,000,000 KRW absolute verification tolerance.
Its reported ``AMBIGUOUS=1`` result therefore is not production evidence.

This replacement is deliberately read-only. It keeps the old path so handoff
commands cannot silently mutate the wrong database.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from db_compat import connect_primary_db, primary_database_label  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--csv", action="store_true", help="Retained only for CLI compatibility")
    args = parser.parse_args()

    if args.apply:
        print(
            "REFUSED: the previous P12 classifier used stock.db and a 10% "
            "tolerance. Rebuild a field-level PostgreSQL plan under the "
            "2,000,000 KRW absolute rule before any apply."
        )
        return 2

    with connect_primary_db(readonly=True) as conn:
        rows = conn.execute(
            "SELECT flag_type, status, COUNT(*) FROM cf_validation_flags "
            "GROUP BY flag_type, status ORDER BY flag_type NULLS LAST, status"
        ).fetchall()
        total = conn.execute("SELECT COUNT(*) FROM cf_validation_flags").fetchone()[0]
        ambiguous = conn.execute(
            "SELECT COUNT(*) FROM cf_validation_flags WHERE status='AMBIGUOUS'"
        ).fetchone()[0]
        backups = conn.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema='public' AND table_name LIKE 'cf_validation_flags_backup_p12%' "
            "ORDER BY table_name"
        ).fetchall()

    print("database", primary_database_label())
    print("total", total)
    print("ambiguous", ambiguous)
    print("p12_backup_tables", [row[0] for row in backups])
    for row in rows:
        print(tuple(row))
    print("verdict", "PRIMARY_STATE_CHANGED_WITHOUT_P12_BACKUP_OR_FIX_LOG")
    if args.csv:
        print("csv_not_emitted: classification must be rebuilt from live field-level evidence")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
