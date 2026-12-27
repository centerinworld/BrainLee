from scripts.review.sessionB_capex_extractor_calibration_v5_20261107 import normalize_capex

def test_capex_outflow_sign_normalization():
    assert normalize_capex('-123') == 123
    assert normalize_capex('123') == 123
    assert normalize_capex('0') == 0

def test_capex_normalization_precedes_difference():
    assert normalize_capex('-300') - normalize_capex('-100') == 200
