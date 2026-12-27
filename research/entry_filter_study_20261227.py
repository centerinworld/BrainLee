#!/usr/bin/env python3
"""어떤 진입 조건이 손실을 만드는가 — 저장된 백테스트 거래 전체에 대한 필터 검증 (읽기 전용).

- 특징값은 **진입일 전 거래일** 자료만 쓴다(미래 참조 없음).
- 필터 후보는 결과를 보기 전에 정한 것만 본다. 문턱값을 결과에 맞춰 고치지 않는다.
- 채택 후보 = 학습(~2023)·검증(2024~) **양쪽에서** 전략의 2/3 이상이 거래당 평균수익 개선.
- 한계: 거래를 빼면 그 자리에 다른 종목이 들어갈 수 있어, 채택 전에는 엔진 재실행이 필요하다.
실행: venv/bin/python research/entry_filter_study_20261227.py → research_outputs/entry_filter_study_20261227.{md,csv}
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
OUT = ROOT / "research_outputs" / "entry_filter_study_20261227"
CACHE = ROOT / "research_outputs" / "entry_filter_study_20261227_trades.csv"
SPLIT = "2024-01-01"
STRATEGIES = ["contract_momentum", "earnings_conviction", "golden_cross", "megatrend", "minervini",
              "moonshot_turnaround", "recovery", "se_momentum", "sector_focus", "v1_value", "v10", "v11",
              "v2", "v4", "v5", "v8"]

FILTERS = {
    "KOSPI<MA60 차단": lambda d: d.kospi_gap60 < 0,
    "KOSPI<MA20 차단": lambda d: d.kospi_gap20 < 0,
    "KOSPI 20일 -5% 이하 차단": lambda d: d.kospi_ret20 <= -0.05,
    "KOSDAQ종목 & KOSDAQ<MA60 차단": lambda d: (d.market == "KOSDAQ") & (d.kosdaq_gap60 < 0),
    "KOSDAQ 종목 전부 차단": lambda d: d.market == "KOSDAQ",
    "종목<60일선 차단": lambda d: d.gap60 < 0,
    "종목<120일선 차단": lambda d: d.gap120 < 0,
    "20일 +30% 초과(추격) 차단": lambda d: d.ret20 > 0.30,
    "20일 하락 종목 차단": lambda d: d.ret20 < 0,
    "52주 고점 -30% 아래 차단": lambda d: d.from_high < -0.30,
    "전일 등락 +3% 미만 차단": lambda d: d.ret1 < 0.03,
    "전일 +15% 이상 급등 차단": lambda d: d.ret1 >= 0.15,
    "20일 평균거래대금 10억 미만 차단": lambda d: d.value20 < 1e9,
    "일변동성 5% 초과 차단": lambda d: d.vol20 > 0.05,
    "주가 2천원 미만 차단": lambda d: d.close < 2000,
}


def normalize(data: list) -> list[tuple]:
    """세 가지 원장 형식 → (종목, 진입일, 수익률). 이벤트형(action)은 종목별 선입선출로 짝짓는다."""
    out, open_buys = [], {}
    for t in data:
        if not isinstance(t, dict):
            continue
        code = str(t.get("stock_code") or t.get("code") or "")
        action = str(t.get("action") or "").lower()
        if action:
            day, price = str(t.get("date") or t.get("buy_date") or t.get("sell_date") or "")[:10], float(t.get("price") or t.get("entry") or t.get("exit") or 0)
            if action.startswith("buy") and code and day and price > 0:
                open_buys.setdefault(code, []).append((day, price))
            elif action.startswith("sell") and open_buys.get(code) and price > 0:
                d0, p0 = open_buys[code].pop(0)
                out.append((code, d0, price / p0 - 1))
            continue
        day = str(t.get("entry_date") or t.get("buy_date") or "")[:10]
        ret = t.get("profit_pct", t.get("pnl_pct"))
        if code and day and ret is not None:
            out.append((code, day, float(ret) / 100))
    return out


def load_trades() -> pd.DataFrame:
    from db_compat import connect_primary_db

    conn = connect_primary_db(timeout=120, readonly=True)
    try:
        trades, used = [], []
        for strategy in STRATEGIES:
            row = conn.execute(
                """SELECT run_id, trades_json, name FROM backtest_runs
                    WHERE strategy=? AND status='done' AND total_trades>=60 AND start_date::text<='2021-01-31'
                      AND end_date::text>='2026-06-01'
                    ORDER BY (name LIKE 'LIVE\\_%') DESC, created_at DESC LIMIT 1""", (strategy,)).fetchone()
            if not row:
                continue
            data = json.loads(row[1] or "[]")
            data = data.get("trades", []) if isinstance(data, dict) else data
            done = normalize(data)
            trades += [(strategy, *t) for t in done]
            n = len(done)
            used.append(f"{strategy}={row[0]}({row[2]}, {n})")
        codes = sorted({t[1] for t in trades}) + ["^KS11", "^KQ11"]
        px = [tuple(r) for r in conn.execute(
            "SELECT stock_code, date::text, close, high, volume FROM price_history WHERE close>0 AND date::text>='2018-09-01' "
            f"AND stock_code IN ({','.join('?' * len(codes))})", codes).fetchall()]
        market = {tuple(r)[0]: tuple(r)[1] for r in conn.execute(
            "SELECT DISTINCT ON (stock_code) stock_code, market FROM stock_universe ORDER BY stock_code, base_date DESC").fetchall()}
    finally:
        conn.close()
    print("\n".join(used), file=sys.stderr)

    frame = pd.DataFrame(px, columns=["code", "date", "close", "high", "volume"])
    frame["date"] = frame["date"].str[:10]
    frame = frame.drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    features = {}
    for code, g in frame.groupby("code", sort=False):
        c, h, v = g.close.astype(float), g.high.astype(float), g.volume.astype(float)
        ret = c.pct_change()
        f = pd.DataFrame({
            "close": c, "ret1": ret, "ret20": c / c.shift(20) - 1,
            "gap20": c / c.rolling(20).mean() - 1, "gap60": c / c.rolling(60).mean() - 1,
            "gap120": c / c.rolling(120).mean() - 1,
            "from_high": c / h.where(h > 0, c).rolling(252, min_periods=120).max() - 1,
            "vol20": ret.rolling(20).std(), "value20": (c * v).rolling(20).mean(),
        })
        features[code] = (g.date.to_numpy(), f.to_numpy(float), list(f.columns))

    def before(code, day):
        if code not in features:
            return None
        dates, values, cols = features[code]
        i = np.searchsorted(dates, day) - 1
        return dict(zip(cols, values[i])) if i >= 0 else None

    rows = []
    for strategy, code, day, ret in trades:
        s, k, q = before(code, day), before("^KS11", day), before("^KQ11", day)
        if not (s and k and q):
            continue
        rows.append({"strategy": strategy, "code": code, "entry": day, "ret": ret, "market": market.get(code, "?"),
                     **{x: s[x] for x in ("close", "ret1", "ret20", "gap60", "gap120", "from_high", "vol20", "value20")},
                     "kospi_gap60": k["gap60"], "kospi_gap20": k["gap20"], "kospi_ret20": k["ret20"], "kosdaq_gap60": q["gap60"]})
    return pd.DataFrame(rows)


def evaluate(df: pd.DataFrame, mask: pd.Series) -> dict:
    out = {}
    for period, sel in (("학습", df.entry < SPLIT), ("검증", df.entry >= SPLIT)):
        sub, drop = df[sel], mask[sel]
        better = total = 0
        deltas = []
        for _, g in sub.groupby("strategy"):
            m = drop.loc[g.index]
            if len(g) < 30 or (~m).sum() < 20:
                continue
            delta = g.ret[~m].mean() - g.ret.mean() if m.any() else 0.0
            deltas.append(delta)
            better += delta > 0
            total += 1
        out[period] = {"better": int(better), "total": total, "delta": float(np.median(deltas)) * 100 if deltas else 0.0,
                       "removed": float(drop.mean()) * 100, "removed_ret": float(sub.ret[drop].mean()) * 100 if drop.any() else 0.0,
                       "kept_ret": float(sub.ret[~drop].mean()) * 100}
    return out


def main() -> int:
    df = load_trades()
    OUT.parent.mkdir(exist_ok=True)
    df.to_csv(CACHE, index=False)
    base = {p: df[sel].ret.mean() * 100 for p, sel in (("학습", df.entry < SPLIT), ("검증", df.entry >= SPLIT))}
    lines = ["# 진입 필터 검증 (2026-12-27)", "", "읽기 전용 연구. 투자 권유가 아니다.", "",
             f"거래 {len(df):,}건 · 전략 {df.strategy.nunique()}개 · 전체 거래당 평균 학습 {base['학습']:.2f}% / 검증 {base['검증']:.2f}%", "",
             "| 필터 | 학습: 개선 전략 | 중앙값 변화 %p | 뺀 비율 | 뺀 거래 평균% | 검증: 개선 전략 | 중앙값 변화 %p | 뺀 비율 | 뺀 거래 평균% | 판정 |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    rows = []
    for name, rule in FILTERS.items():
        r = evaluate(df, rule(df).fillna(False))
        ok = all(x["total"] and x["better"] >= x["total"] * 2 / 3 and x["delta"] > 0 for x in r.values())
        rows.append({"filter": name, "robust": ok, **{f"{p}_{k}": v for p, x in r.items() for k, v in x.items()}})
        cells = []
        for p in ("학습", "검증"):
            x = r[p]
            cells += [f"{x['better']}/{x['total']}", f"{x['delta']:+.2f}", f"{x['removed']:.0f}%", f"{x['removed_ret']:.2f}"]
        lines.append(f"| {name} | " + " | ".join(cells) + f" | {'후보' if ok else '-'} |")
    pd.DataFrame(rows).to_csv(f"{OUT}.csv", index=False)
    lines.append("")
    Path(f"{OUT}.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
