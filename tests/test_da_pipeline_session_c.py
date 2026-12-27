from da_pipeline import close_enough, dart_fallback_source, fnguide_source, q4_from_annual_q3, record_dart_crosscheck

def test_fnguide_row_is_never_dart_fallback():
    assert fnguide_source("fnguide_direct_da_20261030")
    assert dart_fallback_source("fnguide_direct_da_20261030") == "fnguide_direct_da_20261030"

def test_null_can_be_dart_fallback():
    assert dart_fallback_source(None) == "dart_fallback"

def test_ppe_estimate_removed_from_dart_source():
    source = open("collect_dart_cashflow_batch.py", encoding="utf-8").read()
    assert "PPE법" not in source
    assert "ppe_prev" not in source

def test_eok_is_not_precision_safe():
    assert not close_enough(100_000_000, 102_500_000)

def test_q4_is_annual_minus_q3_cumulative():
    assert q4_from_annual_q3(100_000_000, 75_000_000) == 25_000_000

def test_crosscheck_writer_is_append_only(tmp_path):
    record_dart_crosscheck("000001", 2025, 0, "depreciation", 100, 120, tmp_path)
    line = (tmp_path / "da_dart_crosscheck_20261029.jsonl").read_text()
    assert '"difference": -20' in line
