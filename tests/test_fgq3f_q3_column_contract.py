from collectors.fnguide_financial_collector import _fnguide_qtr_cols


def test_q3_column_keeps_recent_quarter_header():
    header = [
        {"YYMM": "2026/06", "CD": "p1"},
        {"YYMM": "2026/09 (최근분기)", "CD": "p2"},
        {"YYMM": "전년동기", "CD": "p3"},
    ]
    assert _fnguide_qtr_cols(header) == {(2026, 2): "p1", (2026, 3): "p2"}
