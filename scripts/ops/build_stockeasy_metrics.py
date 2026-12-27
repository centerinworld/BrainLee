"""스탁이지 정의 시장 지표 일별 사전계산 → data_cache/se_metrics/<날짜>.json (2026-10-28, 세션S).

stockeasy_metrics의 RS(종목·섹터·중섹터·지수), 시장신호(최근 30거래일), 52주 신고가, 코스피·코스닥 분산일·FTD 상태를 계산해 저장.
섹터 분류는 사이트 원본이 있으면 그날 rs_list의 대·중섹터 배정, 없으면 stockeasy_sector_membership(최근 스냅샷).
API: routes/stockeasy_metrics_api.py 가 이 파일을 읽어 /api/se-metrics/* 로 제공. 읽기 전용(DB 쓰기 없음).

  venv/bin/python scripts/ops/build_stockeasy_metrics.py            # 마지막 완료 거래일
  venv/bin/python scripts/ops/build_stockeasy_metrics.py --date 2026-10-28
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import stockeasy_metrics as M  # noqa: E402
from db_compat import connect_primary_db  # noqa: E402

OUT = ROOT / "data_cache" / "se_metrics"
SITE = ROOT / "research_outputs" / "stockeasy_site_daily"


def sector_maps(conn, day: str) -> tuple[dict, dict]:
    f = SITE / day / "rs.json"
    if f.exists():
        rows = json.loads(f.read_text())["body"]["data"]["rs_list"]
        return {r[0]: r[3] for r in rows}, {r[0]: r[5] for r in rows}
    major, mid = {}, {}
    for code, lvl, name in conn.execute(
            "SELECT stock_code, sector_level, sector_name FROM stockeasy_sector_membership").fetchall():
        (major if lvl == "major" else mid)[code] = name
    return major, mid


def etf_rows(day: str, stock_prices: dict, uni: dict) -> list[dict]:
    """가격이 있는 ETF(price_history)의 20일선 유지/이탈·이격률·RS. ETF 일별 가격이 빠진 ETF는 제외된다(수집 정정 중)."""
    import sqlite3
    e = sqlite3.connect(f"file:{ROOT / 'ETF_check' / 'etf_check.db'}?mode=ro", uri=True)
    names = {r[0]: r[1] for r in e.execute("SELECT etf_ticker, etf_name FROM etf_meta")}
    conn = connect_primary_db(readonly=True, timeout=300)
    try:
        have = [r[0] for r in conn.execute(
            "SELECT DISTINCT stock_code FROM price_history WHERE date=? AND close>0", (day,)).fetchall() if r[0] in names]
        etf_prices = M.load_prices(conn, have, "2025-06-01")
    finally:
        conn.close()
    # 종목 RS 분포에 ETF 수익률을 놓는다(가이드: 섹터·지수 RS와 같은 모집단)
    raw = {k: [] for k in ("rs", "rs_1m", "rs_3m", "rs_6m")}
    for code in uni:
        s = stock_prices.get(code)
        if not s:
            continue
        i = M._idx([x[0] for x in s], day)
        if i is None:
            continue
        for k, v in M.returns_at(s, i).items():
            if k in raw:
                raw[k].append(v)
    bases = {k: sorted(v) for k, v in raw.items()}
    return M.etf_signals(etf_prices, names, day, bases)


def build(day: str | None) -> dict:
    conn = connect_primary_db(readonly=True, timeout=300)
    try:
        if not day:
            day = str(conn.execute("SELECT max(date) FROM price_history WHERE stock_code='^KS11'").fetchone()[0])[:10]
        uni = M.load_universe(conn)
        prices = M.load_prices(conn, uni, "2025-01-01")
        idx = {}
        for name, code in (("KOSPI", "^KS11"), ("KOSDAQ", "^KQ11")):
            idx[name] = [(str(r[0])[:10], 0.0, 0.0, 0.0, float(r[1]), float(r[2] or 0)) for r in conn.execute(
                """SELECT date, max(close), max(volume) FROM price_history WHERE stock_code=? AND close>0 AND date>='2024-01-01'
                   GROUP BY date ORDER BY date""", (code,)).fetchall()]
        major, mid = sector_maps(conn, day)
    finally:
        conn.close()
    rs = M.rs_table(prices, uni, day, sectors=mid, indices=idx)
    rs_major = M.rs_table(prices, uni, day, sectors=major)["sectors"]
    days = sorted({x[0] for x in idx["KOSPI"] if x[0] <= day})[-30:]
    mm = [M.market_monitor(prices, uni, d) for d in days]
    nh = M.new_highs(prices, uni, day, rs["stocks"])
    bw = M.breakout_watch(prices, uni, day, rs["stocks"])
    etf = etf_rows(day, prices, uni)
    ftd = {name: M.ftd_state([(x[0], x[4], x[5]) for x in s]).get(day) for name, s in idx.items()}
    stocks = [{"stock_code": c, "stock_name": uni[c]["name"], "market": uni[c]["market"], "market_cap": uni[c]["cap"],
               "major": major.get(c), "mid": mid.get(c), **v} for c, v in rs["stocks"].items()]
    stocks.sort(key=lambda r: -(r.get("rs") or -1))
    out = {"date": day, "built_at": datetime.now().isoformat(timespec="seconds"),
           "definition": "stockeasy_metrics (RS 분기 2배 가중·21/42/63/126거래일 백분위, 종가 52주 신고가, IBD 분산일·FTD)",
           "rs": {"count": rs["count"], "indices": rs.get("indices"), "stocks": stocks},
           "sector_rs_major": rs_major, "sector_rs_mid": rs["sectors"],
           "market_monitor": mm, "new_high": nh, "breakout_watch": bw, "etf_signals": etf, "ftd": ftd}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{day}.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    (OUT / "latest.json").write_text(json.dumps({"date": day}, ensure_ascii=False), encoding="utf-8")
    return {"date": day, "stocks": rs["count"], "new_high": len(nh), "breakout_watch": len(bw), "etf_signals": len(etf),
            "ftd": ftd, "market_monitor_days": len(mm)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    a = ap.parse_args()
    print(json.dumps(build(a.date), ensure_ascii=False))
