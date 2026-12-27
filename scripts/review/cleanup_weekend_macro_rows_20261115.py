#!/usr/bin/env python3
"""Plan or (separately approved) remove non-stock weekend macro rows.

Dry-run is the default and uses a read-only PostgreSQL connection.  The target
predicate intentionally excludes every six-digit numeric Korean stock code.
``--apply`` requires both an explicit approval reference and
``CLEANUP_LIVE_APPROVED=1``; it backs up rows, deletes only the planned rows,
logs the operation, and verifies that the rows are gone.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402

APPROVAL_ENV = "CLEANUP_LIVE_APPROVED"
FIELDS = ("id", "stock_code", "date", "open", "high", "low", "close", "volume")
TARGET_SQL = """
SELECT p.id, p.stock_code, p.date, p.open, p.high, p.low, p.close, p.volume,
       f.close AS preceding_friday_close
FROM price_history p
LEFT JOIN LATERAL (
    SELECT pf.close
    FROM price_history pf
    WHERE pf.stock_code = p.stock_code
      AND pf.date::date < p.date::date
      AND EXTRACT(ISODOW FROM pf.date::date) = 5
    ORDER BY pf.date::date DESC
    LIMIT 1
) f ON TRUE
WHERE p.date::date >= DATE '2026-10-01'
  AND EXTRACT(ISODOW FROM p.date::date) IN (6, 7)
  AND p.stock_code !~ '^[0-9]{6}$'
ORDER BY p.date::date, p.stock_code, p.id
""".strip()


def _as_dict(row):
    values = list(row)
    return dict(zip(FIELDS + ("preceding_friday_close",), values))


def _require_apply_approval(approval_ref: str) -> None:
    if not approval_ref.strip() or os.environ.get(APPROVAL_ENV) != "1":
        raise SystemExit(f"REFUSED: --apply requires --approval-ref and {APPROVAL_ENV}=1")


def _read_rows(conn):
    return [_as_dict(row) for row in conn.execute(TARGET_SQL).fetchall()]


def _apply(conn, rows, approval_ref: str):
    run_id = "cleanup_weekend_macro_rows_20261115_" + datetime.now().strftime("%Y%m%d_%H%M%S")
    now = datetime.now().isoformat(timespec="seconds")
    conn.execute("""CREATE TABLE IF NOT EXISTS price_history_weekend_macro_backup_20261115
        (run_id TEXT NOT NULL, id BIGINT, stock_code TEXT, date TEXT, open DOUBLE PRECISION,
         high DOUBLE PRECISION, low DOUBLE PRECISION, close DOUBLE PRECISION, volume DOUBLE PRECISION,
         preceding_friday_close DOUBLE PRECISION, backed_up_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    conn.executemany(
        """INSERT INTO price_history_weekend_macro_backup_20261115
         (run_id,id,stock_code,date,open,high,low,close,volume,preceding_friday_close)
         VALUES (?,?,?,?,?,?,?,?,?,?)""",
        [(run_id, *(r[k] for k in FIELDS), r["preceding_friday_close"]) for r in rows],
    )
    ids = [r["id"] for r in rows]
    if ids:
        conn.execute("DELETE FROM price_history WHERE id = ANY(?)", (ids,))
    conn.execute("""INSERT INTO data_fix_log
        (fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id)
        VALUES (?,?,?,?,?,?,?,?,?) RETURNING id""", (
        now, "price_history", "non-six-digit macro/FX/futures weekend rows since 2026-10-01",
        len(rows), "delete Saturday/Sunday macro rows; six-digit numeric codes excluded",
        json.dumps(rows, ensure_ascii=False, default=str), json.dumps({"deleted": len(rows)}),
        str(Path(__file__).relative_to(ROOT)), run_id,
    ))
    remaining = conn.execute("SELECT COUNT(*) FROM price_history WHERE id = ANY(?)", (ids or [-1],)).fetchone()[0]
    if remaining:
        raise RuntimeError(f"readback failed: {remaining} target rows remain")
    conn.commit()
    return {"run_id": run_id, "deleted": len(rows), "backup_rows": len(rows), "readback_remaining": remaining}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--approval-ref", default="")
    args = ap.parse_args()
    if args.apply:
        _require_apply_approval(args.approval_ref)
    conn = connect_primary_db(readonly=not args.apply, timeout=1800)
    try:
        rows = _read_rows(conn)
        payload = {"mode": "apply" if args.apply else "dry-run", "db_writes": 0 if not args.apply else None,
                   "count": len(rows), "rows": [{k: r[k] for k in ("date", "stock_code", "close", "volume", "preceding_friday_close")} for r in rows]}
        if args.apply:
            payload.update(_apply(conn, rows, args.approval_ref))
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
