import json
from pathlib import Path
def test_parent_d6_recalculation_partition():
 d=json.loads((Path(__file__).parents[1]/'research_outputs/sessionA_isbs_residual7_v4_20261107.json').read_text())
 assert len(d['rows'])==5 and sum(d['classification_counts'].values())==5
 assert d['db_writes']==0
 q4=[x for x in d['rows'] if x['key']==['900250',2025,4,'CFS','net_income']][0]
 assert q4['raw_policy_amount']==-64995619
 assert q4['cis_crosscheck']['identity']=='-9,105,398 = -13,313,254 + 4,207,856'
 assert q4['rcept_nos']
