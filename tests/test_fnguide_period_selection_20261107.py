from scripts.review.compare_db_vs_fnguide_raw_20261003 import (
    fiscal_period_key,
    latest_period_day,
    parse_code,
    snapshot_fiscal_key,
)


def test_period_day_is_selected_per_report_family_not_globally():
    names = [
        "20261106_C_Y_getFinIncome.json.gz",
        "20261106_C_Y_getFinBalance.json.gz",
        "20261006_P_Q_getFinIncome.json.gz",
        "20261006_P_Q_getFinBalance.json.gz",
    ]
    assert latest_period_day(names, "C", "Y") == "20261106"
    assert latest_period_day(names, "P", "Q") == "20261006"


def test_non_december_fiscal_year_maps_raw_header_to_fiscal_period():
    # June year-end: 2025/09 is fiscal 2026 Q1, not calendar 2025 Q3.
    assert fiscal_period_key("2025/09", "Q", 6) == (2026, 1)
    assert fiscal_period_key("2025/12", "Q", 6) == (2026, 2)


def test_invalid_header_is_rejected_instead_of_coerced():
    assert fiscal_period_key("2026/13", "Q", 12) is None
    assert fiscal_period_key("2026/06 (전년동기)", "Q", 12) is None


def test_snapshot_calendar_quarter_is_converted_to_fiscal_key():
    # June year-end: calendar 2026Q1 ends in March and is fiscal 2026Q3.
    assert snapshot_fiscal_key("050860", 2026, 1) == (2026, 3)
    # March year-end: calendar 2026Q1 ends in March and is fiscal 2026Q4.
    assert snapshot_fiscal_key("001720", 2026, 1) == (2026, 4)
    # December year-end remains unchanged.
    assert snapshot_fiscal_key("005930", 2026, 1) == (2026, 1)


def test_partial_collection_keeps_030960_q1_q2_from_the_latest_valid_family():
    parsed, _ = parse_code("030960")
    assert (2026, 1, "OFS") in parsed
    assert (2026, 2, "OFS") in parsed
    assert parsed[(2026, 1, "OFS")]["_source_day"] == "20261006"


def test_invalid_latest_files_fall_back_for_028080_annual_periods():
    parsed, _ = parse_code("028080")
    assert (2023, 0, "CFS") in parsed
    assert parsed[(2023, 0, "CFS")]["_source_day"] == "20261006"
