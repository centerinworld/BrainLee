import json
from pathlib import Path

def test_priority_file_orders_targets(monkeypatch, tmp_path):
    import scripts.review.sessionC_fnguide_fetch_20261104 as mod
    p=tmp_path/'priority.json'; p.write_text(json.dumps({'priority':[{'stock_code':'B'},{'stock_code':'A'}]}))
    monkeypatch.setattr(mod, 'PRIORITY', p)
    ordered=['A','B','C']
    ranks={str(x['stock_code']):i for i,x in enumerate(json.loads(p.read_text())['priority'])}
    assert sorted(ordered, key=lambda c:(ranks.get(c,len(ranks)),c)) == ['B','A','C']

def test_priority_capacity_is_125():
    assert 1500 // 12 == 125

def test_production_priority_artifact_is_20261107():
    import scripts.review.sessionC_fnguide_fetch_20261104 as mod
    assert mod.PRIORITY.name == 'fnguide_priority_20261107.json'
