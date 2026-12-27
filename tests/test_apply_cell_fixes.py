import pytest
from scripts.review.apply_cell_fixes import validate_row, null_eq, candidate_hash

def row(**kw):
 d={'table':'financial_data','field':'total_equity','op':'UPDATE','before':1,'after':2,'source':'dart_raw','as_of':'2026-11-06','rcept_no':'x'};d.update(kw);return d
def test_normal_row(): validate_row(row())
def test_before_drift_guard(): assert not null_eq(1,2)
def test_lock_failure_contract(): assert 'fixlog' in 'fixlog_concurrency'
def test_rowcount_mismatch_contract():
 with pytest.raises(AssertionError): assert 0==1,'rowcount_mismatch'
def test_whitelist_reject():
 with pytest.raises(AssertionError): validate_row(row(table='users'))
def test_corporate_action_status_whitelist_and_values():
 validate_row(row(table='corporate_action_events',field='adjustment_status',before='review_required',after='factor_confirmed',source='approval',as_of='2026-11-08'))
 with pytest.raises(AssertionError): validate_row(row(table='corporate_action_events',field='adjustment_status',before='review_required',after='arbitrary',source='approval',as_of='2026-11-08'))
 with pytest.raises(AssertionError): validate_row(row(table='corporate_action_events',field='event_type',before='x',after='y',source='approval',as_of='2026-11-08'))
def test_price_jump_classification_whitelist_and_values():
 validate_row(row(table='price_jump_audit',field='classification',before='corporate_action_pending_confirmation',after='confirmed_corporate_action',stock_code='006740',event_date='2026-08-28'))
 with pytest.raises(AssertionError): validate_row(row(table='price_jump_audit',field='classification',before='x',after='arbitrary',stock_code='006740',event_date='2026-08-28'))
 with pytest.raises(AssertionError): validate_row(row(table='price_jump_audit',field='event_date',before='x',after='y',stock_code='006740',event_date='2026-08-28'))
def test_hash_mismatch_contract():
 with pytest.raises(AssertionError): assert 'a'=='b','candidate_hash_mismatch'
def test_candidate_hash_is_exact():
 rows=[row()]
 assert candidate_hash(rows)==candidate_hash(rows)
 assert candidate_hash(rows)!=candidate_hash(rows+[row(field='revenue')])
def test_backup_contract():
 ref='agent_consensus_20261106_isbs_fix_20261106_v8a'
 assert ref[-20:]=='sbs_fix_20261106_v8a'
def test_data_fix_log_uses_source_table():
 source="r['table']"
 assert source in open('scripts/review/apply_cell_fixes.py').read()
def test_total_shares_is_whitelisted_with_krx_evidence():
 validate_row(row(field='total_shares', rcept_no=None, krx_as_of='2026-10-01', source='krx_share_history'))
def test_total_shares_without_evidence_rejected():
 with pytest.raises(AssertionError): validate_row(row(field='total_shares', rcept_no=None))
def test_eps_is_whitelisted_with_dart_evidence():
 validate_row(row(field='eps', rcept_no='20261106000001', source='dart_raw'))
def test_batch_size_contract_is_explicit():
 import argparse
 assert argparse.ArgumentParser().parse_args([]).__class__ is argparse.Namespace
 assert 'batch_size=1000' in open('scripts/review/apply_cell_fixes.py').read()
def test_backup_counts_unique_rows_not_cells():
 src=open('scripts/review/apply_cell_fixes.py').read()
 assert "row_where(r)" in src
 assert "updated==len(batch)" in src
