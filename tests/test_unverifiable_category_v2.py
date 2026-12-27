import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts/review/register_unverifiable_cells_20261107.py"

def test_registration_defaults_to_dry_run(tmp_path):
    p = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)
    assert out["mode"] == "dry-run"
    assert out["db_writes"] == 0

def test_apply_requires_approval_ref():
    p = subprocess.run([sys.executable, str(SCRIPT), "--apply"], capture_output=True, text=True)
    assert p.returncode != 0
    assert "approval-ref" in p.stderr or "approval-ref" in p.stdout

def test_apply_is_fail_closed_even_with_ref():
    p = subprocess.run([sys.executable, str(SCRIPT), "--apply", "--approval-ref", "agent_consensus_test"], capture_output=True, text=True)
    assert p.returncode != 0
    assert "blocked" in p.stderr or "blocked" in p.stdout
