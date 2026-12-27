#!/usr/bin/env python3
"""Register the approved 084180 trading-halt gap as an explained exception."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402
from scripts.review.audit_price_margin_20261027 import missing_rows  # noqa: E402

APPROVAL_REF = "user_approved_20261027_price_halt_084180"
RUN_PREFIX = "price_trading_halt_084180_20261027_"


def plan(conn):
    rows = [r for r in missing_rows(conn) if r["stock_code"] == "084180"]
    out = []
    for r in rows:
        existing = conn.execute(
            "SELECT reason,evidence FROM price_coverage_gap_reviewed WHERE stock_code=? AND event_date=?",
            (r["stock_code"], r["date"]),
        ).fetchone()
        out.append({**r, "previous_date": "2026-09-30", "existing": list(existing) if existing else None,
                    "reason": "TRADING_HALT",
                    "evidence": {"approval_ref": APPROVAL_REF, "rcept_no": "20260916900675",
                                 "period": ["2026-10-01", "2026-10-23"],
                                 "last_krx_official": {"date": "2026-09-30", "close": 210.0, "volume": 3125411.0},
                                 "note": "주권매매거래정지(상장폐지 사유발생) 공시; raw price_history 보존, 품질/수익률 집계에서 설명된 예외"}})
    return out


def apply_rows(conn, rows, approval_ref):
    if approval_ref != APPROVAL_REF:
        raise ValueError("wrong approval-ref")
    run_id = RUN_PREFIX + datetime.now().strftime("%Y%m%d_%H%M%S")
    now = datetime.now().isoformat(timespec="seconds")
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('price_trading_halt_084180_20261027'))")
    conn.execute("""CREATE TABLE IF NOT EXISTS price_coverage_gap_reviewed_backup_20261027 (
        run_id TEXT, stock_code TEXT, event_date TEXT, previous_date TEXT, reason TEXT, evidence TEXT, reviewed_at TEXT
    )""")
    changed = 0
    for r in rows:
        if r["existing"] is not None:
            continue
        conn.execute("""INSERT INTO price_coverage_gap_reviewed_backup_20261027
            (run_id,stock_code,event_date,previous_date,reason,evidence,reviewed_at)
            VALUES (?,?,?,?,?,?,?)""", (run_id, r["stock_code"], r["date"], r["previous_date"], r["reason"],
                                         json.dumps(r["evidence"], ensure_ascii=False), now))
        conn.execute("""INSERT INTO price_coverage_gap_reviewed
            (stock_code,event_date,previous_date,reason,evidence,reviewed_at)
            VALUES (?,?,?,?,?,?)""", (r["stock_code"], r["date"], r["previous_date"], r["reason"],
                                      json.dumps(r["evidence"], ensure_ascii=False), now))
        changed += 1
    log_id = None
    if changed:
        conn.execute("SELECT setval('data_fix_log_id_seq',(SELECT COALESCE(MAX(id),0) FROM data_fix_log))")
        cur = conn.execute("""INSERT INTO data_fix_log
            (fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id)
            VALUES (?,?,?,?,?,?,?,?,?) RETURNING id""",
            (now, "price_coverage_gap_reviewed", "084180 2026-10-01~10-23", changed,
             "TRADING_HALT explained exception; DART rcept_no=20260916900675; approval=" + approval_ref,
             "[]", json.dumps({"reason": "TRADING_HALT", "period": ["2026-10-01", "2026-10-23"]}, ensure_ascii=False),
             approval_ref, run_id))
        log_id = cur.fetchone()[0]
    readback = conn.execute("""SELECT COUNT(*) FROM price_coverage_gap_reviewed
        WHERE stock_code='084180' AND reason='TRADING_HALT' AND event_date BETWEEN '2026-10-01' AND '2026-10-23'""").fetchone()[0]
    if readback != len(rows):
        raise RuntimeError(f"readback {readback} != expected {len(rows)}")
    return {"run_id": run_id if changed else None, "log_id": log_id, "changed": changed,
            "readback": readback, "expected": len(rows)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--approval-ref", default="")
    args = ap.parse_args()
    if args.apply and args.approval_ref != APPROVAL_REF:
        ap.error("exact approval-ref required: " + APPROVAL_REF)
    conn = connect_primary_db(timeout=900, readonly=not args.apply)
    try:
        rows = plan(conn)
        print(json.dumps({"planned": len(rows), "already_registered": sum(r["existing"] is not None for r in rows),
                          "db_write_statements": 0 if not args.apply else "pending"}, ensure_ascii=False))
        if args.apply:
            result = apply_rows(conn, rows, args.approval_ref)
            conn.commit()
            print(json.dumps(result, ensure_ascii=False))
    except Exception:
        if args.apply: conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
