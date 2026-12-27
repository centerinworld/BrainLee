#!/usr/bin/env python3
"""
Refresh recent DART disclosure list in one date-range pass.

The legacy collector queries per stock and skips stocks fetched within seven
days, which can miss same-week new filings.  This script queries OpenDART's
date-range list endpoint directly and upserts fresh disclosure rows without
deleting each stock's older history.
"""

from __future__ import annotations

from db_compat import connect_primary_db
import argparse
import sqlite3
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import requests


ROOT = Path("/Volumes/Realtek_NVME/stock_dashboard/runtime")
DB_PATH = ROOT / "stock.db"
API_URL = "https://opendart.fss.or.kr/api/list.json"
PERIODIC_REPORT_TOKENS = ("사업보고서", "반기보고서", "분기보고서")


def periodic_report_items(items: list[dict]) -> list[dict]:
    """Keep 사업/반기/분기 reports, including names containing 기재정정."""
    return [item for item in items if any(token in str(item.get("report_nm") or "")
                                         for token in PERIODIC_REPORT_TOKENS)]

import sys

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DDL = """CREATE TABLE IF NOT EXISTS dart_disclosures (
    stock_code TEXT,
    rcept_no   TEXT,
    rcept_dt   TEXT,
    report_nm  TEXT,
    flr_nm     TEXT,
    corp_name  TEXT,
    dart_url   TEXT,
    fetched_at TEXT,
    PRIMARY KEY (stock_code, rcept_no)
)"""


def load_keys() -> list[str]:
    import config

    keys = [
        getattr(config, "DART_API_KEY2", None),
        getattr(config, "DART_API_KEY", None),
        getattr(config, "DART_API_KEY3", None),
        getattr(config, "DART_API_KEY4", None),
    ]
    return [k for k in keys if k]


def normalize_date(s: str) -> str:
    s = str(s or "")
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:]}"
    return s


class DartQuotaDeferred(RuntimeError):
    """All configured keys returned OpenDART status 020."""


def request_page(keys: list[str], params: dict, key_idx: int) -> tuple[dict, int]:
    last_error = None
    for offset in range(len(keys)):
        idx = (key_idx + offset) % len(keys)
        p = dict(params)
        p["crtfc_key"] = keys[idx]
        resp = requests.get(API_URL, params=p, timeout=20)
        resp.raise_for_status()
        data = resp.json()
        status = str(data.get("status", ""))
        if status == "000":
            return data, idx
        if status == "013":
            # OpenDART 013 = no filings for the query (e.g. a weekend with no periodic
            # reports). That is an empty result, not a failure.
            return {"status": "013", "total_count": 0, "list": []}, idx
        last_error = f"{status} {data.get('message')}"
        if status not in {"020", "800"}:
            break
    if last_error and str(last_error).startswith("020 "):
        raise DartQuotaDeferred(f"OpenDART list quota deferred: {last_error}")
    raise RuntimeError(f"OpenDART list failed: {last_error}")


def upsert_rows(conn: sqlite3.Connection, items: list[dict]) -> int:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    rows = []
    for item in items:
        stock_code = str(item.get("stock_code") or "").zfill(6)
        rcept_no = str(item.get("rcept_no") or "")
        # DART uses six-character alphanumeric codes for some listed products
        # (for example 0010V0). They are valid universe keys and must not be
        # dropped from the disclosure index just because they are not numeric.
        if not (stock_code.isalnum() and len(stock_code) == 6 and rcept_no):
            continue
        rows.append(
            (
                stock_code,
                rcept_no,
                normalize_date(item.get("rcept_dt")),
                str(item.get("report_nm") or ""),
                str(item.get("flr_nm") or ""),
                str(item.get("corp_name") or ""),
                f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}",
                now,
            )
        )
    if not rows:
        return 0
    conn.executemany(
        """
        INSERT INTO dart_disclosures
          (stock_code, rcept_no, rcept_dt, report_nm, flr_nm, corp_name, dart_url, fetched_at)
        VALUES (?,?,?,?,?,?,?,?)
        ON CONFLICT(stock_code, rcept_no) DO UPDATE SET
          rcept_dt=excluded.rcept_dt,
          report_nm=excluded.report_nm,
          flr_nm=excluded.flr_nm,
          corp_name=excluded.corp_name,
          dart_url=excluded.dart_url,
          fetched_at=excluded.fetched_at
        """,
        rows,
    )
    conn.commit()
    return len(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh recent DART disclosures by date range")
    parser.add_argument("--days", type=int, default=5, help="lookback days including today")
    parser.add_argument("--start", help="YYYYMMDD start date")
    parser.add_argument("--end", help="YYYYMMDD end date")
    parser.add_argument("--page-count", type=int, default=100, help="OpenDART page_count, max 100")
    parser.add_argument("--sleep", type=float, default=0.15, help="seconds between pages")
    parser.add_argument("--periodic-only", action="store_true",
                        help="send pblntf_ty=A and retain periodic reports, including amended names")
    args = parser.parse_args()

    end = datetime.strptime(args.end, "%Y%m%d").date() if args.end else date.today()
    start = datetime.strptime(args.start, "%Y%m%d").date() if args.start else end - timedelta(days=max(args.days - 1, 0))
    keys = load_keys()
    if not keys:
        raise SystemExit("No DART API key configured")

    conn = connect_primary_db(timeout=30)
    conn.execute(DDL)
    conn.commit()

    key_idx = 0
    page_no = 1
    inserted = 0
    total_count = None
    while True:
        params = {
            "bgn_de": start.strftime("%Y%m%d"),
            "end_de": end.strftime("%Y%m%d"),
            "page_no": page_no,
            "page_count": min(max(args.page_count, 1), 100),
        }
        if args.periodic_only:
            params["pblntf_ty"] = "A"
        try:
            data, key_idx = request_page(keys, params, key_idx)
        except DartQuotaDeferred as exc:
            print({"status": "deferred", "reason": "dart_quota", "message": str(exc)})
            return 2
        items = data.get("list") or []
        if args.periodic_only:
            items = periodic_report_items(items)
        total_count = int(data.get("total_count") or len(items))
        inserted += upsert_rows(conn, items)
        if page_no * params["page_count"] >= total_count or not items:
            break
        page_no += 1
        time.sleep(args.sleep)

    # 2026-09-24: treasury_buyback은 PG 전환 후 적재 경로가 없어 7/10에서 멈춰 있었다 →
    # 공시 갱신 직후 자기주식 공시를 증분 반영(실패해도 공시 갱신 결과에는 영향 없음).
    buyback = None
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent / "ops"))
        from sync_treasury_buyback_from_dart import sync as _sync_buyback
        buyback = _sync_buyback(conn)
        buyback = {k: buyback[k] for k in ("inserted", "reclassified", "max_rcept_dt")}
    except Exception as exc:  # noqa: BLE001
        buyback = {"error": str(exc)[:200]}
    # 같은 이유(적재 경로 없음, 7/09 정지)로 특허·기술이전 트리거도 증분 반영
    rd_patent = None
    try:
        from sync_rd_patent_signals_from_dart import sync as _sync_rd
        rd_patent = _sync_rd(conn)
        rd_patent = {k: rd_patent[k] for k in ("inserted", "exclude_marked", "max_rcept_dt")}
    except Exception as exc:  # noqa: BLE001
        rd_patent = {"error": str(exc)[:200]}

    conn.close()
    print(
        {
            "start": start.strftime("%Y-%m-%d"),
            "end": end.strftime("%Y-%m-%d"),
            "total_count": total_count,
            "upserted": inserted,
            "pages": page_no,
            "treasury_buyback": buyback,
            "dart_rd_patent_signals": rd_patent,
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
