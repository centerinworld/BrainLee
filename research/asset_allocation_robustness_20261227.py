#!/usr/bin/env python3
"""국내 상장 ETF 자산배분의 견고성 점검(읽기 전용): 자산 구성·이동평균 기간·리밸런싱 날짜·비용을 바꿔도 유지되는가.

신호는 t일 종가, 체결은 t+1일 종가. ETF 분배금 제외, 현금 이자 0%. 비용 편도 0.10%(수수료+호가).
사용: asset_allocation_robustness_20261227.py CACHE_DIR   (CACHE_DIR/px/YYYY.pkl)
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

CODES = {"069500": "K200", "143850": "SPXH", "133690": "NDX", "195930": "EURO", "182480": "USREIT",
         "148070": "KTB10", "114260": "KTB3", "132030": "GOLD", "130680": "OIL"}
SETS = {"A 코스피200·나스닥·국채10·금": ["K200", "NDX", "KTB10", "GOLD"],
        "B 코스피200·S&P500(H)·국채10·금": ["K200", "SPXH", "KTB10", "GOLD"],
        "C B+유로·미국리츠·원유": ["K200", "SPXH", "KTB10", "GOLD", "EURO", "USREIT", "OIL"],
        "D 금 제외(코스피200·S&P·국채10)": ["K200", "SPXH", "KTB10"],
        "E 해외 제외(코스피200·국채10·금)": ["K200", "KTB10", "GOLD"],
        "F 코스피 제외(S&P·국채10·금)": ["SPXH", "KTB10", "GOLD"]}
START = "2016-02-01"


def prices(cache):
    p = pd.concat([pd.read_pickle(Path(cache) / f"px/{y}.pkl") for y in range(2015, 2027)])
    w = p[p.code.isin(CODES)].pivot(index="date", columns="code", values="close").rename(columns=CODES).sort_index()
    ix = p[p.code.isin(["^KS11", "^KS200", "^GSPC", "GC=F"])].pivot(index="date", columns="code", values="close").sort_index()
    return w, ix


def returns(w):
    w = w.dropna(subset=["K200"]).ffill()
    r = w.pct_change()
    bad = r.abs() > .31                           # 2026-07-31 코스피200 +20%는 실제 등락이다(지수와 대조). 가격제한폭 초과만 오류로 본다
    return r.mask(bad, 0.0).fillna(0), [(str(d.date()), c, round(float(r.loc[d, c]), 3)) for d, c in zip(*[
        r.index[np.where(bad)[0]], r.columns[np.where(bad)[1]]])]


def signal_days(idx, offset=0):
    """월말에서 offset 거래일 뒤."""
    s = pd.Series(range(len(idx)), index=idx).groupby([idx.year, idx.month]).last().to_numpy()
    return [i + offset for i in s if i + offset < len(idx)]


def run(r, assets, rule, ma=200, offset=0, cost=.001):
    a = (1 + r[assets]).cumprod()
    avg = a.rolling(ma).mean()
    mo = a / a.shift(ma if rule == "dual" else 245) - 1
    W = {}
    for i in signal_days(a.index, offset):
        if i < 250:
            continue
        if rule == "static":
            w = pd.Series(1 / len(assets), index=assets)
        elif rule == "gtaa":
            w = pd.Series(1 / len(assets), index=assets) * (a.iloc[i] > avg.iloc[i])
        else:                                     # dual: 주식 중 최고 → 12개월 수익이 0 이하면 국채
            eq = [x for x in assets if x in ("K200", "SPXH", "NDX", "EURO")]
            b = mo.iloc[i][eq].idxmax()
            w = pd.Series({x: float(x == (b if mo.iloc[i][b] > 0 else "KTB10")) for x in assets})
        W[a.index[i]] = w
    w = pd.DataFrame(W).T.reindex(a.index).ffill().shift(2).fillna(0)
    return ((w * r[assets]).sum(axis=1) - w.diff().abs().sum(axis=1).fillna(0) * cost).loc[START:]


def st(s):
    e = (1 + s).cumprod()
    y = len(s) / 245
    v = s.std() * np.sqrt(245)
    return (e.iloc[-1] ** (1 / y) - 1) * 100, float((e / e.cummax().clip(lower=1) - 1).min()) * 100, s.mean() * 245 / v


f = lambda t: f"{t[0]:.1f}/{t[1]:.0f}/{t[2]:.2f}"


def main():
    w, ix = prices(sys.argv[1])
    r, bad = returns(w)
    print("데이터", r.index[0].date(), r.index[-1].date(), "이상등락", bad)
    m = lambda s: s.resample("ME").last().pct_change(fill_method=None)
    print("월수익 상관: 069500~KS200", round(m(w.K200).corr(m(ix["^KS200"])), 3), "| 143850~GSPC", round(m(w.SPXH).corr(m(ix["^GSPC"])), 3),
          "| 132030~GC=F", round(m(w.GOLD).corr(m(ix["GC=F"])), 3))
    k = ix["^KS11"].reindex(r.index).ffill().pct_change().fillna(0).loc[START:]
    halves = [("2016~19", START, "2019-12-31"), ("2020~23", "2020-01-01", "2023-12-31"), ("2024~26.10", "2024-01-01", "2026-12-31"), ("전체", START, "2026-12-31")]
    rows = []
    add = lambda n, s: rows.append({"구성": n, **{h: f(st(s.loc[a:b])) for h, a, b in halves}})
    add("KOSPI 보유", k)
    for c in ("K200", "SPXH", "NDX", "KTB10", "GOLD"):
        add(f"{c} 단독", r[c].loc[START:])
    for n, a in SETS.items():
        for rule in ("static", "gtaa"):
            add(f"{rule} {n}", run(r, a, rule))
    for n in ("A 코스피200·나스닥·국채10·금", "B 코스피200·S&P500(H)·국채10·금"):
        add(f"dual {n}", run(r, SETS[n], "dual", 245))
    print("\nCAGR%/MDD%/샤프")
    print(pd.DataFrame(rows).to_string(index=False))
    B = SETS["B 코스피200·S&P500(H)·국채10·금"]
    A = SETS["A 코스피200·나스닥·국채10·금"]
    print("\nGTAA 이동평균 × 리밸런싱 날짜(월말+n일) — 구성 B, 전체 구간")
    print(pd.DataFrame({f"+{o}일": {f"MA{x}": f(st(run(r, B, "gtaa", x, o))) for x in (100, 150, 200, 250)} for o in (0, 5, 10, 15)}).to_string())
    for nm, S_ in (("A", A), ("B", B)):
        print(f"\n듀얼모멘텀 관찰기간 × 날짜 — 구성 {nm}, 전체 구간")
        print(pd.DataFrame({f"+{o}일": {f"{x}일": f(st(run(r, S_, "dual", x, o))) for x in (126, 189, 245)} for o in (0, 5, 10, 15)}).to_string())
    print("\n비용(편도) — GTAA B:", {c: f(st(run(r, B, "gtaa", cost=c))) for c in (.0005, .001, .002, .003)})
    pd.DataFrame({"gtaaB": run(r, B, "gtaa"), "staticB": run(r, B, "static"), "gtaaA": run(r, A, "gtaa"), "staticA": run(r, A, "static"),
                  "dualB": run(r, B, "dual", 245), "KOSPI": k}).to_pickle(Path(sys.argv[1]) / "alloc.pkl")


if __name__ == "__main__":
    main()
