#!/usr/bin/env python3
"""Run the Strategy Center repair queue without promoting its results.

This is intentionally separate from the weekly selector: the output is an
audit artifact first.  A suite is not selected until its PIT, price-integrity,
reproducibility and forward gates are independently reviewed.
"""
from __future__ import annotations

import argparse
import inspect
import json
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import backtest as bt  # noqa: E402
from db_utils import connect_stock_db  # noqa: E402
from scripts.rerun_all_after_audit_rebuild import _all_selected_specs  # noqa: E402

OUT = ROOT / "research_outputs" / "strategy_center_revalidation_latest.json"
TARGETS = {
    "deep_recovery", "low_base_breakout", "se_momentum", "v12",
    "earnings_conviction", "golden_cross", "high_profit_compound",
    "minervini", "sector_focus", "v8",
}
FUNCTIONS = {
    "deep_recovery": "run_backtest_deep_recovery",
    "low_base_breakout": "run_backtest_low_base_breakout",
    "se_momentum": "run_backtest_se_momentum",
    "v12": "run_backtest_v12",
    "earnings_conviction": "run_backtest_earnings_conviction",
    "golden_cross": "run_backtest_golden_cross",
    "high_profit_compound": "run_backtest_high_profit_compound",
    "minervini": "run_backtest_minervini_trend_template",
    "sector_focus": "run_backtest_sector",
    "v8": "run_backtest_v8",
}


def _run_one(strategy: str, spec: dict) -> dict:
    function = getattr(bt, FUNCTIONS[strategy])
    accepted = set(inspect.signature(function).parameters)
    params = {
        key: value for key, value in spec["parameters"].items()
        if key in accepted and key not in {"start_date", "end_date", "start", "end", "run_id", "run_name"}
    }
    # Revalidation must exercise the repaired path when the strategy supports it.
    if "adjusted_prices" in accepted:
        params["adjusted_prices"] = True
    if "selection_order" in accepted:
        params["selection_order"] = "score"
    if "strict_exec" in accepted:
        params["strict_exec"] = True
    if "per_stock" in accepted:
        params["per_stock"] = spec["per_stock"]

    run_id = str(uuid.uuid4())[:8]
    run_name = f"audit-revalidation {strategy} {spec['label']}"
    conn = connect_stock_db()
    conn.execute(
        """INSERT INTO backtest_runs
             (run_id,name,strategy,start_date,end_date,per_stock,status)
           VALUES(?,?,?,?,?,?,'running') ON CONFLICT(run_id) DO NOTHING""",
        (run_id, run_name, strategy, spec["start"], spec["end"], spec["per_stock"]),
    )
    conn.commit()
    conn.close()
    function(spec["start"], spec["end"], run_name=run_name, run_id=run_id, **params)
    conn = connect_stock_db(readonly=True)
    row = conn.execute(
        """SELECT status,total_return_pct,max_drawdown_pct,win_rate,total_trades,
                         summary_text
                    FROM backtest_runs WHERE run_id=?""", (run_id,)
    ).fetchone()
    conn.close()
    if not row or row[0] != "done":
        raise RuntimeError(f"run did not complete: {strategy} {spec['label']} {run_id}")
    return {
        "label": spec["label"], "run_id": run_id,
        "total_return_pct": row[1], "max_drawdown_pct": row[2],
        "win_rate": row[3], "total_trades": row[4],
        "adjusted_prices_forced": "adjusted_prices" in accepted,
        "selection_order": "score" if "selection_order" in accepted else None,
        "summary_tail": (row[5] or "")[-800:],
    }


def run(targets: set[str], workers: int = 2) -> dict:
    selected = _all_selected_specs(targets)
    result = {
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "promotion": "not_selected",
        "strategies": {},
    }
    for strategy in sorted(targets):
        specs = selected.get(strategy, [])
        item = {"status": "running", "runs": [], "period_count": len(specs)}
        result["strategies"][strategy] = item
        try:
            with ThreadPoolExecutor(max_workers=max(1, min(workers, 4))) as pool:
                futures = [pool.submit(_run_one, strategy, spec) for spec in specs]
                for future in as_completed(futures):
                    item["runs"].append(future.result())
            item["runs"].sort(key=lambda row: row["label"])
            item["status"] = "completed" if len(item["runs"]) == 6 else "incomplete"
            item["average_return_pct"] = round(
                sum(float(row["total_return_pct"]) for row in item["runs"] if row["total_return_pct"] is not None)
                / max(1, sum(row["total_return_pct"] is not None for row in item["runs"])), 2
            )
        except Exception as exc:
            item.update({"status": "failed", "error": str(exc)})
        OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    result["completed_at"] = datetime.now().isoformat(timespec="seconds")
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--strategies", default=",".join(sorted(TARGETS)))
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    targets = {value.strip() for value in args.strategies.split(",") if value.strip()}
    unknown = targets - TARGETS
    if unknown:
        raise SystemExit(f"unsupported strategies: {sorted(unknown)}")
    print(json.dumps(run(targets, args.workers), ensure_ascii=False, indent=2))
