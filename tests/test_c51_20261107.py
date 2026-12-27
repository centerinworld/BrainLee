import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
ART=ROOT/'research_outputs/sessionC_cf39_official_20261107.json'

def test_official_key_set_and_partition():
    x=json.loads(ART.read_text())
    assert x['official_key_sha256'].startswith('a37141092bacaf90')
    assert x['official_cf_count']==39
    assert x['counts']['within_tolerance'] + x['counts']['over_tolerance']==39

def test_fx_policy_and_no_apply():
    x=json.loads(ART.read_text())
    assert x['read_only'] and x['db_writes']==0
    assert x['apply_cell_fixes_dry_run']['status']=='not_run'
    assert all(r['currency'] for r in x['rows'])

def test_da_protected_reference_is_present():
    x=json.loads(ART.read_text())['d_and_a_protected_452']
    assert x['direct_over_2m_count']==115
    assert x['cross_tab']['fnguide_direct']['over_2m']==115
