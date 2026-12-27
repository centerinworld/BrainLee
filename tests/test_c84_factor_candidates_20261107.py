import json
from pathlib import Path
P=Path(__file__).resolve().parents[1]/'research_outputs/sessionC_c84_factor_candidates_20261107.json'
def test_only_changed_and_within_five_percent():
 x=json.loads(P.read_text()); assert len(x['candidates'])==4; assert all(r['within_5pct_recomputed'] for r in x['candidates']); assert all(r['before']!=r['after'] for r in x['candidates'])
def test_direction():
 x=json.loads(P.read_text()); assert all(r['after']==r['share_ratio'] for r in x['candidates'])
