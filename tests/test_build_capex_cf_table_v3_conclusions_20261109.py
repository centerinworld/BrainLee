from scripts.review.build_capex_cf_table_v3_conclusions_20261109 import build

def test_conclusions_call_builder_and_hold_unknown_scope():
    out=build(); assert out['rows']; assert out['db_writes']==0
    assert all(r['conclusion']=='보류' for r in out['rows'])

def test_metadata_and_sum_check_rule_are_present():
    out=build(); assert out['table_metadata_included']
    assert 'exclude_sum_check_tables' in out['rules']
    assert any(x[0]=='089600_2026_1_OFS' and x[2]==279872000 for x in out['known_checks'])
