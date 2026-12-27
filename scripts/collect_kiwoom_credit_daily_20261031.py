from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

import requests

from api_rate_limiter import api_limiter
from collectors.kiwoom_collector import KiwoomCollector
from collectors.kiwoom_credit_daily import RAW_ROOT, classify_response, save_raw
from db_compat import connect_primary_db


APPROVAL_REF = "user_approved_20261031_kiwoom_daily4"


def collect_one(code, target_date, run_id, request, conn):
    paths = []
    for attempt in (1, 2):
        payload = request(code)
        if payload.get("_request_failed"):
            path = save_raw(RAW_ROOT, target_date, code, payload, "FAILED", attempt)
            paths.append(str(path))
            continue
        status, rows = classify_response(payload, target_date)
        path = save_raw(RAW_ROOT, target_date, code, payload, status, attempt)
        paths.append(str(path))
        if status == "NO_DATA":
            return {"status": status, "inserted": False, "raw_paths": paths}
        if status != "COMPLETE":
            continue
        row = rows[0]
        cur = conn.execute(
            """
            INSERT INTO kiwoom_credit_daily_v2
            (stock_code, trade_date, credit_balance_qty, credit_balance_amt,
             credit_ratio, new_credit_qty, repay_credit_qty, raw_path, run_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (stock_code, trade_date) DO NOTHING
            """,
            (code, target_date, float(row.get("remn") or 0), float(row.get("amt") or 0),
             float(row.get("remn_rt") or 0), float(row.get("new") or 0),
             float(row.get("rpya") or 0), str(path), run_id),
        )
        return {"status": status, "inserted": cur.rowcount == 1, "raw_paths": paths,
                "sample": {key: row.get(key) for key in ("dt", "remn", "amt", "remn_rt")}}
    return {"status": "FAILED", "inserted": False, "raw_paths": paths}


def request_factory(collector):
    if not collector.ensure_token():
        raise RuntimeError("Kiwoom token unavailable")
    def request(code):
        if not api_limiter.wait("KIWOOM", caller="collect_kiwoom_credit_daily_20261031"):
            return {"_request_failed": "rate_limited"}
        try:
            response = requests.post(
                f"{collector.base_url}/api/dostk/stkinfo",
                headers=collector._auth_headers("ka10013"),
                json={"stk_cd": code, "dt": target_date_arg, "qry_tp": "1"},
                timeout=15,
            )
            if response.status_code >= 400:
                return {"_request_failed": f"HTTP {response.status_code}"}
            return response.json() if response.content else {}
        except Exception as exc:
            return {"_request_failed": str(exc)}
    return request


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=date.today().isoformat())
    parser.add_argument("--codes", default="005930")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--approval-ref", default=None)
    args = parser.parse_args()
    if args.apply:
        if args.approval_ref != APPROVAL_REF:
            raise SystemExit("refusing live collection: approval ref is required")
        codes = [x for x in args.codes.split(",") if x]
        conn = connect_primary_db(timeout=120)
        try:
            collector = KiwoomCollector()
            global target_date_arg
            target_date_arg = args.date.replace("-", "")
            request = request_factory(collector)
            results = []
            try:
                for code in codes:
                    results.append({"stock_code": code, **collect_one(code, target_date_arg,
                                                                       f"kiwoom_ka10013_{target_date_arg}_smoke20",
                                                                       request, conn)})
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            print(json.dumps({"apply": True, "approval_ref": args.approval_ref,
                              "requested": len(results),
                              "complete": sum(x["status"] == "COMPLETE" for x in results),
                              "no_data": sum(x["status"] == "NO_DATA" for x in results),
                              "failed": sum(x["status"] == "FAILED" for x in results),
                              "inserted": sum(bool(x["inserted"]) for x in results),
                              "results": results}, ensure_ascii=False))
        finally:
            conn.close()
        return 0
    print(json.dumps({"dry_run": True, "trade_date": args.date,
                      "planned_codes": [x for x in args.codes.split(",") if x],
                      "planned_calls": 2 * len([x for x in args.codes.split(",") if x]),
                      "retry_policy": "one retry for INCOMPLETE", "db_writes": 0}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
