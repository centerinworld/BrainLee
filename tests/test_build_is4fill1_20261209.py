import csv
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).parents[1] / "scripts" / "review"))
from build_is4fill1_20261209 import cell_key, recent_owner_keys, shard

def test_recent_owner_keys_and_shards(tmp_path):
    plan = tmp_path / "plan"; d = plan / "X"; d.mkdir(parents=True)
    p = d / "owner_x.csv"
    with p.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["stock_code","year","quarter","is_annual","report_type","field"]); w.writeheader()
        w.writerow({"stock_code":"1","year":2025,"quarter":0,"is_annual":"true","report_type":"OFS","field":"gross_profit"})
    keys = recent_owner_keys(plan)
    assert ("000001", 2025, 0, True, "OFS", "gross_profit") in keys
    assert len(shard(list(range(4001)), 2000)) == 3
    assert [len(x) for x in shard(list(range(4001)), 2000)] == [2000, 2000, 1]

def test_cell_key_is_the_owner_business_grain():
    base = {"stock_code":"1", "year":2025, "quarter":0, "is_annual":"true", "report_type":"CFS", "field":"gross_profit"}
    assert cell_key(base) == cell_key({**base, "row_id": 2})
