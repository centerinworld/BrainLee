import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "research_outputs/c1_factor_fix_candidates_v3c_20261107.json"


def test_c45c_is_read_only_and_fail_closed_when_reports_unavailable():
    payload = json.loads(OUT.read_text())
    assert payload["read_only"] is True
    assert payload["db_writes"] == 0
    assert payload["candidate_count"] == 0
    assert payload["input_rows"] == 417
    assert payload["hold_count"] == 417
    assert payload["apply_cell_fixes_dry_run"]["status"] == "not_run"
