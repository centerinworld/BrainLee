#!/usr/bin/env python3
"""Run exact-spec replays for the 162 selected strategy runs.

The original 162 runs were produced at git commit d08d692. backtest_common.py
has changed since then, which means running from HEAD would produce a different
_code_fingerprint and run_hash, preventing replay evidence from being recorded.

This script therefore:
  1. Creates a temporary git worktree at d08d692.
  2. Invokes each strategy runner from inside that worktree so backtest_common.py
     matches the original fingerprint.
  3. Detects idempotency: if the run_hash already has a second entry in
     backtest_run_specs, the run is considered replayed.
  4. Cleans up the worktree when finished (or on --keep-worktree).

Usage:
  # Dry-run: show plan without running anything
  venv/bin/python3 scripts/ops/run_selected_strategy_replays.py

  # Run up to N replays per strategy
  venv/bin/python3 scripts/ops/run_selected_strategy_replays.py --run --limit 6

  # Run a single strategy
  venv/bin/python3 scripts/ops/run_selected_strategy_replays.py --run --strategy composite

  # Run all 162
  venv/bin/python3 scripts/ops/run_selected_strategy_replays.py --run --limit 162
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from btfix_runsets import is_allowed
from scripts.ops.bt_hypothesis_identity import derive_hypothesis_id, validate_hypothesis_id
PLAN_PATH = ROOT / "research_outputs/selected_strategy_replay_plan_20261020.json"
TARGET_COMMIT = "d08d692"  # legacy exact replays; PIT run sets override this.


def _task_temp_root() -> str:
    """Use the configured large temporary volume for every replay artifact."""
    root = os.environ.get("TMPDIR")
    if not root:
        raise RuntimeError("TMPDIR is required for replay worktrees and audit files")
    path = Path(root).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return str(path)

# Mapping from strategy registry name → run_backtest_* function name in backtest.py
STRATEGY_FN: dict[str, str] = {
    "composite": "run_backtest_composite",
    "contract_momentum": "run_backtest_contract_momentum",
    "deep_recovery": "run_backtest_deep_recovery",
    "earnings_conviction": "run_backtest_earnings_conviction",
    "earnings_supply_discovery": "run_backtest_earnings_supply_discovery",
    "extreme_dd_volume": "run_backtest_extreme_dd_volume",
    "golden_cross": "run_backtest_golden_cross",
    "high_profit_compound": "run_backtest_high_profit_compound",
    "low_base_breakout": "run_backtest_low_base_breakout",
    "megatrend": "run_backtest_megatrend",
    "minervini": "run_backtest_minervini_trend_template",
    "moonshot_turnaround": "run_backtest_moonshot_turnaround",
    "recovery": "run_backtest_recovery",
    "regime_adaptive": "run_backtest_regime_adaptive",
    "se_momentum": "run_backtest_se_momentum",
    "sector_focus": "run_backtest_sector",
    "turnaround": "run_backtest_turnaround",
    "v1_value": "run_backtest_v1",
    "v10": "run_backtest_v10",
    "v11": "run_backtest_v11",
    "v12": "run_backtest_v12",
    "v2": "run_backtest_v2",
    "v4": "run_backtest",          # base.py v4_portfolio_nextopen_cashledger
    "v5": "run_backtest_v5",
    "v8": "run_backtest_v8",
    "v_trend": "run_backtest_v1",  # generic cashledger with _is_buy_v1
    "vbr": "run_backtest_hidden_rev",
}

# Parameters from parameter_json that map directly to runner kwargs
# (keys present in parameter_json → kwarg name)
_PASSTHROUGH_PARAMS = [
    "start", "end", "per_stock", "max_positions",
    "data_asof_ts",
    "pit_financials",
    "survivorship_contract",
    "execution_contract",
    "run_set_id", "run_set_member",
    # P0-3 identity-family provenance
    "hypothesis_id", "parameter_hash", "exit_policy_hash", "universe_hash",
    "benchmark_hash", "seed_group", "family_key", "family_id",
    # composite-specific
    "use_event_bonus", "use_material_backlog_bonus", "use_market_filter",
    "use_contract_bonus", "use_segment_bonus",
    "fast_crash_gate", "fast_crash_drop", "fast_crash_days",
    "trail_stop_gate", "trail_stop_pct", "trail_min_profit",
    "vol_scale_gate", "vol_scale_lookback", "vol_scale_threshold",
    "vol_scale_factor", "vol_scale_smooth",
    "dynamic_score_gate", "dynamic_score_boost",
    "dynamic_stop_gate", "dynamic_stop_widen",
    "conviction_sizing_gate", "conviction_sizing_low", "conviction_sizing_high",
    "value_trap_gate", "value_trap_min_tvol_억", "value_trap_max_concentration",
    "value_trap_extreme_concentration",
    "event_hold_grace_gate", "event_hold_grace_days",
    "component_weights",
    # generic cashledger
    "stop_loss", "take_profit", "trail_stop", "mktcap_min",
    "max_new_per_month", "avoid_overheat", "chart_confluence",
    "asof_mktcap",
    "adjusted_prices", "selection_order",
]
_MINERVINI_INTERNAL_PARAMS = {
    "use_market_filter", "stop_loss", "take_profit", "trail_stop", "mktcap_min",
    "max_new_per_month", "avoid_overheat", "fast_crash_gate", "fast_crash_drop",
    "fast_crash_days", "trail_stop_gate", "trail_stop_pct", "trail_min_profit",
    "vol_scale_gate", "vol_scale_lookback", "vol_scale_threshold", "vol_scale_factor",
    "vol_scale_smooth", "dynamic_score_gate", "dynamic_score_boost", "dynamic_stop_gate",
    "dynamic_stop_widen", "conviction_sizing_gate", "conviction_sizing_low",
    "conviction_sizing_high", "value_trap_gate", "value_trap_min_tvol_억",
    "value_trap_max_concentration", "value_trap_extreme_concentration",
    "selection_order",
}


def _snapshot_drift(original_params: dict[str, Any], current_snapshot: dict[str, Any]) -> dict[str, Any]:
    """Return changed source-snapshot fields that make an exact replay invalid."""
    original = original_params.get("_source_snapshot") or {}
    drift: dict[str, Any] = {}
    for key in ("fingerprint_version", "fingerprint", "revision_fingerprint", "period"):
        if original.get(key) != current_snapshot.get(key):
            drift[key] = {"original": original.get(key), "current": current_snapshot.get(key)}
    original_extras = original_params.get("_data_revision_extras") or {}
    current_extras = current_snapshot.get("_data_revision_extras") or {}
    for key in sorted(set(original_extras) | set(current_extras)):
        if original_extras.get(key) != current_extras.get(key):
            drift[f"data_revision_extras.{key}"] = {
                "original": original_extras.get(key),
                "current": current_extras.get(key),
            }
    return drift


def _replay_run_id(original_run_id: str) -> str:
    """Return the stable file-sink id for a replay of one source run."""
    return f"rp_{original_run_id}"


def _build_call_script(fn_name: str, params: dict[str, Any], replay_run_id: str,
                       run_set_config: dict[str, Any] | None = None,
                       member: dict[str, Any] | None = None) -> str:
    """Return a Python one-shot script that calls fn_name with the stored params."""
    kwargs: dict[str, Any] = {}
    # Rename start/end to start_date/end_date (most runners use that convention)
    kwargs["start_date"] = params.get("start") or params.get("start_date")
    kwargs["end_date"] = params.get("end") or params.get("end_date")
    for key in _PASSTHROUGH_PARAMS:
        if key in params and params[key] is not None and key not in ("start", "end"):
            # Minervini hard-codes this internal filter and intentionally does
            # not expose the generic engine kwarg.  Passing the historical
            # parameter here makes manifest replay fail before the engine.
            if fn_name == "run_backtest_minervini_trend_template" and key in _MINERVINI_INTERNAL_PARAMS:
                continue
            # Provenance identity is consumed by the BT-FIX boundary through
            # run_set_member. Legacy strategy functions must never receive it.
            if key != "hypothesis_id":
                kwargs[key] = params[key]
    if run_set_config:
        defaults = run_set_config.get("defaults", {})
        # An explicit PIT run-set overrides the historical member's stored
        # flag; otherwise a legacy false value silently disables the contract.
        if "pit_financials" in defaults:
            kwargs["pit_financials"] = bool(defaults["pit_financials"])
        if run_set_config.get("run_set_id"):
            _run_set_id = str(run_set_config["run_set_id"])
            kwargs["run_set_id"] = _run_set_id
            if is_allowed(_run_set_id):
                for key in ("adjusted_prices", "asof_mktcap", "pit_universe", "survivorship_contract"):
                    if key in defaults:
                        kwargs[key] = bool(defaults[key])
            declared = run_set_config.get("members") or []
            kwargs["run_set_member"] = run_set_config.get("member") or member or (
                declared[0] if len(declared) == 1 else None
            )
    selected_member = kwargs.get("run_set_member") or member
    if selected_member is not None:
        selected_member = dict(selected_member)
        expected = derive_hypothesis_id(selected_member.get("strategy") or params.get("strategy") or fn_name)
        supplied = selected_member.get("hypothesis_id")
        if supplied is not None:
            validate_hypothesis_id(selected_member.get("strategy") or params.get("strategy") or fn_name, supplied)
        param_identity = params.get("hypothesis_id")
        if param_identity is not None:
            validate_hypothesis_id(selected_member.get("strategy") or params.get("strategy") or fn_name, param_identity)
        selected_member["hypothesis_id"] = expected
        kwargs["run_set_member"] = selected_member
    kwargs["run_id"] = replay_run_id
    kwargs["run_name"] = f"replay_{replay_run_id}"

    # Serialize kwargs — only include non-None values
    # The generated file is executed by Python, not parsed as JSON.  JSON's
    # lower-case true/false/null are invalid Python literals and caused every
    # composite replay to fail before the runner was called.
    kw_lines = ",\n    ".join(
        f"{k}={repr(v)}" for k, v in kwargs.items() if v is not None
    )
    return (
        "import sys, backtest as bt\n"
        f"run_id = bt.{fn_name}(\n    {kw_lines}\n)\n"
        "print('run_id=' + str(run_id))\n"
    )


def _member_key(member: dict[str, Any]) -> tuple[str, str, str, str]:
    return (str(member.get("strategy", "")), str(member.get("period_label", "")),
            str(member.get("start_date", "")), str(member.get("end_date", "")))


def _config_scope(config: dict[str, Any]) -> set[tuple[str, str, str, str]]:
    return {_member_key(member) for member in (config.get("members") or [])}


def _validate_run_set_config(config: dict[str, Any], plan_members: list[dict[str, Any]]) -> None:
    """Require a one-to-one, exact member scope for a PIT run set."""
    members = config.get("members") or []
    if not members:
        raise SystemExit("run-set config must declare exact members")
    keys = [_member_key(member) for member in members]
    if len(keys) != len(set(keys)):
        raise SystemExit("run-set config contains duplicate members")
    source_files = config.get("source_files") or []
    if len(source_files) != len(set(source_files)):
        raise SystemExit("run-set config contains duplicate source files")
    if any(Path(path).is_absolute() or ".." in Path(path).parts for path in source_files):
        raise SystemExit("run-set config source_files must be relative and confined to runtime")
    plan_scope = {_member_key(member) for member in plan_members}
    if set(keys) - plan_scope:
        raise SystemExit("run-set config contains members absent from replay plan")
    if config.get("defaults", {}).get("pit_financials") is True:
        if not config.get("source_commit"):
            raise SystemExit("PIT run-set config must name source_commit")
        if not config.get("source_files"):
            raise SystemExit("PIT run-set config must name source_files")
        missing = [path for path in source_files if not (ROOT / path).is_file()]
        if missing:
            raise SystemExit(f"PIT run-set source file missing: {missing[0]}")


def _target_commit(config: dict[str, Any] | None) -> str:
    if config and config.get("defaults", {}).get("pit_financials"):
        return str(config.get("source_commit") or "HEAD")
    return TARGET_COMMIT


def _already_replayed(conn: Any, run_hash: str) -> bool:
    """Return True if at least two entries share this run_hash (original + one replay)."""
    cnt = conn.execute(
        "SELECT COUNT(*) FROM backtest_run_specs WHERE run_hash=%s", (run_hash,)
    ).fetchone()[0]
    return cnt >= 2


def _get_run_hash(conn: Any, run_id: str) -> str | None:
    row = conn.execute(
        "SELECT run_hash FROM backtest_run_specs WHERE run_id=%s", (run_id,)
    ).fetchone()
    return row[0] if row else None


def _setup_worktree(worktree_dir: str, target_commit: str = TARGET_COMMIT) -> Path:
    wt = Path(worktree_dir)
    result = subprocess.run(
        ["git", "worktree", "add", str(wt), target_commit],
        cwd=ROOT, capture_output=True, text=True,
    )
    if result.returncode != 0:
        # Some managed checkouts expose the repository read-only except for
        # the working tree, so .git/worktrees cannot be created.  A local
        # disposable clone has the same isolation and stays under TMPDIR.
        clone = subprocess.run(
            ["git", "clone", "--no-local", "--quiet", str(ROOT), str(wt)],
            cwd=ROOT, capture_output=True, text=True,
        )
        if clone.returncode != 0:
            raise RuntimeError(
                f"git worktree add failed: {result.stderr.strip()}; "
                f"git clone fallback failed: {clone.stderr.strip()}"
            )
        checkout = subprocess.run(
            ["git", "checkout", "--detach", target_commit],
            cwd=wt, capture_output=True, text=True,
        )
        if checkout.returncode != 0:
            shutil.rmtree(wt, ignore_errors=True)
            raise RuntimeError(f"git clone checkout failed: {checkout.stderr.strip()}")
    return wt


def _sync_source_files(worktree: Path, config: dict[str, Any] | None) -> None:
    """Copy explicitly declared uncommitted PIT sources into the checkout."""
    if not config or not config.get("defaults", {}).get("pit_financials"):
        return
    for relative in config.get("source_files") or []:
        source = ROOT / relative
        target = worktree / relative
        if not source.is_file():
            raise RuntimeError(f"PIT source file missing: {source}")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def _remove_worktree(worktree_path: Path) -> None:
    subprocess.run(
        ["git", "worktree", "remove", "--force", str(worktree_path)],
        cwd=ROOT, capture_output=True,
    )
    if worktree_path.exists():
        shutil.rmtree(worktree_path, ignore_errors=True)


def _run_replay_in_worktree(
    worktree: Path, call_script: str, venv_python: str, timeout: int = 600,
    env: dict[str, str] | None = None,
) -> tuple[bool, str]:
    """Run call_script inside worktree using venv_python. Returns (ok, output)."""
    # The generated launcher is an execution artifact, not part of the source
    # tree.  Keeping it in the worktree made git_state() observe a dirty file
    # while the engine captured its manifest, defeating strict reproducibility.
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".py", dir=_task_temp_root(), delete=False
    ) as f:
        f.write(f"import sys\nsys.path.insert(0, {str(worktree)!r})\n")
        f.write(call_script)
        script_path = f.name
    try:
        child_env = os.environ.copy()
        if env:
            child_env.update(env)
        child_env["PYTHONPATH"] = os.pathsep.join(
            [str(worktree), child_env.get("PYTHONPATH", "")]
        ).rstrip(os.pathsep)
        result = subprocess.run(
            [venv_python, script_path],
            cwd=worktree, capture_output=True, text=True, timeout=timeout,
            env=child_env,
        )
        output = result.stdout + result.stderr
        return result.returncode == 0, output
    except subprocess.TimeoutExpired:
        return False, "TIMEOUT"
    finally:
        try:
            os.unlink(script_path)
        except OSError:
            pass


def _capture_canonical_sink_result(sink: Path, run_id: str) -> dict[str, Any] | None:
    """Write the named-metric result beside the raw file-sink payload.

    ST-06's old capture code treated legacy summary/DB values as a positional
    tuple.  P1-8 keeps the raw evidence and emits an incomplete, schema-marked
    result when fields cannot be proven by name.
    """
    raw_path = sink / f"result_{run_id}.json"
    if not raw_path.is_file():
        return None
    from btfix_p1_8 import capture_result_payload
    normalized = capture_result_payload(json.loads(raw_path.read_text()))
    out_path = sink / f"result_canonical_{run_id}.json"
    out_path.write_text(json.dumps(normalized, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    return normalized


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="actually execute replays")
    parser.add_argument("--strategy", help="limit to one strategy name")
    parser.add_argument("--limit", type=int, default=6, help="max replays to run (default 6)")
    parser.add_argument("--keep-worktree", action="store_true")
    parser.add_argument("--timeout", type=int, default=600, help="seconds per run")
    parser.add_argument(
        "--allow-data-drift",
        action="store_true",
        help="run despite a source snapshot mismatch; results are never exact replay evidence",
    )
    parser.add_argument(
        "--run-set-config", type=Path,
        help="apply defaults from a new run-set config (legacy runs remain unchanged)",
    )
    parser.add_argument(
        "--manifest", type=Path,
        help="replay one BT-FIX run from its file-sink manifest, without reading a DB run spec",
    )
    parser.add_argument(
        "--allow-dirty-worktree", action="store_true",
        help="allow a dirty worktree only for an approved BT-FIX run-set and record its content hash",
    )
    args = parser.parse_args(argv)

    if args.manifest and args.run_set_config:
        raise SystemExit("--manifest and --run-set-config are mutually exclusive")
    manifest_payload = None
    run_set_config_path = None
    run_set_config = None
    if args.manifest:
        manifest_payload = json.loads(args.manifest.read_text())
        params = manifest_payload.get("parameters") or {}
        run_set_id = manifest_payload.get("run_set_id") or params.get("run_set_id")
        if not is_allowed(run_set_id):
            raise SystemExit("refusing non-BT-FIX manifest")
        config_info = manifest_payload.get("config") or {}
        config_path = config_info.get("path")
        if not config_path:
            raise SystemExit("BT-FIX manifest has no config path")
        run_set_config_path = Path(config_path)
        if not run_set_config_path.is_absolute():
            run_set_config_path = ROOT / run_set_config_path
        from btfix_p1_8 import sha256_file
        expected_config_hash = config_info.get("sha256")
        if not run_set_config_path.is_file() or sha256_file(run_set_config_path) != expected_config_hash:
            raise SystemExit("BT-FIX manifest config hash mismatch or missing config")
        for name, expected_hash in (manifest_payload.get("rule_files") or {}).items():
            rule_path = Path(name)
            if not rule_path.is_absolute():
                rule_path = ROOT / rule_path
            if not rule_path.is_file() or sha256_file(rule_path) != expected_hash:
                raise SystemExit(f"BT-FIX manifest rule-file hash mismatch or missing file: {name}")
        run_set_config = json.loads(run_set_config_path.read_text())
        if str(run_set_config.get("run_set_id")) != str(run_set_id):
            raise SystemExit("BT-FIX manifest/config run_set_id mismatch")
    if args.run_set_config:
        run_set_config = json.loads(args.run_set_config.read_text())
        run_set_config_path = args.run_set_config.resolve()
        if not is_allowed(run_set_config.get("run_set_id")):
            raise SystemExit("refusing non-BT-FIX run-set config")
        if args.allow_dirty_worktree is False and is_allowed(run_set_config.get("run_set_id")):
            # The engine boundary also enforces this.  This early check makes a
            # dry-run visibly fail before creating a worktree or opening DB reads.
            import btfix_p1_8
            state = btfix_p1_8.git_state(ROOT)
            if state["dirty"]:
                raise SystemExit("BT-FIX P1-8 refuses dirty worktree; pass --allow-dirty-worktree")
    elif args.allow_dirty_worktree and not manifest_payload:
        raise SystemExit("--allow-dirty-worktree is only valid for an approved BT-FIX run-set")

    plan = json.loads(PLAN_PATH.read_text())
    members = plan["members"]
    if manifest_payload:
        manifest_params = manifest_payload["parameters"]
        manifest_period = next(
            (str(item.get("period_label")) for item in (run_set_config or {}).get("members", [])
             if item.get("strategy") == manifest_payload["strategy"]
             and item.get("start_date") == manifest_params.get("start")
             and item.get("end_date") == manifest_params.get("end")),
            f"{manifest_params.get('start')}~{manifest_params.get('end')}",
        )
        members = [{
            "strategy": manifest_payload["strategy"],
            "period_label": manifest_period,
            "start_date": manifest_params.get("start"),
            "end_date": manifest_params.get("end"),
            "selected_run_id": manifest_payload["run_id"],
        }]
    if run_set_config:
        _validate_run_set_config(run_set_config, members)
        scope = _config_scope(run_set_config)
        members = [m for m in members if _member_key(m) in scope]
    if args.strategy:
        members = [m for m in members if m["strategy"] == args.strategy]
        if not members:
            print(f"ERROR: strategy '{args.strategy}' not found in plan", file=sys.stderr)
            return 2

    sys.path.insert(0, str(ROOT))
    from db_compat import connect_primary_db  # noqa: E402

    conn = connect_primary_db(readonly=True)
    from run_registry import source_snapshot
    need_replay = []
    already_done = []
    unknown_strategy = []
    data_drift = []
    drift_by_run_id: dict[str, dict[str, Any]] = {}
    for m in members:
        strat = m["strategy"]
        if strat not in STRATEGY_FN:
            unknown_strategy.append(strat)
            continue
        run_id = m["selected_run_id"]
        spec_row = None
        if manifest_payload:
            params = dict(manifest_payload["parameters"])
            params.setdefault("_source_snapshot", (manifest_payload.get("db_snapshot") or {}).get("source_snapshot", {}))
            run_hash = None
        else:
            spec_row = conn.execute(
                "SELECT run_hash, parameter_json FROM backtest_run_specs WHERE run_id=%s",
                (run_id,),
            ).fetchone()
            run_hash = spec_row[0] if spec_row else None
        if run_hash and _already_replayed(conn, run_hash):
            already_done.append(m)
        else:
            if not manifest_payload:
                params = json.loads(spec_row[1]) if spec_row and spec_row[1] else {}
            current = source_snapshot(
                conn,
                start_date=m.get("start_date"),
                end_date=m.get("end_date"),
            )
            from backtest_common import _data_revision_extras
            current["_data_revision_extras"] = _data_revision_extras(conn)
            drift = _snapshot_drift(params, current)
            if drift:
                drift_by_run_id[run_id] = drift
            if drift and not args.allow_data_drift:
                data_drift.append({
                    "strategy": m["strategy"],
                    "period_label": m["period_label"],
                    "run_id": run_id,
                    "run_hash": run_hash,
                    "drift": drift,
                })
            else:
                need_replay.append(m)
    conn.close()

    print(json.dumps({
        "plan_total": len(members),
        "already_replayed": len(already_done),
        "need_replay": len(need_replay),
        "blocked_data_drift": len(data_drift),
        "allow_data_drift": args.allow_data_drift,
        "unknown_strategy": unknown_strategy,
        "mode": "run" if args.run else "dry_run",
        "limit": args.limit,
    }, ensure_ascii=False))

    if unknown_strategy:
        print(f"WARNING: unknown strategies: {unknown_strategy}", file=sys.stderr)

    output_sink = None
    if run_set_config:
        output_sink = Path(_task_temp_root()) / "research_outputs" / str(run_set_config["run_set_id"])
        output_sink.mkdir(parents=True, exist_ok=True)

    if not args.run or not need_replay:
        if data_drift:
            out_path = (output_sink or ROOT / "research_outputs") / "replay_data_drift_latest.json"
            out_path.write_text(json.dumps({"results": data_drift}, ensure_ascii=False, indent=2))
            latest = (output_sink or ROOT / "research_outputs") / "replay_results_latest.json"
            latest.write_text(json.dumps({
                "results": [
                    {**item, "status": "blocked_data_drift"}
                    for item in data_drift
                ]
            }, ensure_ascii=False, indent=2))
            print(f"Data snapshot drift blocked {len(data_drift)} replay(s); details saved to {out_path}")
        return 0

    to_run = need_replay[: args.limit]
    venv_python = str(ROOT / "venv/bin/python3")
    if not Path(venv_python).exists():
        print(f"ERROR: venv not found at {venv_python}", file=sys.stderr)
        return 2

    worktree_dir = tempfile.mkdtemp(prefix="replay_wt_", dir=_task_temp_root())
    worktree: Path | None = None
    try:
        target_commit = _target_commit(run_set_config)
        print(f"Setting up worktree at {worktree_dir} for commit {target_commit}…")
        worktree = _setup_worktree(worktree_dir, target_commit)
        _sync_source_files(worktree, run_set_config)
        audit_dir = output_sink

        results = []
        for i, m in enumerate(to_run, 1):
            strat = m["strategy"]
            fn_name = STRATEGY_FN[strat]
            orig_run_id = m["selected_run_id"]

            conn2 = connect_primary_db(readonly=True)
            if manifest_payload:
                run_hash = None
                row = (json.dumps(manifest_payload["parameters"]),)
            else:
                run_hash = _get_run_hash(conn2, orig_run_id)
                row = conn2.execute(
                    "SELECT parameter_json FROM backtest_run_specs WHERE run_id=%s",
                    (orig_run_id,),
                ).fetchone()
            conn2.close()

            if row is None:
                results.append({"run_id": orig_run_id, "status": "spec_missing"})
                continue

            params = json.loads(row[0])
            replay_run_id = _replay_run_id(orig_run_id)
            call_script = _build_call_script(fn_name, params, replay_run_id, run_set_config, m)

            print(f"[{i}/{len(to_run)}] {strat} {m['period_label']} ({orig_run_id}) → {replay_run_id}")
            env = os.environ.copy()
            if audit_dir is not None:
                env["BT_FILE_SINK_DIR"] = str(audit_dir)
            if run_set_config:
                env["BT_RUN_SET_CONFIG_PATH"] = str(run_set_config_path)
                env["BT_RUN_SET_ID"] = str(run_set_config.get("run_set_id"))
                env["BT_ALLOW_DIRTY_WORKTREE"] = "1" if args.allow_dirty_worktree else "0"
                env["BT_RULE_FILES_JSON"] = json.dumps(run_set_config.get("rule_files") or [])
            ok, output = _run_replay_in_worktree(worktree, call_script, venv_python,
                                                 timeout=args.timeout, env=env)
            canonical_capture = None
            if audit_dir is not None and run_set_config:
                canonical_capture = _capture_canonical_sink_result(audit_dir, replay_run_id)
            drift = drift_by_run_id.get(orig_run_id)
            status = (
                "completed_data_drift" if ok and drift else
                "ok" if ok else "failed"
            )
            results.append({
                "orig_run_id": orig_run_id,
                "replay_run_id": replay_run_id,
                "strategy": strat,
                "period_label": m["period_label"],
                "status": status,
                "exact_replay": bool(ok and not drift),
                "data_drift": drift,
                "canonical_capture": canonical_capture,
                "output_tail": output[-500:] if output else "",
            })
            print(f"  → {status}")

        out_path = (output_sink or ROOT / "research_outputs") / "replay_results_latest.json"
        out_path.write_text(json.dumps({"results": results}, ensure_ascii=False, indent=2))
        print(f"\nResults saved to {out_path}")
        passed = sum(1 for r in results if r["status"] == "ok")
        print(f"passed={passed}/{len(results)}")

    finally:
        if worktree and not args.keep_worktree:
            print("Cleaning up worktree…")
            _remove_worktree(worktree)
        elif worktree_dir and not (worktree and args.keep_worktree):
            shutil.rmtree(worktree_dir, ignore_errors=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
