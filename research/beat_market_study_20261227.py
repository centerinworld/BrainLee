#!/usr/bin/env python3
"""KOSPI를 넘는 전략·조건이 있는지 검증 (읽기 전용, 2026-12-27). 투자 권유가 아니다.

결과를 보기 전에 정한 기준
  · '시장'은 KOSPI 가격지수(^KS11). 전략도 배당을 넣지 않았다.
  · 상회 = 학습(2020-03~2023)과 검증(2024~) 둘 다 CAGR > KOSPI, 달력연도 7개 중 5개 이상 상회, 비용 반영.
  · 거래 조건은 아래 CONDITIONS 만 본다. 채택 = 두 구간 모두 거래 초과수익 평균 > 0 이고 월 단위 t > 1.
  · 조건·전략을 여러 개 보므로 우연히 통과하는 것이 생긴다. 통과 개수를 그대로 적는다.

실행: venv/bin/python research/beat_market_study_20261227.py <sink_dir>   (beat_market_curves 결과)
출력: <sink_dir>/beat_market.md
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "research")]
import idle_cash_index_overlay_20261227 as ic  # noqa: E402
from beat_market_trades_20261227 import round_trips  # noqa: E402

SPLIT = pd.Timestamp("2024-01-01")
TOP2 = ("005930", "000660")
SWITCH_COST = 0.006  # 주식 묶음을 켜고 끌 때 투자비중에 곱하는 왕복 비용
LOOKBACK = int(os.environ.get("BM_LOOKBACK", "63"))  # 전환 규칙의 비교 기간(민감도 확인용)
BASE_STRATEGY = "전략 단독(남는 돈은 현금)"


def query(conn, sql, params=()):
    return [tuple(r) for r in conn.execute(sql, params).fetchall()]


def load(sink: Path):
    from db_compat import connect_primary_db

    runs = {p.stem: json.loads(p.read_text()) for p in sorted((sink / "runs").glob("*.json"))}
    for run in runs.values():
        run["raw_trades"] = run["trades"]
        run["trades"] = round_trips(run["raw_trades"])
    codes = sorted({str(t["stock_code"]) for r in runs.values() for t in r["trades"] if t.get("stock_code")})
    conn = connect_primary_db(timeout=900, readonly=True)
    try:
        import backtest_equity

        for run in runs.values():  # 곡선이 없는 전략(sector_focus)은 왕복 거래+시세로 재구성
            if len(run["curve"]) < 1000 and run["trades"]:
                run["curve"] = dict(backtest_equity.mtm_curve_from_trades(
                    conn, run["trades"], "2020-03-01", "2026-12-22", 1e8, 1e7))
        holdings = query(conn, """SELECT strategy, stock_code, entry_date, COALESCE(sold_at,''), buy_price, sold_price
                                    FROM peak_holding WHERE buy_price>0 AND entry_date IS NOT NULL
                                     AND stock_code IS NOT NULL""")
        live_codes = sorted({r[1] for r in holdings if not r[3]})
        all_codes = sorted(set(codes) | set(live_codes) | set(TOP2))
        marks = ",".join("?" * len(all_codes))
        index = query(conn, "SELECT date::text, close FROM price_history WHERE stock_code='^KS11' AND close>0 "
                            "AND date::text>='2018-01-01' ORDER BY date")
        closes = query(conn, f"SELECT stock_code, date::text, close FROM price_history WHERE close>0 "
                             f"AND date::text>='2019-01-01' AND stock_code IN ({marks})", all_codes)
        official = query(conn, f"SELECT stock_code, bas_dt, change_pct FROM stock_price_daily "
                               f"WHERE bas_dt>='20190101' AND stock_code IN ({marks})", all_codes)
        breadth = query(conn, "SELECT bas_dt, AVG(change_pct) FROM stock_price_daily WHERE bas_dt>='20190101' "
                              "AND change_pct BETWEEN -31 AND 31 AND market IN ('KOSPI','KOSDAQ') GROUP BY bas_dt")
        entry_days = sorted({str(t["entry_date"])[:10].replace("-", "") for r in runs.values() for t in r["trades"]
                             if t.get("entry_date")})
        day_marks = ",".join("?" * len(entry_days))
        ranks = query(conn, f"""SELECT bas_dt, stock_code, market,
                                       RANK() OVER (PARTITION BY bas_dt, market ORDER BY shares*close_price DESC)
                                  FROM stock_price_daily WHERE bas_dt IN ({day_marks})
                                   AND shares>0 AND close_price>0""", entry_days)
    finally:
        conn.close()
    return runs, index, closes, official, breadth, ranks, holdings


def day(value) -> pd.Timestamp:
    return pd.Timestamp(str(value)[:10]) if "-" in str(value) else pd.to_datetime(str(value)[:8], format="%Y%m%d")


def cagr(curve: pd.Series) -> float:
    years = (curve.index[-1] - curve.index[0]).days / 365
    return ((curve.iloc[-1] / curve.iloc[0]) ** (1 / years) - 1) * 100


def mdd(curve: pd.Series) -> float:
    return float((curve / curve.cummax() - 1).min()) * 100


def boot_positive(excess_monthly: np.ndarray, seed: int = 7) -> float:
    """월 초과수익(로그)의 3개월 블록 부트스트랩에서 평균 > 0 인 비율."""
    rng = np.random.default_rng(seed)
    n = len(excess_monthly)
    hits = 0
    for _ in range(4000):
        idx = (rng.integers(0, n, n // 3 + 1)[:, None] + np.arange(3)).ravel()[:n] % n
        hits += excess_monthly[idx].mean() > 0
    return hits / 4000


def month_t(frame: pd.DataFrame) -> tuple[float, float, int]:
    """(거래 평균 초과수익, 진입월 평균들의 t값, 거래 수)."""
    if frame.empty:
        return float("nan"), float("nan"), 0
    monthly = frame.groupby(frame.entry.dt.to_period("M")).excess.mean()
    t = monthly.mean() / (monthly.std(ddof=1) / np.sqrt(len(monthly))) if len(monthly) > 2 else float("nan")
    return float(frame.excess.mean()), float(t), len(frame)


def main() -> int:
    sink = Path(sys.argv[1]).resolve()
    runs, index, closes, official, breadth, ranks, holdings = load(sink)

    kospi = pd.Series({day(d): float(c) for d, c in index}).sort_index()
    px = pd.DataFrame(closes, columns=["code", "date", "close"])
    px["date"] = px["date"].map(day)
    px = px.drop_duplicates(["date", "code"]).pivot(index="date", columns="code", values="close").astype(float)
    off = pd.DataFrame(official, columns=["code", "date", "chg"])
    off["date"] = pd.to_datetime(off["date"].str[:8], format="%Y%m%d")
    chg = off.drop_duplicates(["date", "code"]).pivot(index="date", columns="code", values="chg").astype(float)
    chg = chg.reindex(kospi.index) / 100
    adj = (1 + chg.where(chg.abs() <= 0.31, 0).fillna(0)).cumprod().where(chg.notna().cumsum() > 0)
    ew_ret = pd.Series({day(d): float(v) / 100 for d, v in breadth}).reindex(kospi.index).fillna(0)
    ew = (1 + ew_ret).cumprod()
    top2 = adj[list(TOP2)].pct_change(fill_method=None).mean(axis=1)
    top2 = (1 + top2.fillna(0)).cumprod()

    # ---- 진입 전날까지 알 수 있는 조건(모두 1일 지연) ----
    vol20 = kospi.pct_change().rolling(20).std()
    market_state = pd.DataFrame({
        "KOSPI>MA200": kospi > kospi.rolling(200).mean(),
        "KOSPI>MA60": kospi > kospi.rolling(60).mean(),
        "KOSPI 3개월 상승": kospi.pct_change(63) > 0,
        "KOSPI 변동성 높음": vol20 > vol20.expanding(250).median(),
        "중소형 우위(동일가중>KOSPI, 3개월)": ew.pct_change(63) > kospi.pct_change(63),
        "삼성·하이닉스 약세(3개월)": top2.pct_change(63) <= kospi.pct_change(63),
    }).shift(1)
    stock_state = {
        "종목 6개월 상대강도>KOSPI": (adj.pct_change(126, fill_method=None).sub(kospi.pct_change(126), axis=0) > 0).shift(1),
        "52주 고점 10% 이내": (adj >= adj.rolling(252, min_periods=120).max() * 0.9).shift(1),
        "종목>MA200": (adj > adj.rolling(200, min_periods=150).mean()).shift(1),
    }
    rank_map = {(d, c): (m, int(r)) for d, c, m, r in ranks}

    def asof(s: pd.Series, when: pd.Timestamp) -> float:
        v = s.asof(when)
        return float(v) if pd.notna(v) else float("nan")

    records = []
    for strategy, run in runs.items():
        for t in run["trades"]:
            if not (t.get("stock_code") and t.get("entry_date") and t.get("exit_date") and t.get("profit_pct") is not None):
                continue
            entry, exit_ = day(t["entry_date"]), day(t["exit_date"])
            code = str(t["stock_code"])
            bench = (asof(kospi, min(exit_, kospi.index[-1])) / asof(kospi, entry) - 1) * 100
            row = {"strategy": strategy, "code": code, "entry": entry, "ret": float(t["profit_pct"]),
                   "bench": bench, "excess": float(t["profit_pct"]) - bench, "days": (exit_ - entry).days}
            pos = kospi.index.searchsorted(entry, side="right") - 1
            date = kospi.index[pos]
            for name in market_state.columns:
                row[name] = market_state.at[date, name]
            for name, table in stock_state.items():
                row[name] = table.at[date, code] if code in table.columns else np.nan
            market, rank = rank_map.get((str(t["entry_date"])[:10].replace("-", ""), code), (None, None))
            row["KOSDAQ"] = None if market is None else market == "KOSDAQ"
            row["KOSPI 시총 50위 이내"] = None if market is None else (market == "KOSPI" and rank <= 50)
            row["KOSPI 51~200위"] = None if market is None else (market == "KOSPI" and 50 < rank <= 200)
            records.append(row)
    trades = pd.DataFrame(records).dropna(subset=["excess"])
    lost = [f"{n} {sum(1 for t in r['trades'] if '전액손실' in str(t['exit_reason']))}건" for n, r in runs.items()
            if any('전액손실' in str(t['exit_reason']) for t in r['trades'])]
    CONDITIONS = list(market_state.columns) + list(stock_state) + ["KOSDAQ", "KOSPI 시총 50위 이내", "KOSPI 51~200위"]

    lines = ["# KOSPI 상회 조건 검증 (2026-12-27)", "", "투자 권유가 아니다. 초과수익 = 거래 수익 − 같은 보유기간 KOSPI 수익(%p).",
             "", f"거래 {len(trades):,}건, 전략 {trades.strategy.nunique()}개, 평균 보유 {trades.days.mean():.0f}일.",
             f"'시세부재 전액손실' 처리 거래: {', '.join(lost) or '없음'}.", "",
             "## A. 전략별 거래 초과수익", "",
             "| 전략 | 학습 거래 | 학습 평균 | t | 검증 거래 | 검증 평균 | t |", "|---|---:|---:|---:|---:|---:|---:|"]
    for name, g in trades.groupby("strategy"):
        a, b = month_t(g[g.entry < SPLIT]), month_t(g[g.entry >= SPLIT])
        lines.append(f"| {name} | {a[2]} | {a[0]:+.2f} | {a[1]:+.1f} | {b[2]} | {b[0]:+.2f} | {b[1]:+.1f} |")
    a, b = month_t(trades[trades.entry < SPLIT]), month_t(trades[trades.entry >= SPLIT])
    lines.append(f"| **전체** | {a[2]} | {a[0]:+.2f} | {a[1]:+.1f} | {b[2]} | {b[0]:+.2f} | {b[1]:+.1f} |")

    lines += ["", "## B. 진입 조건별 거래 초과수익(전 전략 합산)", "",
              "| 조건 | 값 | 학습 거래 | 학습 평균 | t | 검증 거래 | 검증 평균 | t | 채택 |",
              "|---|---|---:|---:|---:|---:|---:|---:|---|"]
    passed = []
    for cond in CONDITIONS:
        for value, label in ((True, "예"), (False, "아니오")):
            part = trades[trades[cond].map(lambda v: pd.notna(v) and bool(v) is value)]
            a, b = month_t(part[part.entry < SPLIT]), month_t(part[part.entry >= SPLIT])
            ok = a[0] > 0 and b[0] > 0 and a[1] > 1 and b[1] > 1
            if ok:
                passed.append(f"{cond}={label}")
            lines.append(f"| {cond} | {label} | {a[2]} | {a[0]:+.2f} | {a[1]:+.1f} | {b[2]} | {b[0]:+.2f} | {b[1]:+.1f} | "
                         f"{'○' if ok else ''} |")
    lines += ["", f"채택 조건 {len(passed)}개 / {len(CONDITIONS) * 2}칸: {', '.join(passed) or '없음'}", ""]

    pairs = []
    pos_cells = 0
    for name, g in trades.groupby("strategy"):
        for cond in CONDITIONS:
            for value, label in ((True, "예"), (False, "아니오")):
                part = g[g[cond].map(lambda v: pd.notna(v) and bool(v) is value)]
                a, b = month_t(part[part.entry < SPLIT]), month_t(part[part.entry >= SPLIT])
                if a[2] < 60 or b[2] < 60:
                    continue
                pos_cells += 1
                if a[0] > 0 and b[0] > 0 and a[1] > 1 and b[1] > 1:
                    pairs.append((min(a[1], b[1]), name, f"{cond}={label}", a, b))
    lines += ["## C. 전략 × 조건 (두 구간 거래 60건 이상)", "", f"통과 {len(pairs)}개 / 검사 {pos_cells}칸.", "",
              "| 전략 | 조건 | 학습 평균 | t | 검증 평균 | t | 검증 거래 |", "|---|---|---:|---:|---:|---:|---:|"]
    for _, name, cond, a, b in sorted(pairs, reverse=True)[:20]:
        lines.append(f"| {name} | {cond} | {a[0]:+.2f} | {a[1]:+.1f} | {b[0]:+.2f} | {b[1]:+.1f} | {b[2]} |")

    # ---- D. 계좌 단위: 남는 돈을 KOSPI에 두기 + 켜고 끄는 규칙 ----
    portfolios, shares, skipped = {}, {}, []
    for name, run in runs.items():
        eq = pd.Series({day(d): float(v) for d, v in run["curve"].items()}).sort_index()
        eq = eq[eq.index.isin(kospi.index)]
        with_qty = sum(1 for t in run["trades"] if float(t.get("qty") or t.get("shares") or 0) > 0)
        if len(eq) < 1000 or (eq <= 0).any() or with_qty < 0.95 * max(1, len(run["trades"])):
            skipped.append(name)
            continue
        inv = ic.invested_series(run["trades"], eq.index, px)
        if np.mean(inv > eq.to_numpy() * 1.05) > 0.02:
            skipped.append(name)
            continue
        shares[name] = float(np.mean(np.clip(inv / eq.to_numpy(), 0, 1)))
        k = kospi.reindex(eq.index)
        gate200 = (kospi > kospi.rolling(200).mean()).reindex(eq.index).fillna(False).to_numpy(bool)
        portfolios[name] = {
            BASE_STRATEGY: eq,
            "남는 돈 KOSPI": pd.Series(ic.overlay(eq.to_numpy(float), inv, k.to_numpy(float), np.ones(len(eq), bool)), eq.index),
            "남는 돈 KOSPI(200일선 위만)": pd.Series(ic.overlay(eq.to_numpy(float), inv, k.to_numpy(float), gate200), eq.index),
        }

    def add_switches(curves: dict, share: float) -> None:
        core = curves["남는 돈 KOSPI"]
        idx = core.index
        k = kospi.reindex(idx)
        r_core, r_k = core.pct_change().fillna(0), k.pct_change().fillna(0)
        month_end = pd.Series(idx, index=idx).groupby(idx.to_period("M")).last()
        signals = {
            "전환: 중소형 우위일 때만 주식": (ew.pct_change(LOOKBACK) > kospi.pct_change(LOOKBACK)).reindex(idx),
            "전환: 삼성·하이닉스 약세일 때만 주식": (top2.pct_change(LOOKBACK) <= kospi.pct_change(LOOKBACK)).reindex(idx),
            "전환: 최근 6개월 KOSPI를 이겼을 때만 주식": (core.pct_change(2 * LOOKBACK) > k.pct_change(2 * LOOKBACK)),
        }
        for label, signal in signals.items():
            on = pd.Series(False, index=idx)
            state = False
            ends = set(month_end)
            for d in idx:  # 월말 신호 → 다음 거래일부터 적용
                on.at[d] = state
                if d in ends:
                    state = bool(signal.at[d]) if pd.notna(signal.at[d]) else False
            flips = on.astype(int).diff().abs().fillna(0)
            r = r_core.where(on, r_k) - flips * share * SWITCH_COST
            curves[label] = (1 + r).cumprod()

    for name in portfolios:
        add_switches(portfolios[name], shares[name])

    start = max(c[BASE_STRATEGY].index[0] for c in portfolios.values())
    end = min(c[BASE_STRATEGY].index[-1] for c in portfolios.values())
    variants = list(next(iter(portfolios.values())))
    combo = {v: (1 + pd.DataFrame({n: c[v].pct_change() for n, c in portfolios.items()}).loc[start:end].fillna(0)
                 .mean(axis=1)).cumprod() for v in variants}
    portfolios["전 전략 동일비중"] = combo

    lines += ["", "## D. 계좌 단위 (CAGR% / MDD%)", "", f"{start.date()}~{end.date()}. 제외(수량·곡선 부족): {', '.join(skipped) or '없음'}.", ""]
    bench = kospi.loc[start:end]
    years = sorted(set(bench.index.year))
    lines += [f"KOSPI: 학습 {cagr(bench[bench.index < SPLIT]):.1f} / {mdd(bench[bench.index < SPLIT]):.0f}, "
              f"검증 {cagr(bench[bench.index >= SPLIT]):.1f} / {mdd(bench[bench.index >= SPLIT]):.0f}, "
              f"전체 {cagr(bench):.1f} / {mdd(bench):.0f}.", "",
              "| 전략 | 방식 | 투자비중 | 학습 | 검증 | 전체 | 이긴 해 | 초과>0 확률 | 통과 |",
              "|---|---|---:|---:|---:|---:|---:|---:|---|"]
    winners, tested = [], 0
    for name, curves in portfolios.items():
        for variant, curve in curves.items():
            c = curve.loc[start:end]
            tested += 1
            parts = [(c[c.index < SPLIT], bench[bench.index < SPLIT]), (c[c.index >= SPLIT], bench[bench.index >= SPLIT]),
                     (c, bench)]
            won = 0
            for y in years:
                cy, by = c[c.index.year == y], bench[bench.index.year == y]
                won += (cy.iloc[-1] / cy.iloc[0]) > (by.iloc[-1] / by.iloc[0])
            monthly = np.log(c.resample("ME").last()).diff().dropna() - np.log(bench.resample("ME").last()).diff().dropna()
            prob = boot_positive(monthly.to_numpy())
            ok = cagr(parts[0][0]) > cagr(parts[0][1]) and cagr(parts[1][0]) > cagr(parts[1][1]) and won >= 5
            if ok:
                winners.append((prob, name, variant))
            share = f"{shares[name]:.0%}" if name in shares else f"{np.mean(list(shares.values())):.0%}"
            lines.append(f"| {name} | {variant} | {share} | "
                         + " | ".join(f"{cagr(x):.1f} / {mdd(x):.0f}" for x, _ in parts)
                         + f" | {won}/{len(years)} | {prob:.0%} | {'○' if ok else ''} |")
    lines += ["", f"기준 통과 {len(winners)} / {tested}:", ""]
    lines += [f"- {n} — {v} (초과>0 확률 {p:.0%})" for p, n, v in sorted(winners, reverse=True)] or ["- 없음"]

    # ---- E. 실제 가상계좌(전략을 만든 뒤의 기간) ----
    live = []
    for strategy, code, entry, sold_at, buy, sold in holdings:
        e = day(entry)
        if sold_at:
            x, price = day(sold_at), float(sold or 0)
        else:
            last = px[code].dropna() if code in px.columns else pd.Series(dtype=float)
            x, price = kospi.index[-1], float(last.iloc[-1]) if len(last) else 0.0
        if price <= 0 or pd.isna(asof(kospi, e)):
            continue
        ret = (price / float(buy) - 1) * 100
        b = (asof(kospi, x) / asof(kospi, e) - 1) * 100
        live.append({"strategy": strategy, "code": code, "entry": e, "exit": x, "ret": ret, "bench": b,
                     "excess": ret - b})
    live = pd.DataFrame(live).dropna(subset=["excess"])
    unique = live.drop_duplicates(["code", "entry", "exit"])  # 여러 계좌가 같은 거래를 복제한다
    lines += ["", "## E. 실제 가상계좌 거래(보유 포함, 거래비용 미반영)", "",
              f"{live.entry.min().date()}~ 진입. 중복을 뺀 {len(unique)}건: 거래 평균 {unique.ret.mean():+.2f}%, "
              f"같은 기간 KOSPI {unique.bench.mean():+.2f}%, 초과 {unique.excess.mean():+.2f}%p, "
              f"KOSPI를 이긴 거래 {np.mean(unique.excess > 0):.0%}, 손실 거래 {np.mean(unique.ret < 0):.0%}.", "",
              "| 계좌 | 거래 | 평균 수익 | 같은 기간 KOSPI | 초과 |", "|---|---:|---:|---:|---:|"]
    for name, g in sorted(live.groupby("strategy"), key=lambda kv: -len(kv[1])):
        lines.append(f"| {name} | {len(g)} | {g.ret.mean():+.2f} | {g.bench.mean():+.2f} | {g.excess.mean():+.2f} |")

    text = "\n".join(lines) + "\n"
    (sink / ("beat_market.md" if LOOKBACK == 63 else f"beat_market_lb{LOOKBACK}.md")).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
