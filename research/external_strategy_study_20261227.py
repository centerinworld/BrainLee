#!/usr/bin/env python3
"""외부에 공개된 전략 규칙을 한국 전 종목(상장폐지 포함)에 같은 조건으로 적용해 비교한다(읽기 전용).

- 가격: stock_price_daily 공식 등락률(기준가 대비, 액면분할·증자 반영). 이 자료로 재구성한 KOSPI는 실제 지수와 일별 상관 0.9996.
- 유니버스: 그 시점 시가총액 상위 200 보통주(스팩·리츠 제외, 20일 중앙 거래대금 10억 이상, 이력 260일 이상).
- 신호는 t일 종가, 체결은 t+1일 종가. 비용은 수수료 0.015% + 연도별 거래세 + 시총별 슬리피지(편도).
- 배당은 지수·전략 모두 제외, 현금 이자는 0%로 둔다. 매개변수는 공개 규칙 그대로이며 결과를 보고 고르지 않았다.
사용: external_strategy_study_20261227.py CACHE_DIR [비용배수]   (CACHE_DIR = m_*.pkl, names.pkl, ix.pkl, px/)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

TOP_N, UNIV_N = 20, 200
PERIODS = [("2011~15", "2011-02-01", "2015-12-31"), ("2016~19", "2016-01-01", "2019-12-31"),
           ("2020~23", "2020-01-01", "2023-12-31"), ("2024~26", "2024-01-01", "2026-12-31"),
           ("전체", "2011-02-01", "2026-12-31")]


def sell_tax(d: pd.Timestamp) -> float:
    if d < pd.Timestamp("2019-06-03"):
        return 0.0030
    return {2019: .0025, 2020: .0025, 2021: .0023, 2022: .0023, 2023: .0020, 2024: .0018, 2025: .0015}.get(d.year, .0020)


def slippage(cap: np.ndarray) -> np.ndarray:
    return np.select([cap >= 1e12, cap >= 1e11, cap >= 1e10], [.001, .002, .004], .008)


class Market:
    def __init__(self, cache: str, first="2010-01-01"):
        S = Path(cache)
        rd = lambda k: pd.read_pickle(S / f"m_{k}.pkl")
        names = pd.read_pickle(S / "names.pkl")
        cap = rd("cap")
        common = [c for c in cap.columns if c.endswith("0") and names.mkt[c] != "KONEX"
                  and "스팩" not in names.name[c] and "리츠" not in names.name[c]]
        # 한 번이라도 시총 400위 안에 든 종목만 남겨 계산량을 줄인다(선정은 매 시점 순위로 다시 한다)
        ever = (cap[common].iloc[::20].rank(axis=1, ascending=False) <= 400).any()
        cols = list(ever[ever].index)
        self.cap, self.names = cap[cols], names
        r = rd("ret")[cols].astype(float)
        self.ret = r.mask(r > 0.31, 0.0)          # 상한가 초과 상승(재상장 기준가 등)은 이익으로 치지 않는다. 하락은 유지
        self.amt = rd("amt")[cols]
        self.listed = self.ret.notna()
        self.adj = (1 + self.ret.fillna(0)).cumprod().where(self.listed)
        self.idx = self.adj.index
        self.kospi = pd.read_pickle(S / "ix.pkl")["^KS11"].reindex(self.idx).ffill()
        amt20 = self.amt.rolling(20, min_periods=15).median()
        hist = self.listed.rolling(260, min_periods=1).sum() >= 255
        ok = hist & (amt20 >= 1e9) & (self.amt > 0)
        self.univ = self.cap.where(ok).rank(axis=1, ascending=False) <= UNIV_N


def month_ends(idx):
    s = pd.Series(idx, index=idx)
    return list(s.groupby([idx.year, idx.month]).last())


def week_ends(idx):
    s = pd.Series(idx, index=idx)
    iso = idx.isocalendar()
    return list(s.groupby([iso.year.values, iso.week.values]).last())


def simulate(m: Market, targets: dict, cost_mult=1.0):
    """targets: {신호일: 비중 Series}. t+1 종가에 체결. 일별 수익률과 연 회전율을 돌려준다."""
    idx, R, C = m.idx, m.ret.fillna(0).to_numpy(), m.cap.ffill().to_numpy()
    col = {c: i for i, c in enumerate(m.adj.columns)}
    pos = {d: i for i, d in enumerate(idx)}
    plan = {}
    for d, w in targets.items():
        v = np.zeros(R.shape[1])
        for c, x in w.items():
            v[col[c]] = x
        if pos[d] + 1 < len(idx):
            plan[pos[d] + 1] = v
    first = min(plan)
    h, out, turn = np.zeros(R.shape[1]), np.zeros(len(idx)), 0.0
    for i in range(first, len(idx)):
        g = 1 + float(h @ R[i])
        h = h * (1 + R[i]) / g
        cost = 0.0
        if i in plan:
            dlt = plan[i] - h
            nz = np.nonzero(np.abs(dlt) > 1e-6)[0]
            sl = slippage(np.nan_to_num(C[i, nz])) + .00015
            cost = float((np.abs(dlt[nz]) * sl).sum() + np.clip(-dlt[nz], 0, None).sum() * sell_tax(idx[i])) * cost_mult
            turn += np.abs(dlt[nz]).sum() / 2
            h = plan[i].copy()
        out[i] = g * (1 - cost) - 1
    s = pd.Series(out, index=idx).iloc[first + 1:]
    return s, turn / (len(s) / 245)


def stats(r: pd.Series):
    eq = (1 + r).cumprod()
    yrs = len(r) / 245
    vol = r.std() * np.sqrt(245)
    return dict(cagr=(eq.iloc[-1] ** (1 / yrs) - 1) * 100, mdd=float((eq / eq.cummax().clip(lower=1) - 1).min()) * 100,
                vol=vol * 100, sharpe=float(r.mean() * 245 / vol) if vol > 0 else 0.0)


def ew(codes):
    return pd.Series(1 / TOP_N, index=codes) if len(codes) else pd.Series(dtype=float)


def build_targets(m: Market):
    A, R = m.adj, m.ret
    mom = A.shift(21) / A.shift(252) - 1
    vol1y = R.rolling(252, min_periods=200).std()
    hi52 = A / A.rolling(252, min_periods=200).max()
    kr = m.kospi.pct_change()
    k200 = m.kospi > m.kospi.rolling(200).mean()
    T = {k: {} for k in ("모멘텀12-1", "모멘텀12-1+지수200일선", "저변동성", "52주신고가 근접", "잔차모멘텀",
                         "모멘텀50→저변동20", "시총가중 모멘텀")}
    for d in month_ends(m.idx):
        u = m.univ.loc[d]
        cs = u[u].index
        if len(cs) < 100 or d < pd.Timestamp("2011-01-20"):
            continue
        mo = mom.loc[d, cs].dropna().sort_values(ascending=False)
        top = mo.index[:TOP_N]
        T["모멘텀12-1"][d] = ew(top)
        T["모멘텀12-1+지수200일선"][d] = ew(top) if k200[d] else ew([])
        T["저변동성"][d] = ew(vol1y.loc[d, cs].dropna().sort_values().index[:TOP_N])
        T["52주신고가 근접"][d] = ew(hi52.loc[d, cs].dropna().sort_values(ascending=False).index[:TOP_N])
        i = m.idx.get_loc(d)
        w = R.iloc[max(0, i - 251):i - 20][cs].fillna(0)
        x = kr.loc[w.index].fillna(0)
        xc = x - x.mean()
        beta = (w.mul(xc, axis=0)).sum() / (xc ** 2).sum()
        res = w - np.outer(x, beta)
        T["잔차모멘텀"][d] = ew((res.sum() / res.std()).dropna().sort_values(ascending=False).index[:TOP_N])
        T["모멘텀50→저변동20"][d] = ew(vol1y.loc[d, mo.index[:50]].sort_values().index[:TOP_N])
        sel = mo.index[:60]                       # 상위 30%를 시총가중(종목당 최대 25%)
        cw = m.cap.loc[d, sel]
        cw = cw / cw.sum()
        for _ in range(20):
            over = cw > .25
            if not (cw > .2501).any():
                break
            rest = 1 - .25 * over.sum()
            cw = cw.where(~over, .25)
            cw[~over] = cw[~over] / cw[~over].sum() * rest
        T["시총가중 모멘텀"][d] = cw
    return T, k200


def clenow(m: Market, k200):
    """Clenow: 90일 지수회귀 기울기×R², 100일선 위, 90일 내 15% 갭 없음, 변동성 역비례, 지수 200일선 아래면 신규 매수 금지."""
    L = np.log(m.adj)
    ma100 = m.adj.rolling(100).mean()
    big = (m.ret.abs() > .15).rolling(90).sum()
    v20 = m.ret.abs().rolling(20).mean()          # ATR 대용(종가 기준 평균 절대 등락률)
    x = np.arange(90) - 44.5
    sxx = (x ** 2).sum()
    T, held = {}, []
    for d in week_ends(m.idx):
        u = m.univ.loc[d]
        cs = u[u].index
        if len(cs) < 100 or d < pd.Timestamp("2011-01-20"):
            continue
        i = m.idx.get_loc(d)
        Y = L.iloc[i - 89:i + 1][cs].dropna(axis=1)
        yc = Y - Y.mean()
        b = (yc.mul(x, axis=0)).sum() / sxx
        r2 = (b ** 2 * sxx) / (yc ** 2).sum()
        score = ((np.exp(b * 250) - 1) * r2).sort_values(ascending=False)
        good = score[(m.adj.loc[d, score.index] > ma100.loc[d, score.index]) & (big.loc[d, score.index] == 0) & (score > 0)]
        ranked = list(good.index)
        keep = [c for c in held if c in set(ranked[:40])]      # 상위 20% 밖이거나 조건 이탈이면 매도
        if k200[d]:
            keep += [c for c in ranked if c not in keep][:max(0, TOP_N - len(keep))]
        held = keep
        w = (.001 * 1.0 / v20.loc[d, held].clip(lower=.004)) if held else pd.Series(dtype=float)
        w = w.clip(upper=.10)
        T[d] = w / w.sum() if len(w) and w.sum() > 1 else w
    return T


def overlay(r: pd.Series, target=.15, look=60, cost=.0015):
    """변동성 목표 비중(최대 100%). 전일까지의 변동성만 쓴다."""
    w = (target / (r.rolling(look).std() * np.sqrt(245))).clip(upper=1).shift(1).fillna(0)
    ws = w.copy()                                  # 5%p 넘게 바뀔 때만 조정
    cur = 0.0
    for i, v in enumerate(w.to_numpy()):
        if abs(v - cur) > .05:
            cur = v
        ws.iloc[i] = cur
    return ws * r - ws.diff().abs().fillna(0) * cost


def etf_strategies(cache: str, cost=.0010):
    """국내 상장 ETF 자산배분: 코스피200·나스닥100·국채10년·금. 월말 신호, 다음 날 종가 체결."""
    S = Path(cache)
    codes = {"069500": "K200", "133690": "NDX", "148070": "KTB10", "132030": "GOLD"}
    p = pd.concat([pd.read_pickle(S / f"px/{y}.pkl").query("code in @codes") for y in range(2015, 2027)])
    p = p.pivot(index="date", columns="code", values="close").rename(columns=codes).sort_index().dropna()
    r = p.pct_change().fillna(0)
    bad = (r.abs() > .31)                         # 2026-07-31 코스피200 +20%는 실제 등락
    r = r.mask(bad, 0.0)
    a = (1 + r).cumprod()
    ma = a.rolling(200).mean()
    m12 = a / a.shift(245) - 1
    W = {"정적 4자산 균등": {}, "Faber GTAA(200일선)": {}, "Antonacci 듀얼모멘텀": {}}
    for d in month_ends(a.index):
        if a.index.get_loc(d) < 246:
            continue
        W["정적 4자산 균등"][d] = pd.Series(.25, index=a.columns)
        W["Faber GTAA(200일선)"][d] = pd.Series(.25, index=a.columns) * (a.loc[d] > ma.loc[d])
        best = m12.loc[d, ["K200", "NDX"]].idxmax()
        pick = best if m12.loc[d, best] > 0 else "KTB10"
        W["Antonacci 듀얼모멘텀"][d] = pd.Series({c: float(c == pick) for c in a.columns})
    out = {}
    for k, t in W.items():
        w = pd.DataFrame(t).T.reindex(a.index).ffill().shift(1).fillna(0)   # t+1 종가 체결 → t+2 수익부터
        w = w.shift(1).fillna(0)
        s = (w * r).sum(axis=1) - w.diff().abs().sum(axis=1).fillna(0) * cost
        out[k] = s[s.index > min(t)].iloc[2:]
    return out, int(bad.sum().sum())


def main():
    cache, mult = sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
    m = Market(cache)
    T, k200 = build_targets(m)
    T["Clenow 추세모멘텀"] = clenow(m, k200)
    series, turn = {}, {}
    for k, t in T.items():
        series[k], turn[k] = simulate(m, t, mult)
    kr = m.kospi.pct_change().fillna(0)
    series["KOSPI 보유"], turn["KOSPI 보유"] = kr.loc["2011-02-01":], 0
    me = set(month_ends(m.idx))
    sig = pd.Series([float(k200[d]) if d in me else np.nan for d in m.idx], index=m.idx).ffill().shift(2).fillna(0)
    series["KOSPI 200일선(Faber)"] = (sig * kr - sig.diff().abs().fillna(0) * .001 * mult).loc["2011-02-01":]
    series["KOSPI 변동성목표15%"] = overlay(kr, cost=.001 * mult).loc["2011-02-01":]
    series["모멘텀12-1+변동성목표20%"] = overlay(series["모멘텀12-1"], target=.20, cost=.002 * mult)
    etf, bad = etf_strategies(cache, .0010 * mult)
    series.update(etf)
    pd.DataFrame(series).to_pickle(Path(cache) / f"series_x{mult:g}.pkl")
    rows = []
    for k, s in series.items():
        row = {"전략": k, "회전율/년": round(turn.get(k, np.nan), 1)}
        for n, a, b in PERIODS:
            z = s.loc[a:b].dropna()
            if len(z) < 200:
                row[n] = "-"
                continue
            q = stats(z)
            row[n] = f"{q['cagr']:.1f}/{q['mdd']:.0f}/{q['sharpe']:.2f}"
        rows.append(row)
    t = pd.DataFrame(rows)
    print(f"비용 x{mult:g} · CAGR%/MDD%/샤프 · ETF 이상등락 제외 {bad}건")
    print(t.to_string(index=False))
    (Path(cache) / f"table_x{mult:g}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
