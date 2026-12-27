import json
from pathlib import Path
def test_fin_truth_average_rates_are_recorded():
 d=json.loads((Path(__file__).parents[1]/'research_outputs/sessionA_isbs_residual7_v6_20261107.json').read_text())
 assert len(d['rows'])==5 and d['assertions']['db_writes']==0
 assert d['rows'][3]['calculations']['alternative_cumulative_or_d6'] == 1335146928.9699278
