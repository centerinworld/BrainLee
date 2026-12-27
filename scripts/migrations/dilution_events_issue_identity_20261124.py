"""DILDUP issue identity migration.

Dry-run is the default and is read-only.  ``--apply`` is intentionally an
explicit approval gate: it creates a full backup, writes the supersession
ledger, and records the operation in ``data_fix_log``.
"""
# MIGFIX bundle pin target: keep this migration payload reviewable and stable.

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
from config import IS_POSTGRES
from scripts.dilution_event_relation import ensure_current_view

CORRECTION_RE = re.compile(r"정정|발행조건확정")
DDL_COLUMNS = {
    "issue_key": "TEXT",
    "original_rcept_no": "TEXT",
    "superseded_by": "TEXT",
    "is_current": "INTEGER NOT NULL DEFAULT 1",
    "supersede_reason": "TEXT",
}


def _rows(conn):
    return conn.execute(
        """SELECT id, stock_code, event_type, disclosed_at, rcept_no,
                  issue_amount, conversion_price, put_option_date, report_nm
           FROM dilution_events ORDER BY stock_code, event_type, disclosed_at, id"""
    ).fetchall()


def _day(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _same(a, b):
    if a is None or b is None:
        return False
    try:
        return abs(float(a) - float(b)) <= max(1.0, abs(float(a)) * 0.00001)
    except (TypeError, ValueError):
        return str(a) == str(b)


def _key(row):
    # rcept_no is evidence identity, not issue identity.  Different DART
    # notices for the same terms/date are exact duplicates for product use.
    return "|".join(str(row[i] or "") for i in (1, 2, 3, 5, 6, 7))


def plan(conn):
    rows = _rows(conn)
    actions = []
    current = {r[0]: True for r in rows}
    # Exact duplicates are deterministic: retain the newest ledger row.
    groups = {}
    for row in rows:
        groups.setdefault(_key(row), []).append(row)
    for group in groups.values():
        for old, new in zip(group, group[1:]):
            actions.append((old[0], new[0], "exact_duplicate"))
            current[old[0]] = False

    # Corrections/final terms are resolved with indexes in one ordered pass.
    # Each index stores the newest prior row for its identity; no correction
    # performs a scan over prior rows (O(n) total planning time).
    latest_by_terms = {}
    latest_by_put_date = {}
    for row in rows:
        stock_type = (row[1], row[2])
        row_day = _day(row[3])
        if CORRECTION_RE.search(str(row[8] or "")) and current.get(row[0], True):
            candidate = latest_by_terms.get((stock_type, row[5], row[7]))
            if candidate is None:
                candidate = latest_by_put_date.get((stock_type, row[7]))
            candidate_day = _day(candidate[3]) if candidate is not None else None
            in_window = (candidate_day is not None and row_day is not None and
                         0 < (row_day - candidate_day).days <= 120)
            if candidate is not None and in_window and current.get(candidate[0], True):
                actions.append((candidate[0], row[0], "correction_supersedes"))
                current[candidate[0]] = False
        if current.get(row[0], True):
            latest_by_terms[(stock_type, row[5], row[7])] = row
            latest_by_put_date[(stock_type, row[7])] = row

    before = len(rows)
    superseded = len({a[0] for a in actions})
    by_id = {r[0]: r for r in rows}
    sampled = []
    seen = set()
    for old_id, new_id, reason in actions:
        group = (old_id, new_id)
        if group not in seen:
            sampled.append({"old": list(by_id[old_id]), "new": list(by_id[new_id]), "reason": reason})
            seen.add(group)
    # The reported incident is a mandatory review sample, even if it is not
    # among the first twenty rows in stock-code order.
    for item in sampled[:20]:
        if item["old"][1] == "172670" or item["new"][1] == "172670":
            break
    else:
        for old_id, new_id, reason in actions:
            if by_id[old_id][1] == "172670" or by_id[new_id][1] == "172670":
                sampled.insert(0, {"old": list(by_id[old_id]), "new": list(by_id[new_id]), "reason": reason})
                break
    return {"mode": "dry-run", "before_rows": before,
            "after_current_rows": before - superseded,
            "superseded_rows": superseded, "actions": actions,
            "sample_groups": sampled[:20]}


def _columns(conn):
    if IS_POSTGRES and not isinstance(conn, sqlite3.Connection):
        return {r[0] for r in conn.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema=current_schema() AND table_name='dilution_events'"
        ).fetchall()}
    try:
        return {r[1] for r in conn.execute("PRAGMA table_info(dilution_events)").fetchall()}
    except Exception:
        return {r[0] for r in conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name='dilution_events'"
        ).fetchall()}


def apply(conn, result):
    cols = _columns(conn)
    postgres = IS_POSTGRES and not isinstance(conn, sqlite3.Connection)
    if not postgres:
        try:
            conn.execute("PRAGMA table_info(dilution_events)").fetchall()
        except Exception:
            postgres = True
            try:
                conn.rollback()
            except Exception:
                pass
    for name, typ in DDL_COLUMNS.items():
        if name not in cols:
            conn.execute(f"ALTER TABLE dilution_events ADD COLUMN {name} {typ}")
    conn.execute("CREATE TABLE IF NOT EXISTS dilution_events_backup_dilview4_20261128 AS SELECT * FROM dilution_events")
    for old_id, new_id, reason in result["actions"]:
        params = (str(new_id), reason, old_id)
        conn.execute("UPDATE dilution_events SET is_current=0, superseded_by=?, supersede_reason=? WHERE id=?" if not postgres else
                     "UPDATE dilution_events SET is_current=0, superseded_by=%s, supersede_reason=%s WHERE id=%s", params)
        conn.execute(
            ("""UPDATE dilution_events
               SET original_rcept_no=COALESCE(original_rcept_no,
                   (SELECT rcept_no FROM dilution_events WHERE id=?))
               WHERE id=?""" if not postgres else
             """UPDATE dilution_events
               SET original_rcept_no=COALESCE(original_rcept_no,
                   (SELECT rcept_no FROM dilution_events WHERE id=%s))
               WHERE id=%s"""), (old_id, new_id))
    conn.execute("UPDATE dilution_events SET is_current=COALESCE(is_current,1)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_dilution_current ON dilution_events(stock_code, disclosed_at, is_current)")
    ensure_current_view(conn)
    run_id = "dilution_events_issue_identity_20261124"
    if postgres:
        conn.execute("""INSERT INTO data_fix_log
            (fixed_at, table_name, scope, row_count, fix_rule, source, run_id)
            VALUES (CURRENT_TIMESTAMP, %s, %s, %s, %s, %s, %s)""",
            ("dilution_events", "issue identity supersession", len(result["actions"]),
             "mark exact duplicates/corrections superseded; retain newest current row",
             "scripts/migrations/dilution_events_issue_identity_20261124.py", run_id))
    else:
        conn.execute("""CREATE TABLE IF NOT EXISTS data_fix_log
            (fix_name TEXT PRIMARY KEY, applied_at TEXT, details TEXT)""")
        conn.execute("""INSERT INTO data_fix_log(fix_name, applied_at, details)
                        VALUES (?,?,?)
                        ON CONFLICT(fix_name) DO UPDATE SET applied_at=excluded.applied_at,
                        details=excluded.details""",
                     (run_id, datetime.now(timezone.utc).isoformat(),
                      json.dumps({"superseded": len(result["actions"])}, ensure_ascii=False)))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    conn = connect_primary_db(timeout=60, readonly=not args.apply)
    try:
        result = plan(conn)
        result["mode"] = "apply" if args.apply else "dry-run"
        if args.apply:
            apply(conn, result)
            conn.commit()
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
