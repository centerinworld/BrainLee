import json
from pathlib import Path
P=Path(__file__).resolve().parents[1]/'research_outputs/sessionC_c73_factor_candidates_20261107.json'
def test_six_ratio_candidates():
 x=json.loads(P.read_text()); assert x['summary']['count']==6; assert all(r['within_5pct'] and r['row_id'] is not None for r in x['candidates'])
def test_factor_direction():
 x=json.loads(P.read_text()); assert all(r['after']==r['share_ratio'] for r in x['candidates'])
