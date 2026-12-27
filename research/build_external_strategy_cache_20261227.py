#!/usr/bin/env python3
"""외부 전략 비교용 시세 캐시 생성(DB 읽기 전용, 약 30초). 사용: build_external_strategy_cache_20261227.py CACHE_DIR

- px/YYYY.pkl : price_history(지수·ETF 포함), m_*.pkl : stock_price_daily 행렬(상장폐지 종목 포함)
- 검증: 공식 등락률×전일 시총으로 재구성한 KOSPI와 ^KS11의 일별 상관이 0.999 미만이면 중단한다.
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
YEARS = range(2010, 2027)


def fetch(job):
    from db_compat import connect_primary_db

    kind, y, out = job
    c = connect_primary_db(timeout=100, readonly=True)
    try:
        if kind == "px":
            rows = c.execute("SELECT stock_code,date,open,high,low,close,volume FROM price_history WHERE date>=? AND date<? AND close>0",
                             (f"{y}-01-01", f"{y + 1}-01-01")).fetchall()
            d = pd.DataFrame([tuple(r) for r in rows], columns=["code", "date", "open", "high", "low", "close", "volume"])
            d["date"] = pd.to_datetime(d["date"].astype(str).str[:10])
            d.to_pickle(Path(out) / f"px/{y}.pkl")
            return None
        rows = c.execute("SELECT stock_code,bas_dt,stock_name,market,close_price,change_pct,trade_amt,shares FROM stock_price_daily "
                         "WHERE bas_dt>=? AND bas_dt<?", (f"{y}0101", f"{y + 1}0101")).fetchall()
        d = pd.DataFrame([tuple(r) for r in rows], columns=["code", "date", "name", "mkt", "close", "chg", "amt", "shares"])
        d["date"] = pd.to_datetime(d["date"].astype(str))
        return d
    finally:
        c.close()


def main():
    out = Path(sys.argv[1])
    (out / "px").mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(4) as ex:
        parts = [d for d in ex.map(fetch, [(k, y, str(out)) for k in ("px", "sd") for y in YEARS]) if d is not None]
    d = pd.concat(parts, ignore_index=True)
    d["cap"], d["ret"] = d.close * d.shares, d.chg / 100
    for k in ("ret", "cap", "amt"):
        m = d.pivot(index="date", columns="code", values=k).sort_index()
        m.to_pickle(out / f"m_{k}.pkl")
        if k == "ret":
            ret = m
        if k == "cap":
            cap = m
    names = d.drop_duplicates("code", keep="last").set_index("code")[["name", "mkt"]]
    names.to_pickle(out / "names.pkl")
    ix = pd.concat([pd.read_pickle(out / f"px/{y}.pkl").query("code in ['^KS11','^KQ11']") for y in YEARS])
    ix = ix.pivot(index="date", columns="code", values="close").sort_index()
    ix.to_pickle(out / "ix.pkl")
    k = names.index[names.mkt == "KOSPI"]
    w = cap[k].shift(1)
    mine = (w * ret[k]).sum(axis=1) / w.where(ret[k].notna()).sum(axis=1)
    corr = mine.corr(ix["^KS11"].reindex(mine.index).pct_change(fill_method=None))
    print(f"행 {len(d):,} · KOSPI 재구성 일별 상관 {corr:.4f}")
    if corr < .999:
        raise SystemExit("KOSPI 재구성 불일치 — 결과를 쓰지 말 것")


if __name__ == "__main__":
    main()
