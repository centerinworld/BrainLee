#!/usr/bin/env python3
"""Record the daily Kiwoom-vs-price_history supply quality metric.

The default is read-only.  ``--apply`` inserts one idempotent row into
``data_quality_metrics_daily`` after the Kiwoom finalization job.
"""
from __future__ import annotations

import argparse
import json
import statistics
from datetime import datetime
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402

RUN_PREFIX = "supply_quality_daily_"


def measure(conn):
    dates = [str(r[0]) for r in conn.execute(
        "SELECT bas_dt FROM stock_price_daily WHERE COALESCE(volume,0)>0 "
        "GROUP BY bas_dt ORDER BY bas_dt DESC LIMIT 20"
    ).fetchall()]
    rows = conn.execute("""
        SELECT p.stock_code,p.date::text,
               p.inst_net_buy_amt,p.frn_net_buy_amt,p.ind_net_buy_amt,
               k.orgn,k.frgnr_invsr,k.natfor,k.ind_invsr
          FROM price_history p
          LEFT JOIN kiwoom_investor_daily k
            ON k.stock_code=p.stock_code AND k.dt=p.date::text
         WHERE p.date=ANY(?)
           AND p.stock_code ~ '^[0-9A-Z]{6}$'
           AND EXISTS (SELECT 1 FROM security_master_history m
                       WHERE m.stock_code=p.stock_code
                         AND m.security_type IN ('주권','외국주권','주식예탁증서','preferred')
                         AND COALESCE(m.stock_name,'') NOT LIKE '%스팩%')
    """, ([f"{d[:4]}-{d[4:6]}-{d[6:]}" for d in dates],)).fetchall()
    # One canonical row per stock/date is expected.  A duplicate master history
    # row must not silently inflate the denominator.
    by_key = {}
    for r in rows:
        by_key[(str(r[0]), str(r[1])[:10])] = r
    fields = ((2, 5, "institution"), (3, 6, "foreign"), (4, 8, "individual"))
    denominator = len(by_key) * 3
    missing = mismatch = matched = 0
    status = {name: {"match": 0, "missing": 0, "mismatch": 0} for _, _, name in fields}
    for r in by_key.values():
        for old_i, kw_i, name in fields:
            old = r[old_i]
            new = ((r[6] or 0) + (r[7] or 0)) if name == "foreign" else r[kw_i]
            if new is None:
                missing += 1; status[name]["missing"] += 1
            elif old is None:
                missing += 1; status[name]["missing"] += 1
            elif abs(float(old) - float(new)) <= 1:
                matched += 1; status[name]["match"] += 1
            else:
                mismatch += 1; status[name]["mismatch"] += 1
    failed = missing + mismatch
    return {
        "dates": dates, "denominator": denominator, "matched": matched,
        "missing": missing, "mismatch": mismatch, "failed": failed,
        "unverified": 0, "status": status,
        "pass_rate_percent": round((denominator - failed) / denominator * 100, 9)
        if denominator else 0.0,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--run-id", default="")
    args = ap.parse_args()
    conn = connect_primary_db(timeout=180, readonly=not args.apply)
    try:
        measured = measure(conn)
        run_id = args.run_id or RUN_PREFIX + datetime.now().date().isoformat().replace("-", "")
        result = {"run_id": run_id, "area": "수급", "measured_at": datetime.now().isoformat(timespec="seconds"),
                  "metric": measured, "db_writes": 0}
        if args.apply and not conn.execute(
            "SELECT 1 FROM data_quality_metrics_daily WHERE run_id=? AND area=?", (run_id, "수급")
        ).fetchone():
            conn.execute("""INSERT INTO data_quality_metrics_daily
                (run_id,measured_at,area,total_cells,confirmed,investigating,db_missing,
                 confirmed_eok_rounded,match_rate_compared,confirm_rate_all,precision_rate,
                 explained_exception,not_applicable,resolution_rate,exception_share,kpi_scope,baseline_id)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
                    run_id, result["measured_at"], "수급", measured["denominator"],
                    measured["matched"], measured["failed"], measured["missing"], 0,
                    measured["pass_rate_percent"], measured["pass_rate_percent"],
                    measured["pass_rate_percent"], 0, measured["unverified"],
                    measured["pass_rate_percent"],
                    measured["failed"] / measured["denominator"] * 100 if measured["denominator"] else 0,
                    "D-5 × 최근 20 키움 거래일 × 3 금액필드; 키움 장마감 기준",
                    "supply_kiwoom_close_20261029"
                ))
            conn.commit(); result["db_writes"] = 1
        print(json.dumps(result, ensure_ascii=False))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
