import json
from pathlib import Path
from scripts.review.audit_capex_extract52_20261107 import enhanced_capex
ROOT=Path(__file__).resolve().parents[1]
def test_capex_extract52_is_complete_and_read_only():
    d=json.loads((ROOT/'research_outputs/sessionA_capex_extract52_v2_20261107.json').read_text())
    assert len(d['rows'])==52 and d['assertions']['d_zero']
    assert d['db_writes']==0 and d['assertions']['sum']
def test_capex_whitelist_excludes_non_ppe():
    d=json.loads((ROOT/'research_outputs/sessionA_capex_extract52_v2_20261107.json').read_text())
    assert all(not any(x in r['account_nm'].replace(' ','') for x in ('무형','투자부동산','사용권','금융','보증금','처분')) for r in d['missed_account_frequency'])
def test_standard_account_id_variant_is_selected():
    r=enhanced_capex([{'sj_div':'CF','account_id':'ifrs-full_PurchaseOfPropertyPlantAndEquipment','account_nm':'유형자산의 취득','thstrm_amount':'10'}])
    assert r and r['amount']==10
def test_component_name_matching_is_selected():
    r=enhanced_capex([{'sj_div':'CF','account_id':'-표준계정코드 미사용-','account_nm':'기계장치의 취득','thstrm_amount':'7'}])
    assert r and r['amount']==7
def test_non_ppe_rows_are_excluded():
    r=enhanced_capex([{'sj_div':'CF','account_id':'x','account_nm':'무형자산의 취득','thstrm_amount':'99'}, {'sj_div':'CF','account_id':'y','account_nm':'유형자산의 처분','thstrm_amount':'99'}])
    assert r is None
def test_existing_artifact_is_read_only_and_stable():
    d=json.loads((ROOT/'research_outputs/sessionA_capex_extract52_20261107.json').read_text())
    assert d['db_writes']==0 and d['regression']['d_confirmed_to_degraded']==0
