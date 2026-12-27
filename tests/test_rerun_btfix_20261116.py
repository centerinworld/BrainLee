"""End-to-end runner regression for the RERUN-162 shared-engine adapter."""
import os
import subprocess
import sys
from pathlib import Path


def test_runner_e2e_shared_engines_file_sink_tiny_window():
    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["TMPDIR"] = str(Path(env["TMPDIR"]).resolve())
    env["PYTHONPATH"] = os.pathsep.join([str(root), env.get("PYTHONPATH", "")]).rstrip(os.pathsep)
    result = subprocess.run(
        ["nice", "-n", "10", sys.executable,
         str(root / "scripts/ops/rerun_btfix_20261116.py"), "--e2e-test"],
        cwd=root, env=env, text=True, capture_output=True, timeout=420,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "E2E OK: 4/4 shared engine functions" in result.stdout
