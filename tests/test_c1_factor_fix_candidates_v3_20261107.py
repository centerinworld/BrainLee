import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/review/build_c1_factor_fix_candidates_v3_20261107.py"
OUT = ROOT / "research_outputs/c1_factor_fix_candidates_v3_20261107.json"


def test_missing_dart_key_holds_without_write(monkeypatch):
    monkeypatch.delenv("DART_API_KEY", raising=False)
    monkeypatch.delenv("DART_CERT_KEY", raising=False)
    result = subprocess.run([str(ROOT / "venv/bin/python"), str(SCRIPT)], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    payload = json.loads(OUT.read_text())
    assert payload["read_only"] is True
    assert payload["db_writes"] == 0
    assert payload["api_key_present"] is False
    assert payload["candidate_count"] == 0
    assert payload["apply_cell_fixes_dry_run"]["status"] == "not_run"
    assert payload["hold_count"] == len(payload["holds"])
