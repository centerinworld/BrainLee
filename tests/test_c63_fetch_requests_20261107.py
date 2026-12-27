import json
from pathlib import Path
P=Path(__file__).resolve().parents[1]/'research_outputs/fetch_request_consolidated_20261107.json'
def test_c63_artifact_and_reverse_reference():
    x=json.loads(P.read_text()); assert x['read_only'] and x['db_writes']==0
    assert x['assertions']['unique_paths'] and x['assertions']['all_paths_are_fnltt']
    assert any((k['key'].get('stock_code') if isinstance(k['key'], dict) else k['key'][0])=='033790' for f in x['files'] for k in f['impacting_kpi_keys'])
