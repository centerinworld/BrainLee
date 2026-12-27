#!/usr/bin/env python3
"""Build immutable pre-integration golden fixtures for the two bespoke engines."""
import argparse
import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import backtest
from db_compat import connect_primary_db


OUT = ROOT / "tests" / "fixtures"


def _one(conn, sql, params):
    row = conn.execute(sql, params).fetchone()
    return tuple(row) if row else None


def build(strategy: str, start: str, end: str, realism_off: bool = False, suffix_override: str = "") -> Path:
    run_id = f"golden_{strategy}_20261031_{uuid.uuid4().hex[:8]}"
    fn = {
        "se_momentum": backtest.run_backtest_se_momentum,
        "combined": backtest.run_backtest_composite,
    }[strategy]
    fn(start, end, run_id=run_id, run_name=f"golden {strategy} pre-integration", realism_off=realism_off)
    conn = connect_primary_db(readonly=True)
    row = _one(conn, "SELECT total_return_pct,max_drawdown_pct,total_trades,win_rate,trades_json,equity_json FROM backtest_runs WHERE run_id=%s", (run_id,))
    if not row:
        raise RuntimeError(f"run result missing: {run_id}")
    trades = json.loads(row[4] or "[]")
    if isinstance(trades, dict):
        trades = trades.get("trades", trades.get("transaction_log", []))
    curve = json.loads(row[5] or "[]") if isinstance(row[5], str) else (row[5] or [])
    payload = {
        "schema": "backtest_golden_v1",
        "strategy": strategy,
        "period": [start, end],
        "source_run_id": run_id,
        "execution_timing": "next_open",
        "executor": "common_execution_realism_off" if realism_off else "common_execution_realism_on",
        "metrics": {"total_return_pct": row[0], "max_drawdown_pct": row[1], "total_trades": row[2], "win_rate": row[3]},
        "trades": trades,
        "equity_curve": curve,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    suffix = suffix_override or ("_off" if realism_off else "")
    path = OUT / f"golden_{strategy}_20261031{suffix}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"strategy": strategy, "run_id": run_id, "path": str(path), "trades": len(trades), "equity_points": len(curve)}))
    return path


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2023-01-01")
    ap.add_argument("--end", default="2025-12-31")
    ap.add_argument("--strategy", choices=("se_momentum", "combined"), action="append")
    ap.add_argument("--realism-off", action="store_true")
    ap.add_argument("--suffix", default="")
    args = ap.parse_args()
    for name in args.strategy or ["se_momentum", "combined"]:
        build(name, args.start, args.end, args.realism_off, args.suffix)
