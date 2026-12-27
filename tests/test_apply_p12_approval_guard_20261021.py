import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/review/apply_p12_postgres_correction_plan_20261018.py"


def test_p12_rejects_placeholder_approval_before_db_connect():
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--apply", "--approval-ref", "<ref>"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert "placeholder values are not accepted" in result.stdout
