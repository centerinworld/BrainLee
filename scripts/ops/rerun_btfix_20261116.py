#!/usr/bin/env python3
"""Resumable, file-sink-only BT-FIX RERUN-162 executor.

This wrapper is intentionally run-set local.  It never calls a registry write
path; the selected run specs are read from a read-only PostgreSQL connection.
The engine is executed from a disposable checkout under TMPDIR, with the
BT-FIX namespace adapted to the new run-set id for this execution only.
"""
from __future__ import annotations

import argparse, hashlib, importlib.util, json, os, shutil, subprocess, sys, tempfile, time
from datetime import datetime
from pathlib import Path
from btfix_runsets import is_allowed
from scripts.ops.bt_hypothesis_identity import derive_hypothesis_id, validate_hypothesis_id

ROOT = Path(__file__).resolve().parents[2]
RUN_SET = "rs_20261116_btfix"
OUT = Path(os.environ.get("BT_RERUN_OUT", ROOT / "research_outputs/plan_strat_20261116/RERUN162"))
PLAN = ROOT / "research_outputs/selected_strategy_replay_plan_20261020.json"
PERIODS = ("20.3~21.11", "21.12~22.10", "22.11~23.10", "23.11~24.12", "24.6~25.5", "25.6~26.3")
BLOCKED = {
    "moonshot_turnaround": "D&A blocker",
    "recovery": "D&A blocker",
    "v2": "income/BS readiness blocker",
    "regime_adaptive": "mapping hold",
    "v10": "mapping hold",
    "v11": "mapping hold",
}
# The v2 failure set: the six shared classifications include v10/v11, but those
# 12 cells remain an existing mapping hold and were not attempted in v2.
RERUN_SHARED_RUNNABLE = {"v1_value", "v_trend", "v5", "vbr", "contract_momentum"}
BTFIX_FLAGS = {
    "pit_financials": True, "adjusted_prices": True, "asof_mktcap": True,
    "pit_universe": True, "execution_contract": True,
    "survivorship_contract": True,
}
IDENTITY_FIELDS = (
    "hypothesis_id", "parameter_hash", "exit_policy_hash", "universe_hash",
    "benchmark_hash", "seed_group", "family_key", "family_id",
)
BTWIRE_SOURCE_FILES = [
    # Imported by db_compat; copy the centralized guard into the disposable
    # checkout so the runner cannot fail on a missing source file.
    "weekend_write_guard.py",
    "backtest.py", "backtest_common.py", "btfix_engine_boundary.py",
    "btfix_runsets.py",
    "db_compat.py", "db_utils.py",
    "btfix_p0_2.py", "btfix_p0_3.py", "btfix_p0_3_family_registry.json",
    "btfix_p0_4.py", "btfix_p1_5.py", "btfix_p1_6.py", "btfix_p1_7.py",
    "btfix_p1_7_decision_rule.json", "btfix_p1_8.py", "pit_reader.py",
    "pit_financial_loader.py", "backtest_strategies/base.py",
    "backtest_strategies/composite.py", "backtest_strategies/contract_momentum.py",
    "backtest_strategies/deep_recovery.py", "backtest_strategies/earnings_conviction.py",
    "backtest_strategies/earnings_supply_discovery.py", "backtest_strategies/extreme_dd_volume.py",
    "backtest_strategies/golden_cross.py", "backtest_strategies/high_profit_compound.py",
    "backtest_strategies/low_base_breakout.py", "backtest_strategies/megatrend.py",
    "backtest_strategies/minervini_trend_template.py", "backtest_strategies/moonshot_turnaround.py",
    "backtest_strategies/recovery.py", "backtest_strategies/regime_adaptive.py",
    "backtest_strategies/se_momentum.py", "backtest_strategies/sector.py",
    "backtest_strategies/turnaround.py", "backtest_strategies/v1.py",
    "backtest_strategies/v10.py", "backtest_strategies/v11.py", "backtest_strategies/v12.py",
    "backtest_strategies/v2.py", "backtest_strategies/v5.py", "backtest_strategies/v8.py",
    "backtest_strategies/value.py", "backtest_strategies/hidden_rev.py",
    "scripts/ops/rerun_btfix_20261116.py",
]

def identity_fields(strategy, params):
    """Supply P0-3 identity fields from the immutable family registry."""
    registry = json.loads((ROOT / "btfix_p0_3_family_registry.json").read_text())
    entry = registry["strategies"].get(strategy)
    if not entry:
        raise SystemExit(f"strategy missing from pre-registered family registry: {strategy}")
    family_key = [str(x) for x in entry["family_key"]]
    family_id = "family:" + hashlib.sha256("|".join(family_key).encode()).hexdigest()
    parameter_hash = sha256_json({k: v for k, v in params.items() if k not in {
        "run_id", "run_name", "run_set_id", "run_set_member",
    }})
    return {
        "hypothesis_id": derive_hypothesis_id(strategy),
        "parameter_hash": parameter_hash,
        "exit_policy_hash": sha256_json({k: params.get(k) for k in (
            "stop_loss", "take_profit", "trail_stop", "trail_pct", "trail",
            "max_hold", "strict_exec")}),
        "universe_hash": sha256_json({"kind": "pit_equity_krx", "contract": "security_master_history_v3"}),
        "benchmark_hash": sha256_json({"benchmarks": ["KOSPI", "KOSDAQ", "equal_weight_pit"]}),
        "seed_group": "BT-FIX-20261116",
        "family_key": family_key,
        "family_id": family_id,
    }

def load_old_runner():
    p = ROOT / "scripts/ops/run_selected_strategy_replays.py"
    spec = importlib.util.spec_from_file_location("old_replay_runner", p)
    mod = importlib.util.module_from_spec(spec); assert spec and spec.loader
    spec.loader.exec_module(mod); return mod

def now_kst():
    return datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")

def in_stop_window():
    h, m = map(int, datetime.now().astimezone().strftime("%H:%M").split(":"))
    return (h, m) >= (15, 20) and (h, m) < (19, 30)

def disk_ok():
    out = subprocess.check_output(["df", "-g", "/"], text=True).splitlines()[-1].split()
    return float(out[3]) >= 5.0, float(out[3])

def sha256_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def sha256_json(v):
    return hashlib.sha256(json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def build_call_script(fn_name, params, replay_run_id, member):
    """Build a runner call with engine kwargs separated from provenance.

    ``backtest`` exports wrappers with ``*args, **kwargs``.  Filtering against
    that wrapper therefore does not protect the underlying strategy function;
    the generated launcher unwraps it at runtime and filters against the real
    signature.  BT-FIX contract flags remain wrapper metadata, while P0-3
    identity fields remain in ``run_set_member`` and the manifest.
    """
    strategy = member.get("strategy")
    expected_hypothesis_id = derive_hypothesis_id(strategy)
    validate_hypothesis_id(strategy, member.get("hypothesis_id"))
    if params.get("hypothesis_id") is not None:
        validate_hypothesis_id(strategy, params.get("hypothesis_id"))
    member = {**member, "hypothesis_id": expected_hypothesis_id}
    raw = {"start_date": params.get("start") or params.get("start_date"),
           "end_date": params.get("end") or params.get("end_date")}
    for key in ("per_stock", "max_positions", "data_asof_ts", "pit_financials",
                "adjusted_prices", "asof_mktcap", "pit_universe",
                "execution_contract", "survivorship_contract", "run_id",
                "run_name", "use_event_bonus", "use_material_backlog_bonus",
                "use_market_filter", "use_contract_bonus", "use_segment_bonus",
                "fast_crash_gate", "fast_crash_drop", "fast_crash_days",
                "trail_stop_gate", "trail_stop_pct", "trail_min_profit",
                "vol_scale_gate", "vol_scale_lookback", "vol_scale_threshold",
                "vol_scale_factor", "vol_scale_smooth", "dynamic_score_gate",
                "dynamic_score_boost", "dynamic_stop_gate", "dynamic_stop_widen",
                "conviction_sizing_gate", "conviction_sizing_low",
                "conviction_sizing_high", "value_trap_gate", "value_trap_min_tvol_억",
                "value_trap_max_concentration", "value_trap_extreme_concentration",
                "selection_order", "exit_mode"):
        if params.get(key) is not None:
            raw[key] = params[key]
    raw["run_id"] = replay_run_id
    raw["run_name"] = f"replay_{replay_run_id}"
    contract = {key: params[key] for key in BTFIX_FLAGS if key in params}
    contract["run_set_id"] = params.get("run_set_id", RUN_SET)
    contract["run_set_member"] = member
    raw_literal = repr(raw)
    contract_literal = repr(contract)
    return (
        "import inspect, backtest as bt\n"
        f"fn = bt.{fn_name}\n"
        f"raw = {raw_literal}\n"
        f"contract = {contract_literal}\n"
        "target = next((cell.cell_contents for cell in (fn.__closure__ or ())\n"
        "                if callable(cell.cell_contents) and\n"
        "                'start_date' in inspect.signature(cell.cell_contents).parameters), fn)\n"
        "accepted = set(inspect.signature(target).parameters)\n"
        "engine_kwargs = {k: v for k, v in raw.items() if k in accepted and v is not None and k not in contract}\n"
        "run_id = fn(**engine_kwargs, **contract)\n"
        "print('run_id=' + str(run_id))\n"
    )


def _e2e_test():
    """Run one tiny file-sink cell through each shared engine function."""
    old = load_old_runner()
    tmp = os.environ.get("TMPDIR")
    if not tmp:
        raise SystemExit("TMPDIR is required")
    sink = Path(tempfile.mkdtemp(prefix="btfix162_e2e_sink_", dir=tmp))
    wt_dir = Path(tempfile.mkdtemp(prefix="btfix162_e2e_", dir=tmp))
    try:
        subprocess.run(["git", "clone", "--no-local", "--quiet", str(ROOT), str(wt_dir)], check=True)
        for rel in BTWIRE_SOURCE_FILES:
            target = wt_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, target)
        env = os.environ.copy()
        env.update({"PYTHONPATH": f"{wt_dir}:{wt_dir/'runtime_pg_bootstrap'}",
                    "BT_FILE_SINK_DIR": str(sink), "BT_RUN_SET_ID": RUN_SET,
                    "BT_ALLOW_DIRTY_WORKTREE": "1"})
        cases = (("v1_value", "run_backtest_v1"), ("v5", "run_backtest_v5"),
                 ("vbr", "run_backtest_hidden_rev"),
                 ("contract_momentum", "run_backtest_contract_momentum"))
        for strategy, fn_name in cases:
            member = {"strategy": strategy, "period_label": "e2e",
                      "start_date": "1900-01-01", "end_date": "1900-01-02",
                      **identity_fields(strategy, {})}
            params = {"start": "1900-01-01", "end": "1900-01-02",
                      "per_stock": 1000000, "max_positions": 1,
                      "data_asof_ts": "1900-01-02T00:00:00+09:00",
                      **BTFIX_FLAGS, **identity_fields(strategy, {})}
            script = build_call_script(fn_name, params, "e2e_" + strategy, member)
            vpy = os.environ.get("BT_PYTHON") or str(ROOT / "venv/bin/python3")
            if not Path(vpy).is_file():
                vpy = sys.executable
            ok, output = old._run_replay_in_worktree(wt_dir, script, vpy, timeout=120, env=env)
            if not ok:
                raise SystemExit(f"e2e failed for {strategy}: {(output or '')[-1000:]}")
        print(f"E2E OK: {len(cases)}/{len(cases)} shared engine functions; sink={sink}")
    finally:
        shutil.rmtree(wt_dir, ignore_errors=True)
        shutil.rmtree(sink, ignore_errors=True)

def write_json(p, v):
    Path(p).write_text(json.dumps(v, ensure_ascii=False, indent=2, sort_keys=True, default=str) + "\n")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--timeout", type=int, default=1200)
    ap.add_argument("--e2e-test", action="store_true")
    args = ap.parse_args()
    if args.e2e_test:
        _e2e_test()
        return
    OUT.mkdir(parents=True, exist_ok=True)
    sink = OUT / "file_sink"; sink.mkdir(exist_ok=True)
    state_path = OUT / "resume_state.json"
    plan = json.loads(PLAN.read_text())
    cells = [{"strategy": m["strategy"], "period": m["period_label"], "start": m["start_date"], "end": m["end_date"], "selected_run_id": m["selected_run_id"]} for m in plan["members"] if m["strategy"] in RERUN_SHARED_RUNNABLE]
    config_path = OUT / "run_set_config.json"
    if not config_path.exists():
        config = {
            "run_set_id": RUN_SET,
            "defaults": {**BTFIX_FLAGS},
            "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
            "source_files": BTWIRE_SOURCE_FILES,
            "rule_files": ["btfix_p1_7.py", "btfix_p1_7_decision_rule.json", "btfix_p1_8.py"],
            "provenance_fields": list(IDENTITY_FIELDS),
            "members": cells,
            "scope": "RERUN-162 Policy 6A; no registry linkage",
        }
        write_json(config_path, config)
    config_hash = sha256_file(config_path)
    rule_hashes = {x: sha256_file(ROOT / x) for x in ("btfix_p1_7.py", "btfix_p1_7_decision_rule.json", "btfix_p1_8.py")}
    manifest_hash = sha256_json({"run_set_id": RUN_SET, "config_sha256": config_hash, "rule_files": rule_hashes, "flags": json.loads(config_path.read_text())["defaults"]})
    state = json.loads(state_path.read_text()) if state_path.exists() else {"run_set_id": RUN_SET, "manifest_hash": manifest_hash, "started_at": now_kst(), "cells": {}}
    if state.get("manifest_hash") != manifest_hash:
        raise SystemExit("resume manifest hash mismatch; refusing to mix run-sets")
    config_ref = str(config_path.relative_to(ROOT)) if config_path.is_relative_to(ROOT) else str(config_path)
    write_json(OUT / "run_set_manifest.json", {"run_set_id": RUN_SET, "manifest_hash": manifest_hash, "code_head": json.loads(config_path.read_text())["source_commit"], "config": {"path": config_ref, "sha256": config_hash}, "rule_files": rule_hashes, "flags": json.loads(config_path.read_text())["defaults"], "provenance_fields": list(IDENTITY_FIELDS), "cells": len(cells), "file_sink_only": True, "no_registry_linkage": True, "created_at": state.get("started_at", now_kst())})
    write_json(state_path, state)

    old = load_old_runner()
    sys.path.insert(0, str(ROOT))
    from db_compat import connect_primary_db
    from btfix_engine_boundary import classification
    conn = connect_primary_db(readonly=True)
    rows = {}
    for c in cells:
        row = conn.execute("SELECT parameter_json FROM backtest_run_specs WHERE run_id=%s", (c["selected_run_id"],)).fetchone()
        rows[c["selected_run_id"]] = json.loads(row[0]) if row and row[0] else None
    conn.close()
    # Disposable checkout only: production sources are not edited.
    tmp = os.environ.get("TMPDIR")
    if not tmp: raise SystemExit("TMPDIR is required")
    wt_dir = Path(tempfile.mkdtemp(prefix="btfix162_", dir=tmp))
    subprocess.run(["git", "clone", "--no-local", "--quiet", str(ROOT), str(wt_dir)], check=True)
    # A clone contains HEAD only.  Sync every declared BT-WIRE source so the
    # rerun is reproducible from a clean patch-applied checkout, including the
    # boundary module which is intentionally not imported from the live tree.
    for rel in BTWIRE_SOURCE_FILES:
        source = ROOT / rel
        if not source.is_file():
            raise SystemExit(f"BT-WIRE source file missing: {rel}")
        target = wt_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    # The source checkout already carries the centralized allow-list.  Do not
    # rewrite source literals in the disposable worktree: that used to create
    # a second, drift-prone run-set gate.
    env = os.environ.copy(); env["PYTHONPATH"] = f"{wt_dir}:{wt_dir/'runtime_pg_bootstrap'}:{env.get('PYTHONPATH','')}".rstrip(":")
    env["BT_FILE_SINK_DIR"] = str(sink); env["BT_RUN_SET_CONFIG_PATH"] = str(config_path); env["BT_RUN_SET_ID"] = RUN_SET; env["BT_ALLOW_DIRTY_WORKTREE"] = "1"; env["BT_RULE_FILES_JSON"] = json.dumps(list(rule_hashes))
    vpy = os.environ.get("BT_PYTHON") or str(ROOT / "venv/bin/python3")
    if not Path(vpy).is_file():
        vpy = sys.executable
    stopped = False
    started = time.time()
    try:
        for i, c in enumerate(cells, 1):
            key = f"{c['strategy']}|{c['period']}"
            prev = state["cells"].get(key)
            if prev and prev.get("status") == "ok" and prev.get("manifest_hash") == manifest_hash: continue
            if in_stop_window():
                stopped = True; state["stopped_at"] = now_kst(); state["stop_reason"] = "peak_window_15:20-19:30_KST"; write_json(state_path, state); break
            ok_disk, free = disk_ok()
            if not ok_disk:
                stopped = True; state["stopped_at"] = now_kst(); state["stop_reason"] = f"disk_free_gb={free:.2f}<5"; write_json(state_path, state); break
            cls = classification(c["strategy"])
            if cls["kind"] == "direct_path":
                state["cells"][key] = {
                    **c, "status": "not_runnable",
                    "classification": cls["kind"],
                    "reason": "bypasses_btfix_contract:" + cls["evidence"],
                    "manifest_hash": manifest_hash, "at": now_kst(),
                }
                write_json(state_path, state); continue
            if c["strategy"] in BLOCKED:
                state["cells"][key] = {**c, "status": "not_runnable", "classification": cls["kind"], "reason": BLOCKED[c["strategy"]], "manifest_hash": manifest_hash, "at": now_kst()}
                write_json(state_path, state); continue
            params = rows.get(c["selected_run_id"])
            if not params:
                state["cells"][key] = {**c, "status": "not_runnable", "reason": "selected_run_spec_missing", "manifest_hash": manifest_hash, "at": now_kst()}; write_json(state_path, state); continue
            params = dict(params)
            identity = identity_fields(c["strategy"], params)
            c = {**c, **identity}
            params.update({"run_set_id": RUN_SET, "run_set_member": c, **BTFIX_FLAGS, **identity})
            rid = "rp_" + c["selected_run_id"]
            script = build_call_script(old.STRATEGY_FN[c["strategy"]], params, rid, c)
            print(f"[{i}/{len(cells)}] {c['strategy']} {c['period']}", flush=True)
            ok, output = old._run_replay_in_worktree(wt_dir, script, vpy, timeout=args.timeout, env=env)
            status = "ok" if ok else "error"
            state["cells"][key] = {**c, "status": status, "manifest_hash": manifest_hash, "at": now_kst(), "error_tail": (output or "")[-2000:]}
            write_json(state_path, state)
    finally:
        shutil.rmtree(wt_dir, ignore_errors=True)
    results = list(state["cells"].values())
    write_json(OUT / "results.json", {"run_set_id": RUN_SET, "manifest_hash": manifest_hash, "cells": results, "stopped": stopped, "runtime_seconds": round(time.time()-started, 1)})
    counts = {}; [counts.__setitem__(x["status"], counts.get(x["status"], 0)+1) for x in results]
    (OUT / "summary.md").write_text("# RERUN-162 BT-FIX\n\n" + f"run_set={RUN_SET}; cells={len(results)}/{len(cells)}; stopped={str(stopped).lower()}\n\n" + "Counts: " + json.dumps(counts, sort_keys=True) + "\n\nResume: `PYTHONPATH=runtime_pg_bootstrap:. venv/bin/python3 scripts/ops/rerun_btfix_20261116.py --resume`\n")
    print(f"DONE: {counts.get('ok',0)}/{len(cells)} ok, stopped={'yes' if stopped else 'no'}, resume=PYTHONPATH=runtime_pg_bootstrap:. venv/bin/python3 scripts/ops/rerun_btfix_20261116.py --resume")

if __name__ == "__main__": main()
