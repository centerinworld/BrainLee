import json
from pathlib import Path
P=Path(__file__).resolve().parents[1]/'research_outputs/sessionC_capex_d1_exception_v2_20261107.json'
def test_c74_intersection_partition():
    x=json.loads(P.read_text()); c=x['comparison']; assert c['intersection']==14; assert c['c_only']==1; assert c['b_only']==3
def test_c74_no_apply_and_hash():
    x=json.loads(P.read_text()); assert x['read_only'] and x['db_writes']==0; assert len(x['exception_hash'])==64; assert len(x['registration_input']['cells'])==14
