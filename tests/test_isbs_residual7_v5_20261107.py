import json
from pathlib import Path
def test_numeric_methods_have_five_rows():
 d=json.loads((Path(__file__).parents[1]/'research_outputs/sessionA_isbs_residual7_v5_20261107.json').read_text())
 assert len(d['rows'])==5 and d['assertions']['db_writes']==0
 assert all('direct_3m_foreign_times_period_end' in x['methods'] for x in d['rows'])
 assert d['rows'][-1]['cis_parent_raw']==-10308141
