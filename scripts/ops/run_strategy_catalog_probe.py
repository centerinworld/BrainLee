#!/usr/bin/env python3
"""Low-pressure catalog probe for every discoverable strategy runner.

Runs one process-local backtest at a time, inserts ordinary research runs, and
never changes selected_run_registry.  The default is one recent period; use
``--all-periods`` only as an intentional, long-running research batch.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import inspect
import json
import signal
import subprocess
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import backtest as bt  # noqa: E402
from db_compat import connect_primary_db  # noqa: E402


class ProbeTimeout(RuntimeError):
    pass


def _alarm(_signum, _frame):
    raise ProbeTimeout("strategy probe timeout")


def _ensure_probe_run_spec(conn, run_id: str, strategy: str, start: str, end: str) -> str:
    """Ensure the research probe has an immutable spec before strategy code runs.

    A few legacy runners call the shared spec writer, which can time out while
    taking a large data snapshot.  The completion trigger must still be able to
    distinguish a research run from an untracked write, so install a small,
    explicitly labelled fallback spec.  A runner's richer spec upserts over it
    later when available; this fallback never changes strategy calculations.
    """
    if conn.execute("SELECT 1 FROM backtest_run_specs WHERE run_id=?", (run_id,)).fetchone():
        return "existing"
    try:
        git_commit = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, timeout=5,
        ).decode().strip()
    except Exception:
        git_commit = "unknown"
    runner_path = ROOT / "backtest_strategies" / f"{strategy}.py"
    digest = hashlib.sha256()
    for path in (ROOT / "backtest.py", ROOT / "backtest_common.py", runner_path):
        if path.is_file():
            digest.update(path.read_bytes())
    params = {
        "probe_fallback": True,
        "probe_version": "catalog_probe_v2",
        "start": start,
        "end": end,
        "per_stock": 10_000_000,
        "source_snapshot": "deferred_or_unavailable",
        "code_fingerprint": digest.hexdigest()[:16],
    }
    parameter_json = json.dumps(params, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    run_hash = hashlib.sha1(
        f"{strategy}|catalog_probe_fallback_v2|close_D|same_close|current|"
        f"stock_universe_current|fixed_slot|fee0.015%+tax0.18%+slip_tier|"
        f"{parameter_json}|{git_commit}".encode()
    ).hexdigest()[:12]
    conn.execute(
        """INSERT INTO backtest_run_specs
           (run_id,strategy,engine_version,git_commit,signal_timing,
            execution_timing,market_cap_mode,universe_version,allocation_rule,
            fee_model,parameter_json,run_hash)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(run_id) DO NOTHING""",
        (run_id, strategy, "catalog_probe_fallback_v2", git_commit, "close_D",
         "same_close", "current", "stock_universe_current", "fixed_slot",
         "fee0.015%+tax0.18%+slip_tier", parameter_json, run_hash),
    )
    conn.commit()
    return "fallback"


def _mark_probe_failure(run_id: str, exc: BaseException) -> None:
    """Close an interrupted probe row so a timeout cannot leave a fake running job."""
    try:
        conn = connect_primary_db(timeout=30)
        conn.execute(
            "UPDATE backtest_runs SET status='error', summary_text=? "
            "WHERE run_id=? AND status='running'",
            (f"catalog_probe_failed: {type(exc).__name__}: {exc}"[:4000], run_id),
        )
        conn.commit()
        conn.close()
    except Exception:
        # Preserve the original strategy exception; the caller will report it.
        pass


def discover() -> list[tuple[str, object]]:
    found = []
    for path in sorted((ROOT / "backtest_strategies").glob("*.py")):
        if path.stem in {"__init__", "base"}:
            continue
        funcs = [line.split("def ", 1)[1].split("(", 1)[0]
                 for line in path.read_text(encoding="utf-8").splitlines()
                 if line.startswith("def run_backtest_")]
        if not funcs:
            continue
        name = funcs[0]
        fn = getattr(bt, name, None)
        if fn is None:
            try:
                fn = getattr(importlib.import_module(f"backtest_strategies.{path.stem}"), name)
            except (ImportError, AttributeError):
                continue
        found.append((path.stem, fn))
    return found


def _run_one(strategy: str, fn: object, start: str, end: str, timeout: int,
             data_asof_ts: str | None = None) -> dict:
    run_id = str(uuid.uuid4())[:8]
    name = f"catalog-probe {strategy} {start}~{end}"
    signature = inspect.signature(fn)
    kwargs = {"start_date": start, "end_date": end}
    if "run_name" in signature.parameters:
        kwargs["run_name"] = name
    if "run_id" in signature.parameters:
        kwargs["run_id"] = run_id
    if "per_stock" in signature.parameters:
        kwargs["per_stock"] = 10_000_000
    if data_asof_ts and "data_asof_ts" in signature.parameters:
        kwargs["data_asof_ts"] = data_asof_ts
    conn = connect_primary_db(timeout=60)
    conn.execute(
        """INSERT INTO backtest_runs
             (run_id,name,strategy,start_date,end_date,per_stock,status)
           VALUES(?,?,?,?,?,?,'running') ON CONFLICT(run_id) DO NOTHING""",
        (run_id, name, strategy, start, end, 10_000_000),
    )
    spec_mode = _ensure_probe_run_spec(conn, run_id, strategy, start, end)
    conn.commit(); conn.close()
    old = signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(timeout)
    try:
        fn(**kwargs)
    except BaseException as exc:
        _mark_probe_failure(run_id, exc)
        raise
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)
    conn = connect_primary_db(timeout=60, readonly=True)
    try:
        row = conn.execute(
            "SELECT status,total_return_pct,max_drawdown_pct,total_trades FROM backtest_runs WHERE run_id=?",
            (run_id,),
        ).fetchone()
        spec_row = conn.execute(
            "SELECT engine_version,run_hash FROM backtest_run_specs WHERE run_id=?", (run_id,)
        ).fetchone()
        return {"run_id": run_id, "status": row[0] if row else "missing",
                "return_pct": row[1] if row else None, "mdd": row[2] if row else None,
                "trades": row[3] if row else None,
                "run_spec": spec_row[0] if spec_row else spec_mode,
                "run_hash": spec_row[1] if spec_row else None}
    finally:
        conn.close()


def run(all_periods: bool, pause: float, timeout: int, only: set[str] | None = None,
        resume: bool = False, output: Path | None = None,
        data_asof_ts: str | None = None,
        start_date: str | None = None, end_date: str | None = None) -> dict:
    if (start_date is None) != (end_date is None):
        raise ValueError("--start-date and --end-date must be provided together")
    if all_periods and start_date is not None:
        raise ValueError("--start-date/--end-date cannot be combined with --all-periods")
    periods = [(start_date, end_date)] if start_date is not None else [("2025-06-01", "2026-03-31")]
    if all_periods:
        periods = [
            ("2020-03-01", "2021-11-30"), ("2021-12-01", "2022-10-31"),
            ("2022-11-01", "2023-10-31"), ("2023-11-01", "2024-12-31"),
            ("2024-06-01", "2025-05-31"), ("2025-06-01", "2026-03-31"),
        ]
    results = {"started_at": datetime.now().isoformat(timespec="seconds"), "periods": periods, "items": []}
    existing = set()
    if resume:
        conn = connect_primary_db(timeout=60, readonly=True)
        try:
            rows = conn.execute("SELECT strategy,start_date,end_date FROM backtest_runs WHERE name LIKE 'catalog-probe %' AND status='done'").fetchall()
            existing = {(row[0], row[1], row[2]) for row in rows}
        finally:
            conn.close()
    for strategy, fn in discover():
        if only and strategy not in only and not (strategy == "hidden_rev" and "vbr" in only):
            continue
        for start, end in periods:
            only_keys = only or set()
            if (strategy, start, end) in existing or (strategy == "hidden_rev" and "vbr" in only_keys and ("vbr", start, end) in existing):
                continue
            item = {"strategy": strategy, "start": start, "end": end}
            print(f"[catalog-probe] {strategy} {start}~{end}", flush=True)
            try:
                item["result"] = _run_one(strategy, fn, start, end, timeout, data_asof_ts)
            except Exception as exc:
                item["error"] = f"{type(exc).__name__}: {exc}"
            results["items"].append(item)
            if output:
                output.write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
            time.sleep(max(0.0, pause))
    results["completed_at"] = datetime.now().isoformat(timespec="seconds")
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--all-periods", action="store_true")
    parser.add_argument("--pause", type=float, default=3.0)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--only", default="", help="comma-separated catalog keys")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--data-asof-ts", help="fixed YYYY-MM-DD HH:MM:SS cutoff for reproducibility")
    parser.add_argument("--start-date", help="custom inclusive backtest start date (use with --end-date)")
    parser.add_argument("--end-date", help="custom inclusive backtest end date (use with --start-date)")
    args = parser.parse_args()
    result = run(args.all_periods, args.pause, args.timeout,
                 {x.strip() for x in args.only.split(",") if x.strip()} or None,
                 args.resume, args.output, args.data_asof_ts,
                 args.start_date, args.end_date)
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
