#!/usr/bin/env python3
"""Build a read-only replay plan for the currently selected strategy suites.

The plan never selects runs, starts backtests, or writes PostgreSQL. It records
the exact selected component specs that need a second matching execution before
the reproducibility gate can pass.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# The workspace root contains a legacy config.py; force runtime imports so this
# read-only plan always uses the PostgreSQL primary regardless of cwd.
if not sys.path or sys.path[0] != str(ROOT):
    sys.path.insert(0, str(ROOT))

from db_compat import connect_primary_db  # noqa: E402
from scripts.ops.audit_revalidation_integrity import _replay_evidence  # noqa: E402


def build_plan() -> dict:
    with connect_primary_db(readonly=True, timeout=120) as conn:
        rows = conn.execute(
            """SELECT sr.strategy, sr.run_hash AS suite_hash, m.period_label,
                      m.run_hash AS component_hash, s.run_id, s.engine_version,
                      s.git_commit, s.signal_timing, s.execution_timing,
                      s.market_cap_mode, s.universe_version, s.allocation_rule,
                      s.fee_model, s.parameter_json, r.start_date, r.end_date,
                      r.status, r.total_return_pct, r.max_drawdown_pct,
                      r.total_trades
                 FROM selected_run_registry sr
                 JOIN backtest_run_set_members m ON m.suite_hash=sr.run_hash
                 JOIN backtest_run_specs s ON s.run_hash=m.run_hash
                 JOIN backtest_runs r ON r.run_id=s.run_id
                WHERE sr.report_type='strategy_center'
                ORDER BY sr.strategy, m.period_label"""
        ).fetchall()

        members = []
        for row in rows:
            evidence = _replay_evidence(conn, {"run_id": row["run_id"]})
            params = json.loads(row["parameter_json"] or "{}")
            snapshot = params.get("_source_snapshot") or params.get("source_snapshot") or {}
            members.append({
                "strategy": row["strategy"],
                "period_label": row["period_label"],
                "suite_hash": row["suite_hash"],
                "component_hash": row["component_hash"],
                "selected_run_id": row["run_id"],
                "start_date": str(row["start_date"]),
                "end_date": str(row["end_date"]),
                "engine_version": row["engine_version"],
                "git_commit": row["git_commit"],
                "signal_timing": row["signal_timing"],
                "execution_timing": row["execution_timing"],
                "market_cap_mode": row["market_cap_mode"],
                "universe_version": row["universe_version"],
                "allocation_rule": row["allocation_rule"],
                "fee_model": row["fee_model"],
                "data_asof_ts": params.get("data_asof_ts"),
                "revision_fingerprint": snapshot.get("revision_fingerprint"),
                "selected_status": row["status"],
                "selected_return_pct": row["total_return_pct"],
                "selected_mdd_pct": row["max_drawdown_pct"],
                "selected_total_trades": row["total_trades"],
                "replay_evidence": evidence,
                "replay_required": evidence.get("status") != "passed",
            })

    return {
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "read_only": True,
        "selection_source": "selected_run_registry",
        "member_count": len(members),
        "replay_candidate_count": sum(not item["replay_required"] for item in members),
        "replay_required_count": sum(item["replay_required"] for item in members),
        "members": members,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "research_outputs/selected_strategy_replay_plan_20261020.json",
    )
    args = parser.parse_args()
    result = build_plan()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({key: result[key] for key in ("checked_at", "member_count", "replay_candidate_count", "replay_required_count")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
