from scripts.research.q3cmp9_external_checks import build
def test_fnguide_primary_distances_and_ready():
    got=build([{'before':90,'after':100,'fnguide':101}])[0]; assert got['fnguide_value']==101.0 and got['abs_fnguide_minus_after']==1.0 and got['abs_fnguide_minus_before']==11.0 and got['ready']
def test_missing_fnguide_not_ready():
    got=build([{'before':90,'after':100,'fnguide':None}])[0]; assert not got['ready'] and got['reason']=='fnguide_missing'
def test_before_closer_disputed():
    got=build([{'before':100,'after':130,'fnguide':101}])[0]; assert not got['ready'] and got['reason']=='fnguide_closer_to_before'
def test_outside_fnguide_rounding_not_ready():
    got=build([{'before':90,'after':100,'fnguide':200_000_001}])[0]; assert not got['ready'] and got['closer_to_after'] and not got['within_fnguide_rounding'] and got['reason']=='fnguide_outside_rounding'
def test_ready_filter_excludes_rejected_rows():
    rows=build([{'stock_code':'ok','before':90,'after':100,'fnguide':101},{'stock_code':'bad','before':90,'after':100,'fnguide':200_000_001}]); assert [r['stock_code'] for r in rows if r['ready']]==['ok']
