import json
from pathlib import Path
from scripts.review.build_capex_extract52_v3_20261107 import capex
ROOT=Path(__file__).resolve().parents[1]
def test_annual_standard_account():
    assert capex([{'sj_div':'CF','account_id':'ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities','account_nm':'유형자산의 취득','thstrm_amount':'10'}])['value']==10
def test_component_extraction_excludes_non_ppe():
    r=capex([{'sj_div':'CF','account_id':'x','account_nm':'기계장치의 취득','thstrm_amount':'7'},{'sj_div':'CF','account_id':'y','account_nm':'무형자산의 취득','thstrm_amount':'99'}])
    assert r['value']==7
def test_artifact_is_complete_and_read_only():
    d=json.loads((ROOT/'research_outputs/sessionA_capex_extract52_v3_20261107.json').read_text())
    assert d['assertions']['sum_52'] and d['db_writes']==0
