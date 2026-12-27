import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; ART=ROOT/'research_outputs/sessionC_cf39_candidates_v4_20261107.json'
def test_q3m_recompute_partition():
 x=json.loads(ART.read_text()); assert sum(x['counts'].values())==7; assert x['counts']=={'raw_or_fg_mismatch':5,'scope_pending':2}
 r=next(r for r in x['rows'] if r['stock_code']=='900070'); assert r['previous_raw_cumulative']==4565815.0; assert r['policy_kind']=='q3m'; assert r['policy_value'] != 7418824261.2
def test_candidate_includes_cumulative_and_3m():
 x=json.loads(ART.read_text()); assert x['candidates']==[]; assert any(r['stock_code']=='900120' and r['classification']=='scope_pending' and r['fiscal_month']==6 for r in x['rows'])
def test_read_only_and_no_950170_candidate():
 x=json.loads(ART.read_text()); assert x['read_only'] and x['db_writes']==0; assert all(r['stock_code']!='950170' for r in x['candidates'])
