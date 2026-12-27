from scripts.review.check_fix_retention_20261030 import parse_value, row_target, changed_classification

def test_parse_new_value():
    assert parse_value('new=123.5') == 123.5
    assert parse_value('new=None') is None

def test_row_target_requires_id():
    assert row_target(('cash_flow_data','x/id=12','new=1','src')) == 12
    assert row_target(('cash_flow_data','x','x/id=12','src')) is None
    assert row_target(('price_history','summary','{"planned": 1}','src')) is None

def test_changed_classification():
    assert changed_classification('legacy +fnguide_direct_da_q_20261030') == 'SUPERSEDED_BY_APPROVED'
    assert changed_classification('legacy_collector') == 'OVERWRITTEN'
