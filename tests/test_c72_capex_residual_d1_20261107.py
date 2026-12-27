import json
from pathlib import Path
P=Path(__file__).resolve().parents[1]/'research_outputs/sessionC_capex_residual_d1_20261107.json'
def test_c72_partition():
    x=json.loads(P.read_text()); assert sum(x['classification_counts'].values())==x['evaluated_count']; assert x['input_capex_count']==190
def test_c72_read_only_helper():
    x=json.loads(P.read_text()); assert x['read_only'] and x['db_writes']==0 and x['assertions']['helper_used']
def test_c72_d1_registration_dry_run_matches_partition():
    x=json.loads(P.read_text()); d=x['d1_exception_dry_run']; assert d['mode']=='dry_run'; assert d['diff']['new']==x['classification_counts']['a_d1_only_diff']; assert d['diff']['changed_reason_code']==0
