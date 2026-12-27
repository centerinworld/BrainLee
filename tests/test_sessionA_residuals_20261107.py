import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def test_isbs_residual_has_exact_fixed_scope_and_no_candidates():
    d=json.loads((ROOT/'research_outputs/sessionA_isbs_residual7_20261107.json').read_text())
    assert sum(d['counts'].values()) == 7
    assert d['counts']['정정 후보'] == 0
    assert all(r['reason_code'] in {'FX_BASIS','EXPECTED_NONE'} for r in d['rows'])

def test_cf_residual_has_five_cells_and_production_rate_evidence():
    d=json.loads((ROOT/'research_outputs/sessionA_cf_residual5_20261107.json').read_text())
    assert len(d['cases']) == 5
    assert all(r['rates']['source'].startswith('fin_truth.') for r in d['cases'])
    assert d['counts']['FX_UNEXPLAINED'] == 5

def test_residual12_is_new_combined_read_only_artifact():
    d=json.loads((ROOT/'research_outputs/sessionA_residual12_v3_20261107.json').read_text())
    assert d['read_only'] is True and d['db_writes'] == 0
    assert len(d['isbs']['rows']) == 7 and len(d['cf']['cases']) == 5

def test_da_marker_only_enrichment_is_fail_closed():
    d=json.loads((ROOT/'research_outputs/sessionA_da_protected452_trace_v3_20261107.json').read_text())
    e=d['marker_only_enrichment']
    assert e['marker_only_cells_proven_by_group_log_or_backup'] == 0
    assert e['marker_only_cells_unresolved'] == 305

def test_residual12_handoff_partition_is_exclusive():
    d=json.loads((ROOT/'research_outputs/sessionA_residual12_handoff_20261107.json').read_text())
    assert d['counts'] == {'d1_exception_candidate':5,'FX_BASIS':4,'FX_UNEXPLAINED':3,'total':12}
    assert d['db_writes'] == 0

def test_residual12_v2_exception_evidence_is_complete_and_new():
    d=json.loads((ROOT/'research_outputs/sessionA_residual12_handoff_v2_20261107.json').read_text())
    x=d['registration_dry_run']
    assert x['planned_rows'].__len__() == 5
    assert x['new_key_assert']['overlap_existing'] == 0
    assert d['assertions']['rcept_no_null'] == 0
    assert d['assertions']['account_id_null'] == 0
    assert x['rollback'] is True and x['applied'] is False
