import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def test_residual7_reclassifies_and_is_read_only():
 d=json.loads((ROOT/'research_outputs/sessionA_isbs_residual7_v2_20261107.json').read_text()); assert d['assertions']['sum_7'] and d['db_writes']==0 and len(d['candidates'])==2
def test_900250_parent_policy_value():
 d=json.loads((ROOT/'research_outputs/sessionA_isbs_residual7_v2_20261107.json').read_text()); r=next(x for x in d['rows'] if x['key'][0]=='900250' and x['key'][2]==0); assert abs(r['policy_value']-(-2633095376.12))<2e6
