#!/usr/bin/env python3
"""가상계좌가 덧씌우는 청산 규칙(-10% 공통손절 · +10% 본전스톱)이 백테스트 거래에 주는 영향 (읽기 전용).

백테스트 거래의 진입·청산은 그대로 두고, 보유 중 일별 종가가 규칙에 걸리면 그 종가에서 먼저 판다.
운영의 `_auto_hardstop_all_strategies`·`breakeven_exit`도 종가 기준이다.
거래당 수익과 함께 '보유일당 수익'(자금 회전)을 본다. 자금 재투입·동시보유 제약은 계산하지 않는다.
실행: venv/bin/python research/live_exit_overlay_20261227.py → research_outputs/live_exit_overlay_20261227.{md,csv}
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
OUT = ROOT / "research_outputs" / "live_exit_overlay_20261227"
SPLIT = "2024-01-01"
ROUND_TRIP_COST = 0.0033  # 수수료·세금·슬리피지 왕복 근사(양쪽에 같게 적용)

VARIANTS = {
    "원본": {},
    "손절-10": {"stop": -0.10},
    "본전스톱": {"arm": 0.10},
    "손절-10+본전(현행)": {"stop": -0.10, "arm": 0.10},
}


def apply_exit(closes: np.ndarray, entry: float, *, stop=None, arm=None):
    """closes=진입 다음 거래일부터 원래 청산일까지의 종가. 규칙에 먼저 걸리면 (수익률, 보유 거래일), 아니면 None."""
    peak = entry
    for i, c in enumerate(closes):
        if not np.isfinite(c) or c <= 0:
            continue
        peak = max(peak, c)
        if stop is not None and c / entry - 1 <= stop:
            return c / entry - 1, i + 1
        if arm is not None and c <= entry and peak / entry - 1 >= arm:
            return c / entry - 1, i + 1
    return None


def load():
    from db_compat import connect_primary_db

    conn = connect_primary_db(timeout=120, readonly=True)
    try:
        runs = [tuple(r) for r in conn.execute(
            """SELECT DISTINCT ON (strategy) strategy, run_id, trades_json FROM backtest_runs
                WHERE status='done' AND COALESCE(total_trades,0)>=100 AND end_date::text>='2026-09-01'
                  AND start_date::text<='2020-06-30' AND trades_json IS NOT NULL
                ORDER BY strategy, created_at DESC""").fetchall()]
        items, codes = [], set()
        for strategy, run_id, raw in runs:
            data = json.loads(raw or "[]")
            trades = data.get("trades", []) if isinstance(data, dict) else data
            trades = [t for t in trades if isinstance(t, dict) and t.get("stock_code") and t.get("entry_date") and t.get("exit_date") and t.get("entry_price")]
            if len(trades) >= 100:
                items.append((strategy, run_id, trades))
                codes |= {str(t["stock_code"]) for t in trades}
        codes = sorted(codes)
        px = [tuple(r) for r in conn.execute(
            "SELECT stock_code, date::text, close FROM price_history WHERE close>0 AND date::text>='2019-12-01' "
            f"AND stock_code IN ({','.join('?' * len(codes))})", codes).fetchall()]
        return items, px
    finally:
        conn.close()


def main() -> int:
    items, px = load()
    frame = pd.DataFrame(px, columns=["code", "date", "close"])
    frame["date"] = frame["date"].str[:10]
    frame = frame.drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    series = {c: (g["date"].to_numpy(), g["close"].to_numpy(float)) for c, g in frame.groupby("code", sort=False)}

    rows, skipped = [], 0
    for strategy, run_id, trades in items:
        for t in trades:
            code = str(t["stock_code"])
            if code not in series:
                skipped += 1
                continue
            dates, closes = series[code]
            a = np.searchsorted(dates, str(t["entry_date"])[:10])
            b = np.searchsorted(dates, str(t["exit_date"])[:10])
            entry = float(t["entry_price"])
            # 진입일 종가와 원장 진입가가 40% 넘게 다르면 수정주가 기준이 달라 판정 불가
            if a >= len(closes) or not (0.6 < closes[a] / entry < 1.4):
                skipped += 1
                continue
            base = float(t.get("profit_pct") or 0) / 100.0
            hold = max(1, int(b - a))
            for name, rule in VARIANTS.items():
                hit = apply_exit(closes[a + 1:b + 1], entry, **rule) if rule else None
                # 원래 청산일 당일에만 걸리면 원본 청산가를 그대로 쓴다(같은 날 매도)
                ret, days = (hit[0] - ROUND_TRIP_COST, hit[1]) if hit and hit[1] < hold else (base, hold)
                rows.append((strategy, "학습" if str(t["entry_date"]) < SPLIT else "검증", name, ret, days, bool(hit and hit[1] < hold)))
    df = pd.DataFrame(rows, columns=["strategy", "period", "variant", "ret", "days", "changed"])
    agg = df.groupby(["strategy", "period", "variant"]).agg(n=("ret", "size"), mean=("ret", "mean"), total=("ret", "sum"),
                                                           days=("days", "sum"), win=("ret", lambda s: (s > 0).mean()),
                                                           changed=("changed", "mean")).reset_index()
    agg["per_100d"] = agg.total / agg.days * 100  # 보유 100거래일당 수익
    OUT.parent.mkdir(exist_ok=True)
    agg.to_csv(f"{OUT}.csv", index=False)

    lines = ["# 가상계좌 청산 덧규칙의 영향 (2026-12-27)", "",
             "읽기 전용 연구. 투자 권유가 아니다. 값은 거래당 평균수익% (승률%). 비용 차감.", ""]
    names = list(VARIANTS)
    for period in ("학습", "검증"):
        lines += [f"## {period} ({'진입 ~2023' if period == '학습' else '진입 2024~'})", "",
                  "| 전략 | 거래 | " + " | ".join(names) + " |", "|---|---:|" + "---:|" * len(names)]
        sub = agg[agg.period == period]
        for strategy, g in sub.groupby("strategy"):
            cell = {r.variant: f"{r['mean'] * 100:.2f} ({r.win * 100:.0f})" for _, r in g.iterrows()}
            lines.append(f"| {strategy} | {int(g.n.iloc[0])} | " + " | ".join(cell[v] for v in names) + " |")
        base = sub[sub.variant == "원본"].set_index("strategy")
        summary = []
        for v in names[1:]:
            other = sub[sub.variant == v].set_index("strategy")
            summary.append(f"{v}: 거래당 평균 개선 {int((other['mean'] > base['mean']).sum())}/{len(base)}, "
                           f"보유일당 개선 {int((other['per_100d'] > base['per_100d']).sum())}/{len(base)}, "
                           f"거래당 중앙값 차이 {(other['mean'] - base['mean']).median() * 100:+.2f}%p")
        lines += [""] + [f"- {s}" for s in summary] + [""]
    lines += [f"판정 제외 거래 {skipped:,}건(시세 없음·가격 기준 불일치).", ""]
    Path(f"{OUT}.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
