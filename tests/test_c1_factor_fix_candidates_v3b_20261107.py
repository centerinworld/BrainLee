import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "research_outputs/c1_factor_fix_candidates_v3b_20261107.json"


def test_limiter_block_is_fail_closed_and_read_only():
    payload = json.loads(OUT.read_text())
    assert payload["read_only"] is True
    assert payload["db_writes"] == 0
    assert payload["api_key_values_logged"] is False
    assert payload["candidate_count"] == 0
    assert payload["apply_cell_fixes_dry_run"]["status"] == "not_run"
    assert payload["api_limiter"]["rate_limited"] > 0
