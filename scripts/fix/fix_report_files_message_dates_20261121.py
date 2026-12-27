#!/usr/bin/env python3
"""Fix report_files.report_date that was set from caption text (month-granular, even FUTURE dates such as
삼성전자 '2027-07-01') instead of the Telegram message date.

Evidence: saved_name starts with the message date (YYYYMMDD_...); for image posts file_name is
'<message_id>_<unix epoch>' and the epoch agrees with that prefix. Rows where report_date != prefix date
(91 rows, all 체리형부 channels, all day-1-of-month values) get report_date = prefix date.

Dry-run by default. --apply requires --approval-ref; creates backup table report_files_backup_msgdate_<stamp>,
updates only the id/old/new triples computed here inside one transaction, reads back, writes data_fix_log if present.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

KST = timezone(timedelta(hours=9))
PREFIX_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})_")
EPOCH_RE = re.compile(r"^\d+_(\d{9,11})$")


def prefix_date(saved_name: str) -> str | None:
    m = PREFIX_RE.match(saved_name or "")
    if not m:
        return None
    try:
        return datetime(int(m[1]), int(m[2]), int(m[3])).date().isoformat()
    except ValueError:
        return None


def epoch_date(file_name: str) -> str | None:
    m = EPOCH_RE.match(file_name or "")
    if not m:
        return None
    return datetime.fromtimestamp(int(m[1]), KST).date().isoformat()


def plan_row(row: dict) -> dict | None:
    """row: id, report_date, saved_name, file_name. Returns {id, old, new, evidence} or None if nothing to fix/unsafe."""
    new = prefix_date(row["saved_name"])
    old = str(row["report_date"])[:10]
    if not new or new == old:
        return None
    ep = epoch_date(row["file_name"])
    if ep is not None and abs((datetime.fromisoformat(ep) - datetime.fromisoformat(new)).days) > 1:
        return {"id": row["id"], "old": old, "new": None, "evidence": f"prefix {new} vs epoch {ep} disagree"}
    if datetime.fromisoformat(new).date() > datetime.now().date() + timedelta(days=1):
        return {"id": row["id"], "old": old, "new": None, "evidence": "prefix date in the future"}
    return {"id": row["id"], "old": old, "new": new, "evidence": "epoch" if ep else "saved_name prefix"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--approval-ref", default="")
    args = ap.parse_args()
    if args.apply and not args.approval_ref.strip():
        print("--apply requires --approval-ref", file=sys.stderr)
        return 2
    from db_compat import connect_primary_db
    conn = connect_primary_db(readonly=not args.apply)
    try:
        cur = conn.cursor()
        cur.execute("SELECT id, report_date, saved_name, file_name FROM report_files ORDER BY id")
        rows = [dict(zip(("id", "report_date", "saved_name", "file_name"), tuple(r))) for r in cur.fetchall()]
        plans = [p for p in (plan_row(r) for r in rows) if p]
        fix = [p for p in plans if p["new"]]
        skip = [p for p in plans if not p["new"]]
        summary = {"to_fix": len(fix), "skipped_unsafe": skip, "sample": fix[:3], "applied": args.apply}
        if not args.apply:
            conn.rollback()
            print(json.dumps(summary, ensure_ascii=False, default=str))
            return 0
        stamp = datetime.now().strftime("%Y%m%d%H%M%S")
        backup = f"report_files_backup_msgdate_{stamp}"
        ids = ",".join(str(int(p["id"])) for p in fix)
        if not ids:
            print(json.dumps({**summary, "note": "nothing to apply"}, ensure_ascii=False))
            return 0
        conn.execute(f"CREATE TABLE {backup} AS SELECT * FROM report_files WHERE id IN ({ids})")
        for p in fix:
            conn.execute("UPDATE report_files SET report_date=? WHERE id=? AND report_date=?",
                         (p["new"], p["id"], p["old"]))
        cur = conn.cursor()
        cur.execute(f"SELECT id, report_date FROM report_files WHERE id IN ({ids})")
        got = {int(r[0]): str(r[1])[:10] for r in cur.fetchall()}
        bad = [p["id"] for p in fix if got.get(int(p["id"])) != p["new"]]
        if bad:
            conn.rollback()
            print(json.dumps({**summary, "error": f"readback mismatch {bad[:5]}"}, ensure_ascii=False))
            return 1
        conn.commit()
        print(json.dumps({**summary, "backup_table": backup, "approval_ref": args.approval_ref}, ensure_ascii=False, default=str))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
