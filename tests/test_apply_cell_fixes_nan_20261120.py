import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "review"))

from apply_cell_fixes import null_eq  # noqa: E402


def test_nan_before_matches_nan_current_value():
    assert null_eq(float("nan"), float("nan"))


def test_nan_does_not_match_a_number_or_null():
    assert not null_eq(float("nan"), 1.0)
    assert not null_eq(1.0, float("nan"))
    assert not null_eq(None, float("nan"))
    assert null_eq(None, None)
    assert null_eq(1, 1.0)


def test_quarterly_cash_flow_columns_are_whitelisted():
    from apply_cell_fixes import TABLES
    assert {"operating_cf_q", "investing_cf_q", "financing_cf_q"} <= TABLES["cash_flow_data"]
