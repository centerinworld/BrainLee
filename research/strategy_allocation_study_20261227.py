#!/usr/bin/env python3
"""어느 전략에 자금을 배분할 것인가 — 선정 규칙을 그 시점까지의 자료만으로 비교 (읽기 전용).

전략별 일별 자산곡선(mark_to_market)을 월 수익률로 바꾸고, 매월 말 과거 자료로 골라 다음 달 보유한다.
비용: 교체한 비중 × 왕복 0.33%. 전략 자체가 같은 기간으로 조정된 것이므로 **절대 수익률은 부풀어 있고**,
규칙끼리의 상대 비교만 의미가 있다.
실행: venv/bin/python research/strategy_allocation_study_20261227.py → research_outputs/strategy_allocation_study_20261227.md
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
OUT = ROOT / "research_outputs" / "strategy_allocation_study_20261227.md"
SPLIT = "2024-01-01"
SWITCH_COST = 0.0033


def load() -> tuple[pd.DataFrame, pd.Series, list[str]]:
    from db_compat import connect_primary_db

    conn = connect_primary_db(timeout=120, readonly=True)
    try:
        runs = [tuple(r) for r in conn.execute(
            """SELECT DISTINCT ON (r.strategy) r.strategy, r.run_id
                 FROM backtest_runs r
                 JOIN (SELECT run_id FROM backtest_equity_curve_best_v WHERE quality='mark_to_market'
                        GROUP BY run_id HAVING COUNT(*)>1400 AND MAX(date::text)>='2026-09-01'
                                           AND MIN(date::text)<='2020-06-30') c USING (run_id)
                WHERE r.status='done' AND COALESCE(r.total_trades,0)>30 AND r.strategy NOT IN ('combined','composite')
                ORDER BY r.strategy, (r.name LIKE 'LIVE\\_%') DESC, r.created_at DESC""").fetchall()]
        curves, used = {}, []
        for strategy, run_id in runs:
            rows = conn.execute("SELECT date::text, equity FROM backtest_equity_curve_best_v WHERE run_id=?",
                                (run_id,)).fetchall()
            s = pd.Series({pd.Timestamp(str(d)[:10]): float(v) for d, v in (tuple(r) for r in rows)}).sort_index()
            if (s <= 0).any():
                continue
            curves[strategy] = s
            used.append(f"{strategy}={run_id}")
        kospi = conn.execute("SELECT date::text, close FROM price_history WHERE stock_code='^KS11' AND close>0 "
                             "AND date::text>='2020-01-01'").fetchall()
    finally:
        conn.close()
    monthly = pd.DataFrame(curves).sort_index().resample("ME").last().pct_change(fill_method=None)
    k = pd.Series({pd.Timestamp(str(d)[:10]): float(v) for d, v in (tuple(r) for r in kospi)}).sort_index()
    return monthly.loc["2020-04-30":], k.resample("ME").last().pct_change(), used


def load_fresh(path: str) -> tuple[pd.DataFrame, list[str]]:
    """`strategy_fresh_curves_20261227` 결과(같은 날·같은 자료로 다시 실행한 곡선)."""
    import json

    curves, used = {}, []
    for strategy, by_rule in json.loads(Path(path).read_text()).items():
        entry = by_rule.get("엔진(MA60·120 동시이탈)") or {}
        points = entry.get("curve") or {}
        if len(points) < 1400:
            continue
        curves[strategy] = pd.Series({pd.Timestamp(d): v for d, v in points.items()}).sort_index()
        used.append(f"{strategy}({entry.get('source', 'engine')})")
    monthly = pd.DataFrame(curves).sort_index().resample("ME").last().pct_change(fill_method=None)
    return monthly.loc["2020-04-30":], used


def pick(history: pd.DataFrame, rule: str, top: int = 5, look: int = 12) -> pd.Series:
    """history = 지금까지의 월 수익률 → 다음 달 비중."""
    cols = history.iloc[-1].dropna().index
    h = history[cols]
    if rule == "전체 동일비중":
        chosen = cols
    elif rule == "전체 역변동성":
        w = 1 / h.tail(12).std().replace(0, np.nan)
        return (w / w.sum()).dropna()
    else:
        if rule == "최근 12개월 수익 상위5":
            score = (1 + h.tail(look)).prod()
        elif rule == "최근 6개월 수익 상위5":
            score = (1 + h.tail(6)).prod()
        elif rule == "최근 12개월 샤프 상위5":
            score = h.tail(look).mean() / h.tail(look).std()
        elif rule == "누적 평균수익 상위5(현행 근사)":
            score = h.mean()
        elif rule == "최근 12개월 변동성 하위5":
            score = -h.tail(12).std()
        elif rule == "최근 12개월 수익 하위5(대조)":
            score = -(1 + h.tail(12)).prod()
        else:
            raise ValueError(rule)
        chosen = score.dropna().sort_values(ascending=False).index[:top]
    return pd.Series(1 / len(chosen), index=chosen)


RULES = ["전체 동일비중", "전체 역변동성", "최근 12개월 수익 상위5", "최근 6개월 수익 상위5", "최근 12개월 샤프 상위5",
         "누적 평균수익 상위5(현행 근사)", "최근 12개월 변동성 하위5", "최근 12개월 수익 하위5(대조)"]


def simulate(monthly: pd.DataFrame, rule: str, warmup: int = 12, top: int = 5, look: int = 12) -> pd.Series:
    out, prev = {}, pd.Series(dtype=float)
    for i in range(warmup, len(monthly)):
        w = pick(monthly.iloc[:i], rule, top, look)
        nxt = monthly.iloc[i].reindex(w.index).fillna(0.0)
        turnover = w.sub(prev, fill_value=0).abs().sum() / 2 if len(prev) else 1.0
        out[monthly.index[i]] = float((w * nxt).sum()) - turnover * SWITCH_COST
        prev = w
    return pd.Series(out)


def stats(r: pd.Series) -> tuple[float, float, float]:
    eq = np.concatenate([[1.0], np.cumprod(1 + r.to_numpy())])
    cagr = (eq[-1] ** (12 / len(r)) - 1) * 100
    mdd = float((eq / np.maximum.accumulate(eq) - 1).min()) * 100
    return cagr, mdd, float(r.mean() / r.std() * np.sqrt(12))


def main() -> int:
    monthly, kospi, used = load()
    if len(sys.argv) > 1:
        monthly, used = load_fresh(sys.argv[1])
    series = {rule: simulate(monthly, rule) for rule in RULES}
    series["KOSPI 보유"] = kospi.reindex(series[RULES[0]].index).fillna(0.0)
    lines = ["# 전략 배분 규칙 비교 (2026-12-27)", "",
             f"전략 {monthly.shape[1]}개, 평가 {series[RULES[0]].index[0]:%Y-%m}~{series[RULES[0]].index[-1]:%Y-%m}."
             " 값은 CAGR% / 월말 MDD% / 샤프. 절대값은 부풀어 있어 규칙끼리만 비교한다. 투자 권유가 아니다.", "",
             "| 규칙 | ~2023 | 2024~ | 전체 |", "|---|---:|---:|---:|"]
    for name, r in series.items():
        cells = []
        for part in (r[r.index < SPLIT], r[r.index >= SPLIT], r):
            c, m, s = stats(part)
            cells.append(f"{c:.1f} / {m:.1f} / {s:.2f}")
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    lines += ["", "## 민감도 (전체 구간 CAGR% / MDD% / 샤프, 같은 평가 기간)", "",
              "| 선정 기준 | 상위 | 6개월 | 12개월 | 18개월 |", "|---|---:|---:|---:|---:|"]
    for rule, label in (("최근 12개월 수익 상위5", "최근 수익"), ("최근 12개월 샤프 상위5", "최근 샤프")):
        for top in (3, 5):
            cells = []
            for look in (6, 12, 18):
                c, m, sh = stats(simulate(monthly, rule, warmup=18, top=top, look=look))
                cells.append(f"{c:.1f} / {m:.1f} / {sh:.2f}")
            lines.append(f"| {label} | {top} | " + " | ".join(cells) + " |")
    for rule in ("전체 동일비중", "누적 평균수익 상위5(현행 근사)"):
        c, m, sh = stats(simulate(monthly, rule, warmup=18))
        lines.append(f"| {rule} | - | - | {c:.1f} / {m:.1f} / {sh:.2f} | - |")
    lines += ["", "## 전략별 (같은 평가 기간)", "", "| 전략 | ~2023 | 2024~ |", "|---|---:|---:|"]
    scored = monthly.iloc[12:]
    for name in monthly.columns:
        cells = []
        for part in (scored[name][scored.index < SPLIT].dropna(), scored[name][scored.index >= SPLIT].dropna()):
            c, m, _ = stats(part)
            cells.append(f"{c:.1f} / {m:.1f}")
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    lines += ["", "사용한 곡선: " + ", ".join(used), ""]
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
