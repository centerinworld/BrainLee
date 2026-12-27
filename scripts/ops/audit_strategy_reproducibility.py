#!/usr/bin/env python3
"""Read-only audit of repeated backtest runs with the same execution fingerprint.

This does not mark a strategy as reproducible.  It reports only evidence already
present in PostgreSQL; a group with fewer than two completed runs remains
``unverified`` and must be rerun by the controlled research job.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# The workspace root contains a legacy config.py; force runtime imports so this
# read-only audit always uses the PostgreSQL primary regardless of cwd.
if not sys.path or sys.path[0] != str(ROOT):
    sys.path.insert(0, str(ROOT))

from db_compat import connect_primary_db  # noqa: E402
from strategy_governance import compare_reproducibility  # noqa: E402


def audit(strategy: str | None = None) -> dict:
    conn = connect_primary_db(timeout=60, readonly=True)
    try:
        sql = """SELECT sr.strategy,m.period_label,s.run_hash,r.run_id,r.start_date,r.end_date,
                         r.total_return_pct,r.max_drawdown_pct,r.win_rate,r.total_trades,
                         s.created_at
                    FROM selected_run_registry sr
                    JOIN backtest_run_set_members m ON m.suite_hash=sr.run_hash
                    JOIN backtest_run_specs s ON s.run_hash=m.run_hash
                    JOIN backtest_runs r ON r.run_id=s.run_id
                   WHERE sr.report_type='strategy_center' AND r.status='done'
                     AND s.run_hash IS NOT NULL"""
        params = ()
        if strategy:
            sql += " AND s.strategy=?"
            params = (strategy,)
        sql += " ORDER BY s.strategy,r.start_date,r.end_date,s.run_hash,s.created_at"
        rows = conn.execute(sql, params).fetchall()
        groups = defaultdict(list)
        for row in rows:
            item = dict(row)
            key = (item["strategy"], item["period_label"], item["run_hash"])
            groups[key].append(item)
        evidence = []
        for (name, period_label, run_hash), items in groups.items():
            if len(items) < 2:
                status = "unverified"
                comparison = None
            else:
                comparison = compare_reproducibility(items[0], items[1])
                status = "passed" if comparison["passed"] else "failed"
            evidence.append({
                "strategy": name, "period_label": period_label,
                "start_date": items[0]["start_date"], "end_date": items[0]["end_date"],
                "run_hash": run_hash, "run_count": len(items), "status": status,
                "run_ids": [item["run_id"] for item in items],
                "comparison": comparison,
            })
        summary = {key: sum(item["status"] == key for item in evidence)
                   for key in ("passed", "failed", "unverified")}
        return {"summary": summary, "groups": evidence}
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--strategy", help="limit the read-only audit to one strategy")
    args = parser.parse_args()
    print(json.dumps(audit(args.strategy), ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
