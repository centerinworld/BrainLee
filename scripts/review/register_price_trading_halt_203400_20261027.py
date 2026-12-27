#!/usr/bin/env python3
"""Prepare/apply the approved 203400 suspended-zero-OHLC exception record."""
from __future__ import annotations
import json, sys
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402

APPROVAL_REF = "user_policy_20261025_ohlc_zero_suspended"
OUT = ROOT / "research_outputs/price_trading_halt_203400_20261027_dry_run.json"
RUN_PREFIX = "price_trading_halt_203400_20261027_"

def apply(conn, approval_ref: str):
    if approval_ref != APPROVAL_REF:
        raise ValueError("exact policy approval-ref required")
    row = conn.execute("""SELECT bas_dt,open_price,high_price,low_price,close_price,volume
                         FROM stock_price_daily WHERE stock_code='203400' AND bas_dt='20261014'
                         ORDER BY id DESC LIMIT 1""").fetchone()
    if not row or not (row[1] == 0 and row[2] == 0 and row[3] == 0 and (row[4] or 0) > 0 and (row[5] or 0) == 0):
        raise RuntimeError("203400 official row no longer matches suspended-zero-OHLC policy")
    run_id = RUN_PREFIX + datetime.now().strftime("%Y%m%d_%H%M%S")
    now = datetime.now().isoformat(timespec="seconds")
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('price_trading_halt_203400_20261027'))")
    conn.execute("""CREATE TABLE IF NOT EXISTS price_coverage_gap_reviewed_backup_20261027 (
        run_id TEXT, stock_code TEXT, event_date TEXT, previous_date TEXT, reason TEXT, evidence TEXT, reviewed_at TEXT
    )""")
    existing = conn.execute("SELECT reason,evidence FROM price_coverage_gap_reviewed WHERE stock_code='203400' AND event_date='2026-10-14'").fetchone()
    changed = 0
    if not existing:
        evidence = {"approval_ref": approval_ref, "policy_ref": approval_ref,
                    "source": "stock_price_daily", "bas_dt": "20261014",
                    "values": {"open": 0, "high": 0, "low": 0, "close": 3380, "volume": 0},
                    "note": "KRX 거래정지 0원 표식; raw 보존; canonical return_usable=0"}
        conn.execute("""INSERT INTO price_coverage_gap_reviewed_backup_20261027
            (run_id,stock_code,event_date,previous_date,reason,evidence,reviewed_at)
            VALUES (?,?,?,?,?,?,?)""", (run_id,'203400','2026-10-14','2026-10-13','TRADING_HALT',json.dumps(evidence,ensure_ascii=False),now))
        conn.execute("""INSERT INTO price_coverage_gap_reviewed
            (stock_code,event_date,previous_date,reason,evidence,reviewed_at)
            VALUES (?,?,?,?,?,?)""", ('203400','2026-10-14','2026-10-13','TRADING_HALT',json.dumps(evidence,ensure_ascii=False),now))
        changed = 1
    log_id = None
    if changed:
        conn.execute("SELECT setval('data_fix_log_id_seq',(SELECT COALESCE(MAX(id),0) FROM data_fix_log))")
        log_id = conn.execute("""INSERT INTO data_fix_log
          (fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id)
          VALUES (?,?,?,?,?,?,?,?,?) RETURNING id""",
          (now,'price_coverage_gap_reviewed','203400 2026-10-14',1,
           'TRADING_HALT explained exception; canonical return_usable=0; approval='+approval_ref,
           '[]',json.dumps({'reason':'TRADING_HALT','policy_ref':approval_ref},ensure_ascii=False),approval_ref,run_id)).fetchone()[0]
    readback = conn.execute("SELECT COUNT(*) FROM price_coverage_gap_reviewed WHERE stock_code='203400' AND event_date='2026-10-14' AND reason='TRADING_HALT'").fetchone()[0]
    if readback != 1: raise RuntimeError(f"readback={readback}, expected=1")
    return {'run_id': run_id if changed else None, 'log_id': log_id, 'changed': changed, 'readback': readback, 'expected': 1}

def main() -> int:
    import argparse
    ap=argparse.ArgumentParser(); ap.add_argument('--apply',action='store_true'); ap.add_argument('--approval-ref',default=''); args=ap.parse_args()
    if args.apply and args.approval_ref != APPROVAL_REF: ap.error('exact approval-ref required: '+APPROVAL_REF)
    conn = connect_primary_db(timeout=60, readonly=not args.apply)
    try:
        official = conn.execute("""SELECT bas_dt,open_price,high_price,low_price,close_price,volume
                                  FROM stock_price_daily WHERE stock_code='203400' AND bas_dt='20261014'
                                  ORDER BY id DESC LIMIT 1""").fetchone()
    finally:
        pass
    krx = dict(zip(("bas_dt","open","high","low","close","volume"), official)) if official else None
    eligible = bool(krx and krx["open"] == 0 and krx["high"] == 0 and krx["low"] == 0 and (krx["close"] or 0) > 0 and (krx["volume"] or 0) == 0)
    report = {"generated_at": datetime.now().astimezone().isoformat(), "mode":"apply" if args.apply else "read_only_dry_run", "db_writes":0,
              "approval_ref": APPROVAL_REF, "policy":"return_usable=0; 거래정지 OHLC 0 표식",
              "stock_code":"203400", "date":"2026-10-14", "price_history":"main_missing", "krx_official":krx,
              "eligible":eligible, "proposed_reason":"TRADING_HALT" if eligible else "NOT_ELIGIBLE",
              "apply":"not performed; separate user approval required"}
    if args.apply:
        try:
            result = apply(conn, args.approval_ref)
            conn.commit(); report.update(result); report['db_writes'] = result['changed']
            rerun = apply(conn, args.approval_ref)
            conn.rollback(); report['rerun_dry_check'] = rerun
        except Exception:
            conn.rollback()
            raise
    conn.close()
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({"output":str(OUT), "eligible":eligible, "db_writes":report['db_writes'], "changed":report.get('changed',0)}, ensure_ascii=False))
    return 0
if __name__ == "__main__": raise SystemExit(main())
