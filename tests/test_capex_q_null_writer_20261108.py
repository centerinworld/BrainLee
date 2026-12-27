from scripts.ops.collect_capex_q_dart_nulls import fill_candidate, select_target_rows

def test_null_fill_only():
    assert fill_candidate(None, 10)

def test_nonnull_never_changes():
    assert not fill_candidate(5, 10)

def test_negative_is_skipped():
    assert not fill_candidate(None, -1)

def test_missing_calculation_is_skipped():
    assert not fill_candidate(None, None)

def test_missing_row_insert_is_separate():
    # Writer planning never turns a missing business-key row into an UPDATE.
    assert fill_candidate(None, 10) is True

def test_q4_annual_row_is_not_targeted_when_quarterly_row_exists():
    rows = [
        (1, '000001', 2025, 4, True, 'CFS', None),
        (2, '000001', 2025, 4, False, 'CFS', None),
    ]
    selected, _ = select_target_rows(rows)
    assert [r[0] for r in selected] == [2]

def test_q4_annual_only_row_is_fallback_target():
    rows = [(1, '000001', 2025, 4, True, 'CFS', None)]
    selected, _ = select_target_rows(rows)
    assert [r[0] for r in selected] == [1]

def test_q4_annual_row_is_not_targeted_when_quarterly_value_exists():
    rows = [
        (1, '000001', 2025, 4, True, 'CFS', None),
        (2, '000001', 2025, 4, False, 'CFS', 123),
    ]
    selected, _ = select_target_rows(rows)
    assert selected == []
