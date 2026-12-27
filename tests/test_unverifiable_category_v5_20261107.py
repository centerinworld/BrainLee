import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def test_v5_is_read_only_and_evidence_bearing():
    d=json.loads((ROOT/'research_outputs/unverifiable_category_v5_20261107.json').read_text())
    assert d['read_only'] and d['db_writes']==0 and d['assertions']['evidence_null_count']==0
    assert all(r['approved_basis']=='사용자 결정 2026-11-07 (나)' for r in d['registration_targets'])
def test_kpi_change_is_proposal_only():
    d=json.loads((ROOT/'research_outputs/unverifiable_category_v5_20261107.json').read_text())
    assert d['kpi_change_proposal']['production_change_applied'] is False
