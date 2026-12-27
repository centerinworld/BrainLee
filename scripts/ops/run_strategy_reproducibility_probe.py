#!/usr/bin/env python3
"""Run a non-selecting, same-spec reproducibility probe for one strategy period.

The probe appends ordinary completed backtest rows but never changes the
selected strategy registry. A period passes only when both runs have the same
run fingerprint and result metrics.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from db_compat import connect_primary_db  # noqa: E402
from run_registry import register_artifact  # noqa: E402
from strategy_governance import compare_reproducibility  # noqa: E402
from scripts.rerun_selected_after_price_repair import _run_one, _selected_specs  # noqa: E402


def _result(run_id: str) -> dict:
    conn = connect_primary_db(timeout=60, readonly=True)
    try:
        row = conn.execute(
            """SELECT r.run_id,r.total_return_pct,r.max_drawdown_pct,r.win_rate,r.total_trades,
                             s.run_hash,s.parameter_json
                      FROM backtest_runs r JOIN backtest_run_specs s ON s.run_id=r.run_id
                     WHERE r.run_id=?""", (run_id,)
        ).fetchone()
        if not row:
            raise RuntimeError(f"missing completed run {run_id}")
        item = dict(row)
        params = json.loads(item.pop("parameter_json") or "{}")
        snapshot = params.get("_source_snapshot") or {}
        item["source_fingerprint"] = snapshot.get("fingerprint")
        return item
    finally:
        conn.close()


def probe(strategy: str, limit: int = 1, workers: int = 1) -> dict:
    specs = _selected_specs({strategy}).get(strategy) or []
    if not specs:
        raise RuntimeError(f"no selected strategy-center specs found for {strategy}")
    # Keep a deterministic period order and never touch selection state.
    specs = sorted(specs, key=lambda item: item["label"])[: max(1, limit)]
    periods = []
    for spec in specs:
        first = _run_one(strategy, spec)
        second = _run_one(strategy, spec)
        a, b = _result(first["run_id"]), _result(second["run_id"])
        metric = compare_reproducibility(a, b)
        same_fingerprint = bool(a.get("run_hash") and a.get("run_hash") == b.get("run_hash"))
        same_source = bool(a.get("source_fingerprint") and a.get("source_fingerprint") == b.get("source_fingerprint"))
        passed = bool(metric["passed"] and same_fingerprint and same_source)
        details = {
            "strategy": strategy, "period": spec["label"],
            "run_ids": [a["run_id"], b["run_id"]],
            "run_hashes": [a.get("run_hash"), b.get("run_hash")],
            "source_fingerprints": [a.get("source_fingerprint"), b.get("source_fingerprint")],
            "metrics": metric, "same_fingerprint": same_fingerprint,
            "same_source": same_source,
        }
        if a.get("run_hash") and a.get("run_hash") == b.get("run_hash"):
            register_artifact(a["run_hash"], "reproducibility", passed, details)
        periods.append({
            "strategy": strategy, "period": spec["label"],
            "run_ids": [a["run_id"], b["run_id"]],
            "run_hashes": [a.get("run_hash"), b.get("run_hash")],
            "source_fingerprints": [a.get("source_fingerprint"), b.get("source_fingerprint")],
            "metrics": metric, "same_fingerprint": same_fingerprint,
            "same_source": same_source, "status": "passed" if passed else "failed",
        })
    return {"strategy": strategy, "periods": periods,
            "passed": sum(item["status"] == "passed" for item in periods),
            "failed": sum(item["status"] == "failed" for item in periods),
            "registry_changed": False}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--strategy", default="v8")
    parser.add_argument("--limit", type=int, default=1)
    args = parser.parse_args()
    print(json.dumps(probe(args.strategy, args.limit), ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
