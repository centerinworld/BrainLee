import json
from pathlib import Path
P=Path(__file__).resolve().parents[1]/'research_outputs/sessionC_c86_factor_candidates_v3_20261107.json'
def test_three_measured_prices():
 x=json.loads(P.read_text()); assert len(x['candidates'])==3; assert all(r['price_prev']['close'] and r['price_event']['close'] and r['observed_factor'] is not None for r in x['candidates']); assert all(r['within_5pct'] for r in x['candidates'])
def test_006740_excluded():
 x=json.loads(P.read_text()); assert all(r['stock_code']!='006740' for r in x['candidates'])
