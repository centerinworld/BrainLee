import pytest

from scripts.review.apply_cell_fixes import TABLES, validate_row


FINANCIAL_FIELDS = (
    "gross_profit",
    "cost_of_sales",
    "pretax_income",
    "tax_expense",
    "interest_expense",
    "discontinued_ops_income",
)


def _row(field):
    return {
        "table": "financial_data",
        "field": field,
        "op": "UPDATE",
        "before": None,
        "after": 1.0,
        "source": "DART raw",
        "as_of": "2026-11-23",
        "rcept_no": "20261123000001",
    }


@pytest.mark.parametrize("field", FINANCIAL_FIELDS)
def test_new_financial_fields_are_whitelisted_for_null_fill(field):
    validate_row(_row(field))
    assert field in TABLES["financial_data"]


def test_unknown_financial_field_is_rejected():
    with pytest.raises(AssertionError, match="not_whitelisted"):
        validate_row(_row("unknown_line_item"))
