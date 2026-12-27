from scripts.review.build_total_shares_fix_v2_20261106 import raw_labels


def test_total_shares_v2_classification_helpers_are_read_only():
    assert raw_labels({"stock_code": "NOT_FOUND", "year": 2026, "quarter": 1, "report_type": "CFS"}) == []
