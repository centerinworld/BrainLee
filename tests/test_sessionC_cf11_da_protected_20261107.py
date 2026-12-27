import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "research_outputs/sessionC_cf11_da_protected_20261107.json"


def test_cf_residual_and_da_protected_audit_is_read_only():
    p = json.loads(OUT.read_text())
    assert p["read_only"] is True
    assert p["db_writes"] == 0
    assert p["cf_actual_residual"] == 39
    assert len(p["da_protected_sample_20"]) == 20
    assert p["candidate_count"] == 0
