import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; ART=ROOT/'research_outputs/sessionC_kpi_vs_screen_rows_v2_20261107.json'
def test_true_business_key_counts_and_samples():
 x=json.loads(ART.read_text()); assert x['true_duplicate_groups']=={'financial_data':424,'cash_flow_data':9421}; assert len(x['sample_results'])==3
def test_statuses_not_unresolved_bucket():
 x=json.loads(ART.read_text()); assert all(':status_unresolved' not in k for k in x['mismatch_counts']); assert any(':residual' in k for k in x['mismatch_counts']) or any(':exception' in k for k in x['mismatch_counts'])
def test_screen_is_annual_bug_measurement():
 x=json.loads(ART.read_text()); assert x['screen_bug_summary']['distinct_on_key'].startswith('(year, report_type)'); assert x['screen_bug_summary']['quarter_selected_count']==10334; assert x['read_only'] and x['db_writes']==0
