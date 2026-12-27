#!/usr/bin/env python3
"""현행 전략의 놀고 있는 현금을 자산배분(ETF)에 두면 어떻게 되는가(읽기 전용). 매매 종목·시점은 바꾸지 않는다.

투자금 재구성·오버레이 계산은 idle_cash_index_overlay_20261227 의 함수를 그대로 쓴다(전일 정보만 사용).
사용: system_plus_allocation_20261227.py CACHE_DIR   (alloc.pkl = asset_allocation_robustness 결과)
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "research")]
import idle_cash_index_overlay_20261227 as ic  # noqa: E402


def st(e):
    r = e.pct_change().dropna()
    y = len(r) / 245
    return (e.iloc[-1] / e.iloc[0]) ** (1 / y) * 100 - 100, float((e / e.cummax() - 1).min()) * 100, r.mean() * np.sqrt(245) / r.std()


def main():
    al = pd.read_pickle(Path(sys.argv[1]) / "alloc.pkl")
    items, _ = ic.load()
    alts = {"GTAA B": "gtaaB", "정적 B": "staticB", "GTAA A": "gtaaA", "정적 A": "staticA", "KOSPI": "KOSPI"}
    curves = {k: {} for k in ["현행", *alts]}
    share = {}
    for strat, run_id, _, curve, trades, px in items:
        eq = pd.Series({pd.Timestamp(str(d)[:10]): float(v) for d, v in (tuple(r) for r in curve)}).sort_index()
        eq = eq[eq.index.isin(al.index)]
        if strat in ("combined", "composite") or len(eq) < 500 or (eq <= 0).any():
            continue
        if sum(1 for t in trades if float(t.get("qty") or t.get("shares") or 0) > 0) < .95 * max(1, len(trades)):
            continue
        cl = pd.DataFrame([tuple(r) for r in px], columns=["code", "date", "close"])
        cl["date"] = pd.to_datetime(cl["date"].str[:10])
        cl = cl.drop_duplicates(["date", "code"]).pivot(index="date", columns="code", values="close")
        inv = ic.invested_series(trades, eq.index, cl)
        if np.mean(inv > eq.to_numpy() * 1.05) > .02:
            continue
        share[strat] = float(np.mean(np.clip(inv / eq.to_numpy(), 0, 1)))
        curves["현행"][strat] = eq
        for n, k in alts.items():
            ix = (1 + al[k].reindex(eq.index).fillna(0)).cumprod().to_numpy()
            curves[n][strat] = pd.Series(ic.overlay(eq.to_numpy(float), inv, ix, np.ones(len(eq), bool)), index=eq.index)
    f = lambda t: f"{t[0]:.1f}/{t[1]:.0f}/{t[2]:.2f}"
    end = min(e.index[-1] for e in curves["현행"].values())
    beg = max(e.index[0] for e in curves["현행"].values())
    print("전략", {k: f"{v:.0%}" for k, v in share.items()}, "기간", beg.date(), end.date())
    ps = [("2020.3~23", beg, "2023-12-31"), ("2024~26", "2024-01-01", end), ("전체", beg, end)]
    rows, sysr = [], {}
    for n, c in curves.items():
        r = pd.DataFrame({k: v.pct_change() for k, v in c.items()}).loc[beg:end].fillna(0).mean(axis=1)
        sysr[n] = r
        e = (1 + r).cumprod()
        rows.append({"8전략 동일비중 + 남는 현금": n, **{p: f(st(e.loc[a:b])) for p, a, b in ps}})
    for n, k in [("(참고) GTAA B 단독", "gtaaB"), ("(참고) 정적 B 단독", "staticB"), ("(참고) KOSPI 단독", "KOSPI")]:
        e = (1 + al[k].loc[beg:end]).cumprod()
        rows.append({"8전략 동일비중 + 남는 현금": n, **{p: f(st(e.loc[a:b])) for p, a, b in ps}})
    print("CAGR%/MDD%/샤프"); print(pd.DataFrame(rows).to_string(index=False))
    print("\n전략별 전체구간"); print(pd.DataFrame({n: {k: f(st(v.loc[beg:end])) for k, v in c.items()} for n, c in curves.items()}).to_string())
    rng = np.random.default_rng(7)                       # 월 단위 블록(3개월) 부트스트랩: 개선폭이 0보다 큰 비율
    m = pd.DataFrame(sysr).add(1).resample("ME").prod().sub(1)
    print("\n연환산 개선폭(현행 대비) 부트스트랩 5~95%, 0 초과 비율")
    for n in list(alts):
        d = (np.log1p(m[n]) - np.log1p(m["현행"])).to_numpy()
        b = [d[(rng.integers(0, len(d), len(d) // 3 + 1)[:, None] + np.arange(3)).ravel()[:len(d)] % len(d)].mean() * 1200 for _ in range(4000)]
        print(f"  {n}: {d.mean()*1200:+.1f}%p [{np.percentile(b,5):+.1f}, {np.percentile(b,95):+.1f}] {np.mean(np.array(b)>0):.0%}  개선 연도 "
              + " ".join(f"{y}:{g:+.1f}" for y, g in pd.Series(d, index=m.index).groupby(m.index.year).sum().mul(100).items()))


if __name__ == "__main__":
    main()
