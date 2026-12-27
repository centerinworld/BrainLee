import json
from pathlib import Path
P=Path(__file__).resolve().parents[1]/'research_outputs/sessionC_c45e_structured47_v2_20261107.json'
def test_c67_only_three_rows_and_ids():
    x=json.loads(P.read_text()); assert len(x['candidates'])==3 and all(r['row_id'] is not None for r in x['candidates'])
def test_c67_018290_dates_and_read_only():
    x=json.loads(P.read_text()); assert x['read_only'] and x['db_writes']==0
    z=next(r for r in x['event_checks'] if r['stock_code']=='018290'); assert z['price_before'] and z['price_after'] and 'suspension_dates' in z
