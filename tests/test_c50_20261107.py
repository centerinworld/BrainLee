import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
ART=ROOT/'research_outputs/sessionC_cf_missing_rows_20261107.json'
SCRIPT=ROOT/'scripts/review/build_c50_20261107.py'

def test_missing_row_audit_is_read_only_and_targets_are_present():
    x=json.loads(ART.read_text())
    assert x['read_only'] and x['db_writes']==0
    assert {r['stock_code'] for r in x['targets']} == {'008120','288180'}
    assert all(not r['cash_flow_rows'] for r in x['targets'])

def test_da_cross_tab_is_exhaustive_and_disjoint():
    x=json.loads(ART.read_text())['da_protected_cross_tab']
    assert x['protected_total']==452
    assert sum(x['counts'].values())==452
    assert x['marker_totals']=={'fnguide_direct':383,'restated_q':63,'q2_fix84':6}

def test_root_cause_and_dry_run_contract_are_recorded():
    x=json.loads(ART.read_text())
    assert x['operating_dry_run']['write_prohibited'] is True
    assert 'process_stock_year' in x['root_causes']['legacy_dart_recollect.py']
    assert 'update_cf_annual' in x['root_causes']['legacy_dart_recollect.py']
    assert 'CFS' in SCRIPT.read_text()
