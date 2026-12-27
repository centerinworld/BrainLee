"""Reproduce the 2026-10-17 independent-sleeve research candidate.

This is deliberately a research runner. It does not register a live strategy,
place orders, or mutate the strategy-center registry. It separates the two
component ledgers into independent cash accounts and reports the 70:30 weighted
distribution under neutral tie-break jitter.
"""
from __future__ import annotations

import json
import random
import statistics
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from db_compat import connect_primary_db
from merged_simulator import CandidateOrder, MergeConfig, simulate_merged_account

RUN_IDS = {"sector_focus": "56b414aa", "v2": "d7e5ad8e"}
SLEEVE_WEIGHT = {"sector_focus": 0.70, "v2": 0.30}
TRIALS = 12
INITIAL_SLEEVE_CASH = 50_000_000


def _rows(run_id: str) -> list[dict]:
    conn = connect_primary_db(timeout=30, readonly=True)
    row = conn.execute("SELECT trades_json FROM backtest_runs WHERE run_id=?", (run_id,)).fetchone()
    conn.close()
    raw = row[0] if row else "[]"
    payload = json.loads(raw) if isinstance(raw, str) else raw
    return list((payload.get("trades") if isinstance(payload, dict) else payload) or [])


def _orders(strategy: str, rows: list[dict]) -> list[CandidateOrder]:
    result: list[CandidateOrder] = []
    for row in rows:
        action = str(row.get("action") or "").lower()
        if action in {"buy", "sell", "pyramid", "pyramid_add"}:
            date = str(row.get("date") or "")[:10]
            code = str(row.get("code") or row.get("stock_code") or "")
            price = float(row.get("price") or 0)
            if date and code and price > 0:
                result.append(CandidateOrder(date, code, "pyramid" if action in {"pyramid", "pyramid_add"} else action, price, strategy, 1.0))
            continue
        buy_date = str(row.get("buy_date") or row.get("entry_date") or "")[:10]
        sell_date = str(row.get("sell_date") or row.get("exit_date") or "")[:10]
        entry = row.get("entry") if row.get("entry") is not None else row.get("entry_price")
        exit_price = row.get("exit") if row.get("exit") is not None else row.get("exit_price")
        code = str(row.get("code") or row.get("stock_code") or "")
        if buy_date and sell_date and code and entry and exit_price:
            result.extend((
                CandidateOrder(buy_date, code, "buy", float(entry), strategy, 1.0),
                CandidateOrder(sell_date, code, "sell", float(exit_price), strategy, 1.0),
            ))
    return result


def _curve_mdd(curve: list[dict]) -> float:
    peak = None
    worst = 0.0
    for point in curve:
        equity = float(point["equity"])
        peak = equity if peak is None else max(peak, equity)
        if peak:
            worst = min(worst, (equity - peak) / peak * 100.0)
    return round(worst, 2)


def _combine_curves(curves: dict[str, list[dict]]) -> tuple[float, float]:
    by_date: dict[str, dict[str, float]] = {}
    for strategy, curve in curves.items():
        for point in curve:
            by_date.setdefault(str(point["date"]), {})[strategy] = float(point["equity"])
    peak = None
    worst = 0.0
    last_values = {strategy: float(INITIAL_SLEEVE_CASH) for strategy in SLEEVE_WEIGHT}
    for date in sorted(by_date):
        values = by_date[date]
        # A sleeve without a mark on a date carries its previous equity. The
        # simulator emits every price/order date, so forward-fill is explicit.
        for strategy in SLEEVE_WEIGHT:
            if strategy not in values:
                values[strategy] = last_values[strategy]
            else:
                last_values[strategy] = values[strategy]
        equity = sum(SLEEVE_WEIGHT[s] * values[s] / INITIAL_SLEEVE_CASH for s in SLEEVE_WEIGHT) * INITIAL_SLEEVE_CASH
        peak = equity if peak is None else max(peak, equity)
        if peak:
            worst = min(worst, (equity - peak) / peak * 100.0)
    return round(worst, 2), round((equity / INITIAL_SLEEVE_CASH - 1.0) * 100.0, 2)


def main() -> None:
    orders = {strategy: _orders(strategy, _rows(run_id)) for strategy, run_id in RUN_IDS.items()}
    config = MergeConfig(
        initial_cash=50_000_000,
        ticket_budget=5_000_000,
        max_positions=10,
        dynamic_tickets=True,
        ticket_pct=0.06,
        tiebreak_mode="neutral_hash",
    )
    returns: list[float] = []
    combined_mdds: list[float] = []
    component: dict[str, dict] = {}
    for strategy, strategy_orders in orders.items():
        base = simulate_merged_account(strategy_orders, config)
        component[strategy] = base["summary"]

    for seed in range(TRIALS):
        trial_returns: dict[str, float] = {}
        trial_curves: dict[str, list[dict]] = {}
        for strategy, strategy_orders in orders.items():
            rnd = random.Random(seed)
            jittered = [replace(order, priority=order.priority + rnd.random() * 1e-3) for order in strategy_orders]
            result = simulate_merged_account(jittered, config)
            trial_returns[strategy] = result["summary"]["total_return_pct"]
            trial_curves[strategy] = result["equity_curve"]
        returns.append(sum(SLEEVE_WEIGHT[s] * trial_returns[s] for s in SLEEVE_WEIGHT))
        combined_mdds.append(_combine_curves(trial_curves)[0])

    stress_returns: dict[str, float] = {}
    for multiplier in (1.0, 2.0, 3.0):
        stress_cfg = replace(
            config,
            fee_bps=config.fee_bps * multiplier,
            slippage_bps=config.slippage_bps * multiplier,
            sell_tax_bps=config.sell_tax_bps * multiplier,
        )
        stress_parts = []
        for strategy, strategy_orders in orders.items():
            stress_parts.append(SLEEVE_WEIGHT[strategy] * simulate_merged_account(strategy_orders, stress_cfg)["summary"]["total_return_pct"])
        stress_returns[f"cost_x{int(multiplier)}"] = round(sum(stress_parts), 2)

    print(json.dumps({
        "run_ids": RUN_IDS,
        "sleeve_weight": SLEEVE_WEIGHT,
        "ticket_pct": config.ticket_pct,
        "trials": TRIALS,
        "component": {s: {k: component[s].get(k) for k in ("total_return_pct", "max_drawdown_pct", "completed_trades")} for s in component},
        "combined": {
            "mean_return_pct": round(statistics.mean(returns), 2),
            "median_return_pct": round(statistics.median(returns), 2),
            "min_return_pct": round(min(returns), 2),
            "max_return_pct": round(max(returns), 2),
            "cv_pct": round(statistics.pstdev(returns) / statistics.mean(returns) * 100, 2),
            "integrated_mdd_min_pct": round(min(combined_mdds), 2),
            "integrated_mdd_median_pct": round(statistics.median(combined_mdds), 2),
            "integrated_mdd_max_pct": round(max(combined_mdds), 2),
        },
        "cost_stress_return_pct": stress_returns,
        "status": "research_only",
        "promotion_gate": {
            "integrated_mdd": "measured",
            "cost_stress": "measured",
            "pit": "unproven",
            "forward_paper_90d": "pending",
            "live_orders": "blocked",
        },
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
