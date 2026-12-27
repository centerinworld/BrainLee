"""ka10008 one-day collector entry point; dry-run by default."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date

from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

import requests

from api_rate_limiter import api_limiter
from collectors.kiwoom_collector import KiwoomCollector
from collectors.kiwoom_foreign_limit_daily import RAW_ROOT, collect_one
from db_compat import connect_primary_db


APPROVAL_REF = "user_approved_20261031_kiwoom_daily4"


def select_smoke_codes(conn):
    rows = conn.execute(
        """
        SELECT stock_code, stock_name, market, market_cap
        FROM stock_universe
        WHERE market IN ('KOSPI', 'KOSDAQ')
          AND market_cap IS NOT NULL AND market_cap > 0
        ORDER BY market_cap DESC, stock_code
        LIMIT 10
        """
    ).fetchall()
    small = conn.execute(
        """
        SELECT stock_code, stock_name, market, market_cap
        FROM stock_universe
        WHERE market IN ('KOSPI', 'KOSDAQ')
          AND market_cap IS NOT NULL AND market_cap > 0
        ORDER BY market_cap ASC, stock_code
        LIMIT 10
        """
    ).fetchall()
    seen = {str(row[0]) for row in rows}
    return rows + [row for row in small if str(row[0]) not in seen]


def select_all_codes(conn):
    return conn.execute(
        """
        SELECT stock_code, stock_name, market, market_cap
        FROM stock_universe
        WHERE market IN ('KOSPI', 'KOSDAQ')
          AND stock_code IS NOT NULL AND stock_code <> ''
        ORDER BY stock_code
        """
    ).fetchall()


def live_request_factory(collector: KiwoomCollector, caller: str):
    if not collector.ensure_token():
        raise RuntimeError(f"Kiwoom token unavailable: {getattr(collector, '_last_token_error', None)}")

    def request(stock_code: str) -> dict:
        if not api_limiter.wait("KIWOOM", caller=caller):
            return {"stk_frgnr": [], "rate_limited": True}
        try:
            response = requests.post(
                f"{collector.base_url}/api/dostk/frgnistt",
                headers=collector._auth_headers("ka10008"),
                json={"stk_cd": stock_code},
                timeout=15,
            )
        except Exception as exc:
            return {"stk_frgnr": [], "_request_failed": str(exc)}
        if response.status_code >= 400:
            return {"stk_frgnr": [], "_request_failed": f"HTTP {response.status_code}"}
        try:
            return response.json() if response.content else {"stk_frgnr": []}
        except Exception as exc:
            return {"stk_frgnr": [], "_request_failed": f"non_json:{exc}"}

    return request


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=date.today().isoformat())
    parser.add_argument("--codes", default="005930")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--dry-run", action="store_true", help="explicit no-write mode (the default)")
    parser.add_argument("--apply", action="store_true", help="reserved for post-dry-run approval")
    parser.add_argument("--approval-ref", default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--all", action="store_true", help="collect all KOSPI/KOSDAQ universe codes")
    args = parser.parse_args()
    run_id = args.run_id or f"kiwoom_ka10008_{args.date.replace('-', '')}"
    if args.apply:
        if args.approval_ref != APPROVAL_REF:
            raise SystemExit(f"refusing live collection: --approval-ref {APPROVAL_REF!r} is required")
        codes = [code.strip() for code in args.codes.split(",") if code.strip()]
        conn = connect_primary_db(timeout=120)
        try:
            if args.all:
                selected = select_all_codes(conn)
            else:
                smoke_rows = select_smoke_codes(conn) if not codes else []
                selected = smoke_rows if not codes else [(code, None, None, None) for code in codes]
            if args.limit is not None:
                selected = selected[:args.limit]
            collector = KiwoomCollector()
            request = live_request_factory(collector, "collect_kiwoom_foreign_limit_daily_20261031")
            results = []
            try:
                for row in selected:
                    result = collect_one(str(row[0]), args.date.replace("-", ""), run_id, request,
                                         raw_root=RAW_ROOT, conn=conn, dry_run=False)
                    results.append({"stock_code": str(row[0]), "status": result["status"],
                                    "inserted": result["inserted"], "raw_paths": result["raw_paths"]})
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            complete = sum(item["status"] == "COMPLETE" for item in results)
            inserted = sum(bool(item["inserted"]) for item in results)
            failed = len(results) - complete
            print(json.dumps({"apply": True, "approval_ref": args.approval_ref,
                              "trade_date": args.date, "run_id": run_id,
                              "requested": len(results), "complete": complete,
                              "inserted": inserted, "failed": failed,
                              "raw_saved": sum(len(item["raw_paths"]) for item in results),
                              "db_writes": inserted, "results": results}, ensure_ascii=False))
        finally:
            conn.close()
        return 0

    codes = [code.strip() for code in args.codes.split(",") if code.strip()]
    print(json.dumps({
        "dry_run": True,
        "trade_date": args.date,
        "run_id": run_id,
        "planned_codes": codes,
        "planned_calls": len(codes) * 2,
        "retry_policy": "one retry for INCOMPLETE response",
        "raw_root": "/Volumes/Realtek_NVME/stock_dashboard/data_raw/kiwoom_ka10008",
        "db_writes": 0,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

