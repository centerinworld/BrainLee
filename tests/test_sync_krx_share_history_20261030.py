from scripts.review.sync_krx_share_history_20261030 import is_valid_share, needs_history_insert, needs_universe_update

def test_change_free_day_has_no_insert():
    assert not needs_history_insert((1,), ('005930','20261028',100))

def test_existing_key_is_skipped():
    assert not needs_history_insert((1,), ('005930','20261028',100))

def test_missing_key_is_inserted():
    assert needs_history_insert(None, ('005930','20261028',100))

def test_zero_and_null_are_ignored():
    assert not is_valid_share(0)
    assert not is_valid_share(None)

def test_preferred_stock_uses_its_own_code_value():
    assert needs_universe_update(100.0, 120.0)
    assert not needs_universe_update(100.0, 100.0)

def test_missing_universe_row_is_not_an_update_candidate():
    assert not needs_universe_update(None, 120.0)
