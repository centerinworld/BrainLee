#!/usr/bin/env python3
"""유휴 현금을 KOSPI 지수에 두면 어떻게 되는가 (읽기 전용 연구, 2026-12-27).

저장된 엔진 자산곡선(mark_to_market)과 거래원장을 그대로 쓴다. **매매 종목·시점·수량은 바꾸지 않으므로**
2026-08-08 자본비례 티켓 실험을 무너뜨린 동점 타이브레이크 착시가 새로 생기지 않는다.

방식: base(원본) / always(남는 현금 전부 지수) / ma60(전일 KOSPI>MA60일 때만 지수).
비용: 지수 ETF 편도 0.05% + 연 보수 0.15%. KOSPI는 가격지수(배당 제외)라 지수 쪽은 보수적이다.
투자금 추정: 보유 중 거래의 max(매입원가, 평가액) — 크게 잡아 지수에 넣는 돈을 줄이는 쪽.

실행: venv/bin/python research/idle_cash_index_overlay_20261227.py
출력: research_outputs/idle_cash_index_overlay_20261227.{md,csv}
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
OUT = ROOT / "research_outputs" / "idle_cash_index_overlay_20261227"
SPLIT = "2024-01-01"  # 앞=학습(2021~22 하락장 포함), 뒤=검증
TRADE_COST, ANNUAL_FEE = 0.0005, 0.0015


def overlay(equity, invested, index, gate, *, trade_cost=TRADE_COST, annual_fee=ANNUAL_FEE):
    """equity=원본 자산, invested=전략에 묶인 금액, index=지수 종가, gate=그날 종가 기준 지수 보유 허용.
    t일 지수 보유액은 t-1일 정보만으로 정한다(미래 참조 없음). 전략 손익(원화)은 원본 그대로."""
    out = np.empty(len(equity), float)
    out[0] = equity[0]
    held = 0.0  # 전일까지 들고 있던 지수 평가액
    for t in range(1, len(equity)):
        target = max(0.0, out[t - 1] - invested[t - 1]) if gate[t - 1] else 0.0
        cost = abs(target - held) * trade_cost
        ret = index[t] / index[t - 1] - 1
        out[t] = out[t - 1] + (equity[t] - equity[t - 1]) + target * ret - cost - target * annual_fee / 252
        held = target * (1 + ret)
    return out


def metrics(curve, days: int) -> dict:
    curve = np.asarray(curve, float)
    total = curve[-1] / curve[0] - 1
    cagr = (curve[-1] / curve[0]) ** (365 / days) - 1 if curve[-1] > 0 and days > 0 else float("nan")
    mdd = (curve / np.maximum.accumulate(curve) - 1).min()
    return {"total": total * 100, "cagr": cagr * 100, "mdd": mdd * 100}


def invested_series(trades: list[dict], dates: pd.DatetimeIndex, closes: pd.DataFrame) -> np.ndarray:
    total = np.zeros(len(dates))
    for t in trades:
        code = str(t.get("stock_code") or t.get("code") or "")
        qty = float(t.get("qty") or t.get("shares") or 0)
        price = float(t.get("entry_price") or t.get("entry") or 0)
        start = str(t.get("entry_date") or t.get("buy_date") or "")[:10]
        end = str(t.get("exit_date") or t.get("sell_date") or "")[:10]
        if not (code and qty > 0 and price > 0 and start):
            continue
        mask = (dates >= start) & ((dates < end) if end else True)
        if not mask.any():
            continue
        value = np.full(mask.sum(), qty * price)
        if code in closes:
            mtm = closes[code].reindex(dates[mask]).ffill().to_numpy(float) * qty
            # 액면분할 등으로 원장 가격과 시세 단위가 어긋나면 원가만 쓴다
            ok = np.isfinite(mtm) & (mtm < value * 20)
            value = np.where(ok, np.maximum(value, mtm), value)
        total[mask] += value
    return total


def load():
    from db_compat import connect_primary_db

    conn = connect_primary_db(timeout=60, readonly=True)
    try:
        runs = conn.execute(
            """SELECT DISTINCT ON (r.strategy) r.strategy, r.run_id, r.trades_json, r.created_at::text
                 FROM backtest_runs r
                 JOIN (SELECT run_id FROM backtest_equity_curve_best_v WHERE quality='mark_to_market'
                        GROUP BY run_id HAVING COUNT(*)>1500 AND MAX(date::text)>='2026-09-01'
                                           AND MIN(date::text)<='2020-03-31') c USING (run_id)
                WHERE r.status='done' AND COALESCE(r.total_trades,0)>30
                ORDER BY r.strategy, r.created_at DESC"""
        ).fetchall()
        kospi_rows = conn.execute(
            "SELECT date::text, close FROM price_history WHERE stock_code='^KS11' AND close>0 ORDER BY date"
        ).fetchall()
        items = []
        for strategy, run_id, trades_json, created in [tuple(r) for r in runs]:
            curve = conn.execute(
                "SELECT date::text, equity FROM backtest_equity_curve_best_v WHERE run_id=? ORDER BY date", (run_id,)
            ).fetchall()
            data = json.loads(trades_json or "[]")
            trades = data.get("trades", data) if isinstance(data, dict) else data
            codes = sorted({str(t.get("stock_code") or t.get("code")) for t in trades if t.get("stock_code") or t.get("code")})
            px = conn.execute(
                "SELECT stock_code, date::text, close FROM price_history WHERE close>0 AND date::text>='2020-01-01' "
                f"AND stock_code IN ({','.join('?' * len(codes))})", codes
            ).fetchall() if codes else []
            items.append((strategy, run_id, created, curve, trades, px))
        return items, kospi_rows
    finally:
        conn.close()


def main() -> int:
    items, kospi_rows = load()
    kospi = pd.Series({pd.Timestamp(str(d)[:10]): float(c) for d, c in (tuple(r) for r in kospi_rows)}).sort_index()
    ma_gate = kospi > kospi.rolling(60).mean()
    rows, skipped, checks = [], [], []
    for strategy, run_id, created, curve, trades, px in items:
        eq = pd.Series({pd.Timestamp(str(d)[:10]): float(v) for d, v in (tuple(r) for r in curve)}).sort_index()
        eq = eq[eq.index.isin(kospi.index)]
        if len(eq) < 500 or (eq <= 0).any():
            continue
        closes = pd.DataFrame([tuple(r) for r in px], columns=["code", "date", "close"])
        closes["date"] = pd.to_datetime(closes["date"].str[:10])
        closes = closes.drop_duplicates(["date", "code"]).pivot(index="date", columns="code", values="close")
        # 수량 없는 원장은 투자금을 알 수 없다 → 제외(0으로 두면 전액 현금으로 오인)
        with_qty = sum(1 for t in trades if float(t.get("qty") or t.get("shares") or 0) > 0)
        if not trades or with_qty < 0.95 * len(trades):
            skipped.append(f"{strategy}: 원장에 수량 없음({with_qty}/{len(trades)})")
            continue
        invested = invested_series(trades, eq.index, closes)
        # 재구성 검증 ①투자금이 자산을 넘는 날 ②보유가 전혀 없는데 자산이 움직인 날
        over = float(np.mean(invested > eq.to_numpy(float) * 1.05)) * 100
        empty = (invested[1:] == 0) & (invested[:-1] == 0)
        moved = float(np.mean(np.abs(np.diff(eq.to_numpy(float)))[empty] > 1000)) * 100 if empty.any() else 0.0
        if over > 2 or moved > 10:
            skipped.append(f"{strategy}: 투자금 재구성 불일치(초과 {over:.1f}%, 무보유 변동 {moved:.1f}%)")
            continue
        checks.append(f"{strategy}: 초과 {over:.1f}%, 무보유 변동 {moved:.1f}% (run {run_id}, ~{eq.index[-1].date()})")
        index = kospi.reindex(eq.index).to_numpy(float)
        always = np.ones(len(eq), bool)
        gate = ma_gate.reindex(eq.index).to_numpy(bool)
        curves = {
            "base": eq.to_numpy(float),
            "idle_always": overlay(eq.to_numpy(float), invested, index, always),
            "idle_ma60": overlay(eq.to_numpy(float), invested, index, gate),
            "kospi": index,
            "kospi_ma60_only": overlay(np.full(len(eq), 1e8), np.zeros(len(eq)), index, gate),
        }
        ratio = float(np.mean(np.clip(invested / eq.to_numpy(float), 0, 1))) * 100
        jump = float(eq.pct_change().abs().max()) * 100
        for period, mask in (("train", eq.index < SPLIT), ("valid", eq.index >= SPLIT), ("full", np.ones(len(eq), bool))):
            idx = np.flatnonzero(mask)
            if len(idx) < 60:
                continue
            days = (eq.index[idx[-1]] - eq.index[idx[0]]).days
            for name, series in curves.items():
                rows.append({"strategy": strategy, "run_id": run_id, "period": period, "variant": name,
                             "start": str(eq.index[idx[0]].date()), "end": str(eq.index[idx[-1]].date()),
                             "avg_invested_pct": round(ratio, 1), "max_daily_move_pct": round(jump, 1),
                             **{k: round(v, 1) for k, v in metrics(series[idx], days).items()}})
    df = pd.DataFrame(rows)
    OUT.parent.mkdir(exist_ok=True)
    df.to_csv(f"{OUT}.csv", index=False)
    lines = ["# 유휴 현금 지수 투입 실험 (2026-12-27)", "",
             "읽기 전용 연구. 매매 규칙은 바꾸지 않았고 투자 권유가 아니다. 수치는 CAGR% / MDD%.", ""]
    for period, label in (("train", "학습 2020-03~2023-12"), ("valid", "검증 2024-01~"), ("full", "전체")):
        sub = df[df.period == period]
        lines += [f"## {label}", "", "| 전략 | 평균 투자비중 | base | idle_always | idle_ma60 | kospi | kospi_ma60_only |",
                  "|---|---:|---:|---:|---:|---:|---:|"]
        for strategy, g in sub.groupby("strategy", sort=True):
            cell = {r.variant: f"{r.cagr:.1f} / {r.mdd:.1f}" for r in g.itertuples()}
            lines.append(f"| {strategy} | {g.avg_invested_pct.iloc[0]:.0f}% | " + " | ".join(
                cell[v] for v in ("base", "idle_always", "idle_ma60", "kospi", "kospi_ma60_only")) + " |")
        lines.append("")
    lines += ["## 데이터 검증", ""] + [f"- {c}" for c in checks] + [f"- 제외 — {s}" for s in skipped] + [""]
    Path(f"{OUT}.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
