#!/usr/bin/env python3
"""Read-only KRX replacement plan for a date."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402


def _row(r, source="official KRX"):
    return {
        "stock_code": r[0], "date": str(r[1])[:10],
        "old_open": r[2], "old_high": r[3], "old_low": r[4],
        "old_close": r[5], "old_volume": r[6],
        "new_open": r[7], "new_high": r[8], "new_low": r[9],
        "new_close": r[10], "new_volume": r[11], "source": source,
    }


def build_plan(conn, day):
    rows = conn.execute("""
        SELECT p.stock_code,p.date,h.open,h.high,h.low,h.close,h.volume,
               s.open_price,s.high_price,s.low_price,s.close_price,s.volume
          FROM price_provisional_rows p
          JOIN price_history h ON h.stock_code=p.stock_code AND h.date=p.date
          JOIN stock_price_daily s ON s.stock_code=p.stock_code
                                  AND s.bas_dt=replace(p.date,'-','')
         WHERE p.date=? AND s.close_price>0
         ORDER BY p.stock_code
    """, (day,)).fetchall()
    if rows:
        return [_row(tuple(r)) for r in rows], "live_provisional_markers"

    # The repair is not undone. Its backup is the exact read-only evidence for
    # a separately gated apply review.
    rows = conn.execute("""
        SELECT stock_code,date,old_open,old_high,old_low,old_close,old_volume,
               new_open,new_high,new_low,new_close,new_volume
          FROM price_history_fix_backup
         WHERE date=? AND reason LIKE '%잠정 값%KRX 공식값%'
         ORDER BY stock_code
    """, (day,)).fetchall()
    return [_row(tuple(r)) for r in rows], "audited_repair_backup"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="2026-11-13")
    ap.add_argument("--output", default="research_outputs/plan_20261116/monfa/krx_20261113_dry_run.csv")
    a = ap.parse_args()
    out = Path(a.output)
    if not out.is_absolute():
        out = ROOT / out
    conn = connect_primary_db(timeout=120, readonly=True)
    try:
        plan, evidence = build_plan(conn, a.date)
        ledger = conn.execute("""
            SELECT compared_rows,mismatch_count,status,source_status
              FROM price_close_krx_check_runs
             WHERE check_date=? ORDER BY created_at DESC LIMIT 1
        """, (a.date,)).fetchone()
        ledger_detail = conn.execute("""
            SELECT COUNT(*) FROM price_close_krx_check_mismatches m
            JOIN price_close_krx_check_runs r ON r.run_id=m.run_id
            WHERE r.check_date=?
        """, (a.date,)).fetchone()[0]
        live_provisional = conn.execute(
            "SELECT COUNT(*) FROM price_provisional_rows WHERE date=?", (a.date,)
        ).fetchone()[0]
        payload = {
            "mode": "dry_run", "db_write_statements": 0, "date": a.date,
            "source": "official KRX", "evidence": evidence, "rows": len(plan),
            "live_provisional_rows": int(live_provisional),
            "ledger": dict(zip(("compared_rows", "mismatch_count", "status", "source_status"), ledger)) if ledger else None,
            "ledger_detail_rows": int(ledger_detail), "repair_rows": plan,
        }
        out.parent.mkdir(parents=True, exist_ok=True)
        fields = list(plan[0]) if plan else ["stock_code", "date", "source"]
        with out.open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fields); w.writeheader(); w.writerows(plan)
        out.with_suffix(".json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
        print(json.dumps({k: payload[k] for k in ("mode", "date", "source", "evidence", "rows", "live_provisional_rows", "ledger", "ledger_detail_rows", "db_write_statements")}, ensure_ascii=False, default=str))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
