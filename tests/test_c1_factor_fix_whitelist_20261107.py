from scripts.review.apply_cell_fixes import TABLES
def test_factor_field_is_whitelisted():
    assert 'backward_price_factor' in TABLES['corporate_action_events']
