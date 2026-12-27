import json
from pathlib import Path
P=Path(__file__).resolve().parents[1]/'research_outputs/sessionC_c45e_held18_20261107.json'
def test_c71_held18_partition():
    x=json.loads(P.read_text()); assert x['held_count']==18 and sum(x['classification_counts'].values())==18 and not x['candidates']
def test_c71_read_only_and_c_wait():
    x=json.loads(P.read_text()); assert x['read_only'] and x['db_writes']==0 and x['c_an_status'].startswith('대기')
