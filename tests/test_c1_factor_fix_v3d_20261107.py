import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "research_outputs/c1_factor_fix_candidates_v3d_20261107.json"


def test_diagnostic_masks_keys_and_fails_closed():
    payload = json.loads(OUT.read_text())
    assert payload["read_only"] is True
    assert payload["db_writes"] == 0
    assert payload["candidate_count"] == 0
    assert payload["input_rows"] == 417
    assert len(payload["sample_responses"]) == 5
    assert payload["001260_2012_manual_response"]["params"]["crtfc_key"] == "***MASKED***"
    assert payload["execution_status"].startswith("stopped_after_first_network_error")
