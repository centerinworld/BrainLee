#!/usr/bin/env python3
"""Resumable FnGuide (wcomp JSON API) quarterly snapshot collector for a given year (default 2026), CFS then OFS-fallback.
Why not collectors/fnguide_financial_collector.py: it keeps one PostgreSQL transaction open across the 3s rate-limited HTTP calls, so PG
kills it (idle-in-transaction timeout) and nothing is saved ("connection is closed") - the reason 2026 Q2 was never collected. This driver
fetches first, then writes each stock in its own short connection. Cash-flow calls are skipped (4 requests/stock instead of 6). Only
financial_source_snapshot is written (data_source='fnguide'); financial_data is NOT touched. Stops at the FNGUIDE daily quota
(api_rate_limiter, unchanged) and resumes next day (stocks with today's-or-later snapshot for the year/quarter are skipped)."""
import sys, time
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import collectors.fnguide_financial_collector as m  # noqa: E402
from api_rate_limiter import api_limiter, _API_CONFIG  # noqa: E402
from db_compat import connect_primary_db  # noqa: E402

_orig = m._fnguide_json
def _no_cf(endpoint, cmp_cd, freq_typ, consol_typ):
    return ([], []) if endpoint == "getFinCashFlow" else _orig(endpoint, cmp_cd, freq_typ, consol_typ)
m._fnguide_json = _no_cf

def quota_left():
    return _API_CONFIG["FNGUIDE"]["daily_limit"] - api_limiter._states["FNGUIDE"].count_today

def is_common_stock_target(stock_code, stock_name, stock_type):
    code = str(stock_code or "").strip().upper()
    name = str(stock_name or "").strip()
    kind = str(stock_type or "").strip()
    if not re.fullmatch(r"[0-9A-Z]{6}", code) or not code.endswith("0"):
        return False
    if kind and kind != "보통주":
        return False
    return "스팩" not in name

def ensure_attempt_table(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS fnguide_quarterly_collection_attempt (
            stock_code TEXT NOT NULL, year INTEGER NOT NULL, quarter INTEGER NOT NULL,
            status TEXT NOT NULL, reason TEXT, attempted_at TEXT NOT NULL,
            PRIMARY KEY (stock_code, year, quarter)
        )
    """)

def mark_attempt(conn, code, year, quarter, status, reason):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute("""
        INSERT INTO fnguide_quarterly_collection_attempt
            (stock_code, year, quarter, status, reason, attempted_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT (stock_code, year, quarter) DO UPDATE SET
            status=excluded.status, reason=excluded.reason,
            attempted_at=excluded.attempted_at
    """, (code, year, quarter, status, reason, now))


def pending_codes(conn, year, quarter):
    """Return the resumable common-stock target set for one FnGuide quarter."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = conn.execute("""
        SELECT su.stock_code, su.stock_name, su.stock_type FROM stock_universe su
        WHERE su.market IN ('유가증권','코스닥','KOSPI','KOSDAQ')
          AND COALESCE(su.stock_name,'') NOT LIKE '%ETF%' AND COALESCE(su.stock_name,'') NOT LIKE '%ETN%'
          AND su.stock_code ~ '^[0-9A-Z]{6}$'
          AND NOT EXISTS (SELECT 1 FROM financial_source_snapshot s WHERE s.stock_code=su.stock_code
                          AND s.data_source='fnguide' AND s.year=? AND s.quarter=?
                          AND s.fetched_at >= '2026-09-26')
          AND NOT EXISTS (SELECT 1 FROM fnguide_quarterly_collection_attempt a
                          WHERE a.stock_code=su.stock_code AND a.year=? AND a.quarter=?
                            AND a.status='no_data' AND a.attempted_at >= ?)
        ORDER BY su.stock_code
    """, (year, quarter, year, quarter, cutoff)).fetchall()
    return [r[0] for r in rows if is_common_stock_target(r[0], r[1], r[2])]

def main():
    year = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 2026
    quarter = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 2
    conn = connect_primary_db(timeout=120)
    ensure_attempt_table(conn)
    conn.commit()
    codes = pending_codes(conn, year, quarter)
    conn.close()
    done = empty = 0
    for idx, code in enumerate(codes, 1):
        if quota_left() < 12:
            print("quota reached; resume later", flush=True); break
        print(f"start {idx}/{len(codes)} {code}", flush=True)
        fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        got = None
        for rt in ("CFS", "OFS"):
            r = m.fetch_fnguide_all(code, rt, annual_only=False)
            qd = (r or {}).get("quarterly", {}).get(year, {}) if r else {}
            if qd.get(quarter):
                got = (rt, r["source_url"], qd); break
        if not got:
            empty += 1
            c = connect_primary_db(timeout=60)
            ensure_attempt_table(c)
            mark_attempt(c, code, year, quarter, "no_data", "CFS/OFS empty")
            c.commit(); c.close()
            print(f"no_data {idx}/{len(codes)} {code}", flush=True)
            continue
        rt, url, qd = got
        c = connect_primary_db(timeout=60)
        for q, data in qd.items():
            if data and q != 4:
                m.save_snapshot(c, code, year, q, 0, rt, url, data, fetched_at)
        ensure_attempt_table(c)
        mark_attempt(c, code, year, quarter, "saved", rt)
        c.commit(); c.close(); done += 1
        print(f"saved {idx}/{len(codes)} {code} done={done} empty={empty} quota_left={quota_left()}", flush=True)
        if (done + empty) % 50 == 0:
            print(done, empty, len(codes), "quota_left", quota_left(), flush=True)
    print("finished", done, "empty", empty, "remaining", len(codes) - done - empty, flush=True)

if __name__ == "__main__":
    main()
