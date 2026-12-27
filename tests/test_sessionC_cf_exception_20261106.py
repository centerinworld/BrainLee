import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def test_cf_exception_artifact_is_disjoint_and_corrected():
    p = ROOT / 'research_outputs' / 'sessionC_cf_exception_20261106.json'
    d = json.loads(p.read_text())
    assert sum(d['counts'].values()) == 107
    assert d['key_reconciliation']['current'] == 107
    assert d['key_reconciliation']['added'] == []
    assert d['key_reconciliation']['removed'] == []
    assert '0.913242%' in d['correction_note']

