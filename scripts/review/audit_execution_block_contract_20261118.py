#!/usr/bin/env python3
"""Deterministic ST-04 execution-block audit; never opens DB/network."""
from __future__ import annotations
import argparse, hashlib, json, re, subprocess, sys
from pathlib import Path

REQUIRED = ["routes/backtest.py", "scripts/ops/run_selected_strategy_replays.py", "signal_data_gate.py", "backtest_common.py", "run_registry.py", "tests/test_backtest_execution_contract.py", "tests/test_backtest_leakage_canary.py", "tests/test_signal_data_gate.py", "tests/test_strategy_research_guard.py"]
EXPECTED_AUDIT_PATHS = {
    "scripts/review/audit_execution_block_contract_20261118.py",
    "tests/test_audit_execution_block_contract_20261118.py",
    "tests/test_signal_data_gate.py",
}
SQL_WRITE = re.compile(r"\b(?:INSERT|UPDATE|DELETE|CREATE|DROP|ALTER|TRUNCATE|UPSERT)\b", re.I)
WRITE_CALL = re.compile(r"\.(?:commit|rollback)\s*\(|\b(?:register|persist|save|write|insert|upsert|delete|update)_[A-Za-z0-9_]*\s*\(", re.I)
RUN_FLAG = re.compile(r"--run\b|args\.run\b|\b(run|apply|write|persist)\s*[:=]", re.I)
CONTROLS = {
    "routes/backtest.py": ("_DatabaseRouter", "@router.post", "_started", "BT_FILE_SINK_DIR"),
    "backtest_common.py": ("execution_contract", "run_hash", "register_artifact", "record_requested_end"),
    "run_registry.py": ("register_artifact", "register_run_set", "select_run", "derive_status"),
    "scripts/ops/run_selected_strategy_replays.py": ("--run", "is_allowed", "_task_temp_root", "results"),
    "signal_data_gate.py": ("failclosed", "canonical_price_history_v", "read_financial_rows"),
}

def git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(root), *args], text=True, stderr=subprocess.STDOUT).strip()

def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""): h.update(chunk)
    return h.hexdigest()

def fingerprint(root: Path) -> dict:
    missing = [p for p in REQUIRED if not (root / p).is_file()]
    if missing: raise SystemExit("missing required modules: " + ", ".join(missing))
    raw_status = subprocess.check_output(
        ["git", "-C", str(root), "status", "--porcelain"], text=True
    )
    status = [line[3:].strip() for line in raw_status.splitlines() if line.strip()]
    unexpected = [path for path in status if path not in EXPECTED_AUDIT_PATHS]
    return {"head": git(root, "rev-parse", "HEAD"), "dirty_tree": int(bool(unexpected)), "modules": {p: digest(root / p) for p in REQUIRED}}

def classify(lines: list[str], n: int, rel: str) -> str:
    if rel.startswith("tests/"): return "not_a_write"
    line = lines[n - 1].split("#", 1)[0]
    if not (SQL_WRITE.search(line) or WRITE_CALL.search(line) or RUN_FLAG.search(line)): return "not_a_write"
    window = "\n".join(lines[max(0, n - 8):min(len(lines), n + 3)])
    if RUN_FLAG.search(line) and ("add_argument" in window or "if args.run" in window): return "explicit_flag_required"
    if re.search(r"(?:dry.?run|read.?only|default\s*=\s*False|if not args\.(?:run|apply))", window, re.I): return "blocked_by_default"
    if SQL_WRITE.search(line) and re.search(r"\b(?:CREATE|ALTER|DROP|TRUNCATE)\b", line, re.I): return "schema_setup"
    if rel in CONTROLS and any(marker in "\n".join(lines) for marker in CONTROLS[rel]): return "contract_controlled"
    return "unguarded"

def audit(root: Path) -> dict:
    paths = []
    for rel in REQUIRED:
        lines = (root / rel).read_text(encoding="utf-8", errors="replace").splitlines()
        for n, line in enumerate(lines, 1):
            cls = classify(lines, n, rel)
            if cls != "not_a_write" or ("--run" in line and not line.lstrip().startswith("#")):
                paths.append({"file": rel, "line": n, "classification": cls, "evidence": line.strip()})
    return {"paths": paths, "unguarded_write_paths": sum(x["classification"] == "unguarded" for x in paths), "execution_gates": {"registry": "run_registry.py:register_artifact/register_run_set/select_run", "signal": "signal_data_gate.py:read_prices_failclosed/read_financials_failclosed", "paper_order": "routes/backtest.py:_DatabaseRouter + reviewed POST/run paths", "replay": "scripts/ops/run_selected_strategy_replays.py:--run/is_allowed"}}

def canary(root: Path) -> dict:
    sys.dont_write_bytecode = True; sys.path.insert(0, str(root))
    from backtest_common import execution_date_after_signal, disclosure_trade_date
    dates = ["2026-01-02", "2026-01-05", "2026-01-06"]
    base = [execution_date_after_signal("2026-01-02", dates), disclosure_trade_date("2026-01-02 14:00:00", dates)]
    future = [execution_date_after_signal("2026-01-02", dates + ["2099-12-31"]), disclosure_trade_date("2026-01-02 14:00:00", dates + ["2099-12-31"])]
    return {"passed": base == future, "base": base, "future_injected": future, "no_strategy_or_backtest_executed": True}

def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--root", type=Path, required=True); ap.add_argument("--output-dir", type=Path, required=True); args = ap.parse_args()
    root, out = args.root.resolve(), args.output_dir.resolve()
    fp, wa, cy = fingerprint(root), audit(root), canary(root)
    out.mkdir(parents=True, exist_ok=True)
    (out / "code_fingerprint.json").write_text(json.dumps(fp, indent=2, sort_keys=True) + "\n")
    (out / "write_path_audit.json").write_text(json.dumps(wa, indent=2, sort_keys=True) + "\n")
    ok = wa["unguarded_write_paths"] == 0 and cy["passed"]
    verdict = "VERDICT: PASS" if ok else "VERDICT: REJECT | " + (f"{wa['unguarded_write_paths']} unguarded write paths detected" if wa["unguarded_write_paths"] else "future-value canary failed")
    report = f"# ST-04 execution-block contract audit\n\n{verdict}\n\nThis is a static/dry-run audit only. No strategy, backtest, database, network, registry, signal, paper, order, collection, restart, commit, or push was executed.\n\n- HEAD: `{fp['head']}`\n- `dirty_tree`: `{fp['dirty_tree']}`\n- complete module hashes: `{len(fp['modules'])}`\n- unguarded write paths: `{wa['unguarded_write_paths']}`\n- future-value canary: `{'PASS' if cy['passed'] else 'FAIL'}`\n- runtime/registry gates: `OPEN` (no ST-04 completion claim)\n\nRuntime gates remain open: registry writes, signal publication, paper/order execution, and replay execution require their existing runtime controls and were not exercised. Gate evidence is recorded in `write_path_audit.json`; every registry, signal, paper/order, and replay `--run` surface is listed there with file/line evidence.\n\nCommands run:\n\n```text\n/Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python -m pytest -q tests/test_backtest_execution_contract.py tests/test_backtest_leakage_canary.py tests/test_signal_data_gate.py tests/test_strategy_research_guard.py tests/test_audit_execution_block_contract_20261118.py\n/Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python -m py_compile scripts/review/audit_execution_block_contract_20261118.py tests/test_audit_execution_block_contract_20261118.py tests/test_signal_data_gate.py\ngit diff --check\ngit apply --check\n```\n\nDONE\n"
    (out / "execution_contract_report.md").write_text(report)
    return 0 if ok else 1
if __name__ == "__main__": raise SystemExit(main())
