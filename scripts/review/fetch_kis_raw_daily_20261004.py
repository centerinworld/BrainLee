#!/usr/bin/env python3
"""판정이 남은 가격 행을 위한 제3 원주가 소스: KIS 일봉 원주가(FID_ORG_ADJ_PRC=1) 원문 저장(2026-10-04, 읽기 전용 수집).

대상(종목별 필요한 기간만):
  - price_raw_basis_audit_20261004/mismatch_rows.csv 의 남은 불일치 행(공식≠marcap 보류, 기업행위 경계 B·C, 소액 차이 D 등)
  - fractional_rows_classified.csv 의 ETF 소수점 행(marcap 미포함 종목)
저장: /Volumes/Realtek_NVME/stock_dashboard/data_raw/kis_raw_daily/<code>.json  ({date: {open,high,low,close,volume}})
이미 저장된 날짜는 다시 받지 않는다. 호출 간격 config.KIS_RATE_LIMIT_SECS.
"""
import asyncio
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from collectors.kis_collector import KISCollector  # noqa: E402
from kis_client import KISClient  # noqa: E402

D = ROOT / "research_outputs" / "price_raw_basis_audit_20261004"
RAW = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/kis_raw_daily")


def targets():
    m = pd.read_csv(D / "mismatch_rows.csv", dtype={"code": str})[["code", "date"]]
    f = pd.read_csv(D / "fractional_rows_classified.csv", dtype={"code": str})
    f = f[f.cls == "marcap에 종목 없음"][["code", "date"]]
    t = pd.concat([m, f]).drop_duplicates()
    return {c: (g.date.min(), g.date.max(), set(g.date)) for c, g in t.groupby("code")}


def _rank_missing_etfs(rows, latest_day, start_day="2026-06-08"):
    """Return ETF targets ordered by missing trading-day count, descending.

    ``rows`` contains ``(code, last_price_day)``.  The returned ``need`` set is
    the actual market-day range, not just the two endpoints; this prevents an
    already-partially-filled raw file from being mistaken for a complete one.
    """
    from datetime import date, timedelta

    start = date.fromisoformat(start_day)
    end = date.fromisoformat(latest_day)
    days = set()
    d = start
    while d <= end:
        if d.weekday() < 5:
            days.add(d.isoformat())
        d += timedelta(days=1)
    ranked = []
    for code, last_day in rows:
        last = str(last_day)[:10] if last_day else None
        if last and last >= latest_day:
            need = set()
            ranked.append((0, str(code), latest_day, latest_day, need))
            continue
        missing_start = start_day if not last or last < start_day else (date.fromisoformat(last) + timedelta(days=1)).isoformat()
        need = {x for x in days if x >= missing_start}
        ranked.append((len(need), str(code), missing_start, latest_day, need))
    return {
        code: (d0, d1, need, missing_count)
        for missing_count, code, d0, d1, need in sorted(ranked, key=lambda x: (-x[0], x[1]))
        if need
    }


def etf_targets():
    """ETF/ETN missing history, ranked by missing market-day count first."""
    from db_compat import connect_primary_db
    c = connect_primary_db(timeout=600, readonly=True)
    latest = c.execute("SELECT MAX(date) FROM price_history WHERE stock_code='^KS11' AND close>0").fetchone()[0]
    rows = c.execute("""SELECT h.stock_code, MAX(p.date)
                          FROM security_master_history h
                          LEFT JOIN price_history p ON p.stock_code=h.stock_code
                         WHERE h.is_etf_etn=1 AND h.security_type='ETF' AND h.effective_to IS NULL
                         GROUP BY h.stock_code
                        HAVING MAX(COALESCE(p.date,'1900-01-01')) <= '2026-06-05'""").fetchall()
    c.close()
    return _rank_missing_etfs(rows, str(latest)[:10])


async def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--etf-all", action="store_true", help="ETF·ETN 전체 가격 구간 원주가 수집(매일 일부씩)")
    ap.add_argument("--max-codes", type=int, default=0, help="이번 실행 최대 종목 수(0=제한 없음)")
    a = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    tg = etf_targets() if a.etf_all else targets()
    if a.max_codes:
        tg = dict(sorted(tg.items())[:a.max_codes])
    col = KISCollector(kis_client=KISClient())
    print(f"대상 {len(tg)}종목", flush=True)
    for i, (code, (d0, d1, need, _missing_count)) in enumerate(tg.items(), 1):
        p = RAW / f"{code}.json"
        have = json.loads(p.read_text()) if p.exists() else {}
        if need <= set(have):
            continue
        rows = await col.fetch_period_ohlcv(code, d0.replace("-", ""), d1.replace("-", ""), adj_price="1")
        for r in rows:
            have[str(r["date"])[:10]] = {k: r[k] for k in ("open", "high", "low", "close", "volume")}
        p.write_text(json.dumps(have, ensure_ascii=False))
        if i % 20 == 0:
            print(f"  {i}/{len(tg)} {code} {len(rows)}행", flush=True)
    print("완료", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
