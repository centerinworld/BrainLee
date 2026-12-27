import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; ART=ROOT/'research_outputs/sessionC_kpi_vs_screen_rows_20261107.json'
def test_three_requested_samples_present():
 x=json.loads(ART.read_text()); keys={tuple(s['key']) for s in x['sample_results']}; assert ('008700',2025,4,'CFS','financial_data') in keys; assert ('008700',2025,4,'OFS','cash_flow_data') in keys; assert ('021820',2016,None,'CFS','financial_data') in keys
def test_known_selection_conflicts_fixed():
 x=json.loads(ART.read_text()); a=next(s for s in x['sample_results'] if s['key']==['008700',2025,4,'CFS','financial_data']); assert a['kpi_id']==119223 and a['screen_id']==40568
def test_read_only_and_mismatch_counts():
 x=json.loads(ART.read_text()); assert x['read_only'] and x['db_writes']==0; assert sum(x['mismatch_counts'].values())>0
