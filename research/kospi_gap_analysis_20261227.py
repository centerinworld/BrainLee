#!/usr/bin/env python3
"""2024년 이후 전략이 KOSPI를 못 따라가는 이유 (읽기 전용 연구, 2026-12-27). 투자 권유가 아니다.

① 시장: KOSPI 상승이 몇 종목에서 나왔는가(시총가중 vs 상위2 제외 vs 동일가중, 월별 리밸런싱)
② 전략: 매수 금액이 어느 시총 구간에 들어갔고, 구간별로 KOSPI 대비 얼마였는가
대상 거래는 `idle_cash_index_overlay_20261227`가 검증한 8개 run.

시총 = (마지막으로 알려진 상장주식수) × 그 달 종가. `stock_price_daily.market_cap`이 2025-10~2026-09에 비어 있어서다.
실행: venv/bin/python research/kospi_gap_analysis_20261227.py → research_outputs/kospi_gap_analysis_20261227.md
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
OUT = ROOT / "research_outputs" / "kospi_gap_analysis_20261227.md"
RUNS_FROM = ROOT / "research_outputs" / "idle_cash_index_overlay_20261227.md"
SPLIT = pd.Timestamp("2024-01-01")
START = pd.Timestamp("2020-03-01")
TOP2 = ("005930", "000660")
BUCKETS = ["KOSPI 상위2", "KOSPI 3~50위", "KOSPI 51~200위", "KOSPI 201위~", "KOSDAQ"]


def bucket_of(market: str, kospi_rank: float, code: str) -> str:
    if market != "KOSPI":
        return "KOSDAQ"
    if code in TOP2:
        return BUCKETS[0]
    if kospi_rank <= 50:
        return BUCKETS[1]
    return BUCKETS[2] if kospi_rank <= 200 else BUCKETS[3]


def monthly_index(ret: pd.DataFrame, cap: pd.DataFrame, members: pd.DataFrame, *, equal=False, exclude=()) -> pd.Series:
    """월초 시총(전월 말 값)으로 가중한 월 수익률. 수익률 +300% 초과·-95% 미만은 단위 오류로 보고 뺀다."""
    out = {}
    for prev, cur in zip(ret.index[:-1], ret.index[1:]):
        r = ret.loc[cur]
        ok = members.loc[prev] & r.between(-0.95, 3.0) & (cap.loc[prev] > 0)
        codes = ok[ok].index.difference(list(exclude))
        if not len(codes):
            continue
        w = np.ones(len(codes)) if equal else cap.loc[prev, codes].to_numpy(float)
        out[cur] = float(np.dot(r[codes].to_numpy(float), w) / w.sum())
    return pd.Series(out)


def cagr(monthly: pd.Series) -> float:
    if monthly.empty:
        return float("nan")
    return (float(np.prod(1 + monthly)) ** (12 / len(monthly)) - 1) * 100


def load():
    from db_compat import connect_primary_db

    run_ids = re.findall(r"\(run ([0-9a-f]+),", RUNS_FROM.read_text(encoding="utf-8"))
    conn = connect_primary_db(timeout=120, readonly=True)
    try:
        month_ends = [tuple(r)[0] for r in conn.execute(
            "SELECT MAX(date)::text FROM price_history WHERE stock_code='^KS11' AND date::text>='2020-01-01' "
            "GROUP BY left(date::text,7) ORDER BY 1").fetchall()]
        marks = ",".join("?" * len(month_ends))
        px = [tuple(r) for r in conn.execute(
            f"SELECT stock_code, date::text, close FROM price_history WHERE close>0 AND date::text IN ({marks})",
            month_ends).fetchall()]
        caps = [tuple(r) for r in conn.execute(
            f"SELECT stock_code, bas_dt::text, market, close_price, market_cap FROM stock_price_daily "
            f"WHERE bas_dt::text IN ({marks})", [d.replace("-", "")[:8] for d in month_ends]).fetchall()]
        trades = []
        for run_id in run_ids:
            row = conn.execute("SELECT strategy, trades_json FROM backtest_runs WHERE run_id=?", (run_id,)).fetchone()
            data = json.loads(row[1] or "[]")
            for t in (data.get("trades", data) if isinstance(data, dict) else data):
                trades.append(dict(t, strategy=row[0]))
        return px, caps, trades, len(run_ids)
    finally:
        conn.close()


def main() -> int:
    px, caps, trades, n_runs = load()
    price = pd.DataFrame(px, columns=["code", "date", "close"])
    price["date"] = pd.to_datetime(price["date"].str[:10])
    price = price.drop_duplicates(["date", "code"]).pivot(index="date", columns="code", values="close").astype(float)
    kospi = price["^KS11"]
    daily = pd.DataFrame(caps, columns=["code", "date", "market", "raw_close", "cap"])
    daily["date"] = pd.to_datetime(daily["date"].str[:8], format="%Y%m%d")
    daily = daily.drop_duplicates(["date", "code"])
    daily["shares"] = np.where((daily.cap > 0) & (daily.raw_close > 0), daily.cap / daily.raw_close, np.nan)

    def wide(col):
        return daily.pivot(index="date", columns="code", values=col).reindex(price.index)

    # bfill: 2020년은 market_cap이 비어 있어 첫 2021년 값을 거꾸로 씀(주식수는 거의 안 변함)
    shares = wide("shares").astype(float).ffill().bfill()
    raw = wide("raw_close").astype(float)
    market = wide("market").ffill()
    # KRX 일별이 지수보다 하루 늦으면 마지막 달은 시세 종가로 채운다(최근 값은 수정주가와 같다)
    if raw.iloc[-1].notna().sum() < 1000:
        raw.iloc[-1] = price.reindex(columns=raw.columns).iloc[-1]
    listed = raw.notna() & (raw > 0)
    cap = (shares * raw).where(listed)
    codes = cap.columns.intersection(price.columns)
    cap, market, listed = cap[codes], market[codes], listed[codes]
    ret = price[codes].pct_change(fill_method=None)
    is_kospi = (market == "KOSPI") & listed
    rank = cap.where(is_kospi).rank(axis=1, ascending=False)

    short = [str(d.date()) for d in price.index[1:] if listed.loc[d].sum() < 2000]
    if short:
        print("주의: 종목 수가 적은 월말", short)
    lines = ["# 2024년 이후 전략이 KOSPI를 못 따라간 이유 (2026-12-27)", "",
             "읽기 전용 연구. 투자 권유가 아니다. 연환산 수익률 %, 월별 리밸런싱(지수 계산은 근사).", "",
             "## ① 시장: 상승이 어디서 나왔는가", "",
             "| 구간 | KOSPI 지수 | 시총가중(재계산) | 상위2 제외 | KOSPI 동일가중 | 전 종목 동일가중 | 상위2 비중(시작→끝) | KOSPI를 이긴 종목 비율 |",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    market_stats = {}
    for label, lo, hi in (("2020-03~2023-12", START, SPLIT), ("2024-01~", SPLIT, pd.Timestamp("2100-01-01"))):
        idx = price.index[(price.index >= lo - pd.Timedelta(days=40)) & (price.index < hi)]
        r, c, k, a = ret.loc[idx], cap.loc[idx], is_kospi.loc[idx], listed.loc[idx]
        kospi_m = kospi.loc[idx].pct_change().dropna()
        first, last = idx[0], idx[-1]
        total = (price.loc[last, codes] / price.loc[first, codes] - 1)[listed.loc[first]].dropna()
        total = total[total.between(-0.99, 50)]
        beat = float((total > kospi[last] / kospi[first] - 1).mean()) * 100
        share = [float(c.loc[d][list(TOP2)].sum() / c.loc[d][k.loc[d]].sum()) * 100 for d in (first, last)]
        vals = [cagr(kospi_m), cagr(monthly_index(r, c, k)), cagr(monthly_index(r, c, k, exclude=TOP2)),
                cagr(monthly_index(r, c, k, equal=True)), cagr(monthly_index(r, c, a, equal=True))]
        market_stats[label] = dict(zip(("index", "capw", "ex2", "eqk", "eqa"), vals), beat=beat, share=share)
        lines.append(f"| {label} | " + " | ".join(f"{v:.1f}" for v in vals)
                     + f" | {share[0]:.0f}% → {share[1]:.0f}% | {beat:.0f}% |")

    rows = []
    for t in trades:
        code = str(t.get("stock_code") or "")
        entry, exit_ = pd.Timestamp(str(t.get("entry_date"))[:10]), str(t.get("exit_date") or "")[:10]
        qty, p_in = float(t.get("qty") or 0), float(t.get("entry_price") or 0)
        prior = price.index[price.index < entry]
        if code not in cap.columns or qty <= 0 or p_in <= 0 or not len(prior) or not exit_:
            continue
        d = prior[-1]
        if not listed.at[d, code]:
            continue
        end = price.index[price.index <= pd.Timestamp(exit_)]
        own = float(t.get("profit_pct") or 0)
        # 지수는 월말 값뿐이라 진입·청산이 속한 구간의 월말끼리 비교한다(근사)
        bench = (kospi[end[-1]] / kospi[d] - 1) * 100 if len(end) and end[-1] >= d else 0.0
        rows.append(dict(period="valid" if entry >= SPLIT else "train", bucket=bucket_of(market.at[d, code], rank.at[d, code], code),
                         amount=qty * p_in, ret=own, excess=own - bench, strategy=t["strategy"]))
    df = pd.DataFrame(rows)
    weights = {}
    lines += ["", f"## ② 전략: 매수 금액이 간 곳 ({n_runs}개 전략, 거래 {len(df):,}건)", "",
              "| 시총 구간 | 매수금액 비중 2020~23 | 2024~ | 거래당 평균수익 2020~23 | 2024~ | 지수 시총 비중(최근) |",
              "|---|---:|---:|---:|---:|---:|"]
    last = price.index[-1]
    k_last = cap.loc[last][is_kospi.loc[last]]
    for b in BUCKETS:
        if b == "KOSDAQ":
            idx_w = "-"
        else:
            in_b = [c for c in k_last.index if bucket_of("KOSPI", rank.at[last, c], c) == b]
            idx_w = f"{k_last[in_b].sum() / k_last.sum() * 100:.0f}%"
        cells = []
        for metric in ("share", "ret"):
            for period in ("train", "valid"):
                sub = df[(df.period == period) & (df.bucket == b)]
                total = df[df.period == period].amount.sum()
                if metric == "share":
                    weights[(b, period)] = sub.amount.sum() / total * 100 if total else 0.0
                    cells.append(f"{weights[(b, period)]:.0f}%")
                else:
                    cells.append(f"{sub.ret.mean():.1f}% ({len(sub)}건)" if len(sub) else "-")
        lines.append(f"| {b} | " + " | ".join(cells) + f" | {idx_w} |")
    lines += ["", "## 한계", "",
              "- 2020년은 시총 원자료가 비어 있어 이후 주식수를 거꾸로 적용했다.",
              "- 상장폐지 종목이 시세에 없으면 동일가중 수익률은 실제보다 높게 나온다.",
              "- ②는 거래당 수익이며 보유기간이 구간마다 다르다. 원인 증명이 아니라 분포 비교다.", ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
