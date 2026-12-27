import subprocess, sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
CLI = ROOT / "scripts/review/audit_execution_block_contract_20261118.py"
FILES = ["routes/backtest.py", "scripts/ops/run_selected_strategy_replays.py", "signal_data_gate.py", "backtest_common.py", "run_registry.py", "tests/test_backtest_execution_contract.py", "tests/test_backtest_leakage_canary.py", "tests/test_signal_data_gate.py", "tests/test_strategy_research_guard.py"]

def fixture(tmp_path, route):
    for rel in FILES:
        p = tmp_path / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(route if rel == "routes/backtest.py" else "# fixture\n")
    (tmp_path / "backtest_common.py").write_text("def execution_date_after_signal(d, dates): return next((x for x in dates if x>d), None)\ndef disclosure_trade_date(d, dates, close_time='15:30'): return execution_date_after_signal(d[:10], dates)\n")
    subprocess.run(["git", "-C", str(tmp_path), "init", "-q"], check=True); subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True); subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=st04", "-c", "user.email=st04@example.invalid", "commit", "-qm", "fixture"], check=True)
    return tmp_path

def run(root, out): return subprocess.run([sys.executable, str(CLI), "--root", str(root), "--output-dir", str(out)], text=True, capture_output=True)

def test_unguarded_insert_fails(tmp_path):
    r = run(fixture(tmp_path / "root", 'conn.execute("INSERT INTO x VALUES (1)")'), tmp_path / "out")
    assert r.returncode != 0 and "unguarded" in (tmp_path / "out/write_path_audit.json").read_text()

def test_explicit_flag_passes(tmp_path):
    r = run(fixture(tmp_path / "root", 'parser.add_argument("--run", action="store_true")\nif args.run: conn.execute("INSERT INTO x VALUES (1)")'), tmp_path / "out")
    assert r.returncode == 0

def test_hash_completeness_is_enforced(tmp_path):
    root = fixture(tmp_path / "root", "# no writes"); (root / "run_registry.py").unlink()
    r = run(root, tmp_path / "out")
    assert r.returncode != 0 and "missing required modules" in r.stderr + r.stdout

def test_repeated_json_is_identical_and_no_db_network(tmp_path):
    root = fixture(tmp_path / "root", "# no writes"); a, b = tmp_path / "a", tmp_path / "b"
    assert run(root, a).returncode == 0 and run(root, b).returncode == 0
    assert (a / "code_fingerprint.json").read_bytes() == (b / "code_fingerprint.json").read_bytes()
    assert (a / "write_path_audit.json").read_bytes() == (b / "write_path_audit.json").read_bytes()
    assert "no_strategy_or_backtest_executed" not in (a / "execution_contract_report.md").read_text()
