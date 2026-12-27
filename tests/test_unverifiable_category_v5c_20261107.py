import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def test_v5c_uses_sessionD_v2_and_reconciles_isbs():
    d=json.loads((ROOT/'research_outputs/unverifiable_category_v5c_20261107.json').read_text())
    assert d['baseline']['rows']==381 and d['isbs_reconciliation']['fx_basis']==4 and d['isbs_reconciliation']['raw_missing']==3
def test_v5c_is_read_only_and_evidence_complete():
    d=json.loads((ROOT/'research_outputs/unverifiable_category_v5c_20261107.json').read_text())
    assert d['db_writes']==0 and d['assertions']['evidence_null_count']==0
