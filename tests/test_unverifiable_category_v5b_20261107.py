import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def test_v5b_is_read_only_and_excludes_da():
    d=json.loads((ROOT/'research_outputs/unverifiable_category_v5b_20261107.json').read_text())
    assert d['read_only'] and d['db_writes']==0 and d['independent_residual']['d_and_a_excluded']
    assert all(v==0 for v in d['classification_counts'].values())
def test_no_registration_without_evidence():
    d=json.loads((ROOT/'research_outputs/unverifiable_category_v5b_20261107.json').read_text())
    assert not d['fx_basis_targets'] and not d['account_not_disclosed_targets']
