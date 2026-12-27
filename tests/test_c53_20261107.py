import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ART=ROOT/'research_outputs/sessionC_cf39_candidates_v3_20261107.json'
def test_dart_policy_partition():
    x=json.loads(ART.read_text()); assert sum(x['counts'].values())==11; assert x['counts']=={'dart_policy_differs_from_fnguide':4,'raw_missing':3,'scope_pending':4}
def test_raw_evidence_and_no_fnguide_writer():
    x=json.loads(ART.read_text()); assert all(r['rcept_no'] or r['classification'] in ('raw_missing','scope_pending') for r in x['rows']); assert all(r['policy_formula'].startswith('Q1=YTD') for r in x['rows'])
def test_no_candidates_no_db_write():
    x=json.loads(ART.read_text()); assert x['candidates']==[]; assert x['read_only'] and x['db_writes']==0
