from scripts.review.build_capex_q_dart_writer_20261107 import fill_candidate,is_fnguide_source

def test_q1_direct_nonnegative_null_fill():
    assert fill_candidate(None, 123.0)

def test_q3_difference_is_null_only():
    assert fill_candidate(None, 300.0)
    assert not fill_candidate(10.0, 300.0)

def test_q4_negative_is_held():
    assert not fill_candidate(None, -1.0)

def test_protected_row_is_skipped():
    assert not fill_candidate(None, 100.0, protected=True)

def test_fnguide_source_detection():
    assert is_fnguide_source('cashflow_fnguide')
    assert not is_fnguide_source('dart_capex_ppe')
