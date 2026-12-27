import json
from scripts.review.audit_capex_source_inconsistent_20261118 import audit_request

def req(fs='CFS',q=3): return {'key':{'stock_code':'000001','year':2025,'quarter':q,'report_type':fs,'field':'capex'},'report_code':'11014','period_basis':'Q3'}
def write_list(tmp_path,rows):
    p=tmp_path/'_list_q.json'; p.write_text(json.dumps(rows),encoding='utf-8'); return p
def test_correction_found_scope_unconfirmed(tmp_path):
    got=audit_request(req(),write_list(tmp_path,[{'report_nm':'[기재정정]분기보고서 (2025.09)','rcept_no':'r1','rcept_dt':'20251001'}]))
    assert got['classification']=='CORRECTION_FOUND' and got['scope_check']['available_in_list'] is False
    assert 'replacement_value' not in got and 'value' not in got
def test_correction_absent(tmp_path):
    assert audit_request(req('OFS'),write_list(tmp_path,[{'report_nm':'분기보고서 (2025.09)','rcept_no':'r1'}]))['classification']=='NO_CORRECTION_FOUND'
def test_missing_source(tmp_path): assert audit_request(req(),tmp_path/'missing.json')['classification']=='MISSING_SOURCE'

def test_cumulative_and_sign_inconsistency_is_evidence_only(tmp_path):
    request = req()
    request['inconsistency'] = {'raw_period_values': {'1': 100, '2': -40, '3': 60, '0': 70}, 'raw_paths': []}
    got = audit_request(request, write_list(tmp_path, [{'report_nm':'분기보고서 (2025.09)','rcept_no':'r1'}]))
    assert got['source_inconsistent'] is True
    assert got['subset_sum_inference'] is False
def test_period_mismatch_fail_closed(tmp_path):
    assert audit_request(req(),write_list(tmp_path,[{'report_nm':'[기재정정]분기보고서 (2025.06)','rcept_no':'r1'}]))['classification']=='MISSING_SOURCE'
def test_cfs_ofs_same_list_evidence(tmp_path):
    p=write_list(tmp_path,[{'report_nm':'[기재정정]분기보고서 (2025.09)','rcept_no':'r1'}])
    assert audit_request(req('CFS'),p)['classification']==audit_request(req('OFS'),p)['classification']

def test_scope_and_period_are_preserved(tmp_path):
    got = audit_request(req('OFS', 2), write_list(tmp_path, [{'report_nm':'반기보고서 (2025.06)','rcept_no':'r2'}]))
    assert got['period_scope']['report_type'] == 'OFS'
    assert got['period_scope']['quarter'] == 2

def test_no_correction_is_not_recalculation_ready_without_raw_sources(tmp_path):
    got = audit_request(req(), write_list(tmp_path, [{'report_nm':'분기보고서 (2025.09)','rcept_no':'r1'}]))
    assert got['classification'] == 'NO_CORRECTION_FOUND'
    assert got['recalculation_ready'] is False
    assert got['apply_performed'] is False and got['subset_sum_inference'] is False
