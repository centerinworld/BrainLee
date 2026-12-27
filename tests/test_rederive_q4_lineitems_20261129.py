from scripts.rederive_q4_fnguide_basis_20260926 import derive_q4_values


def test_derivation_helper_imports_without_database_runtime():
    assert callable(derive_q4_values)


def test_031330_shaped_q4_fills_is_detail_and_preserves_existing_values():
    fields = {
        "revenue": 1000, "operating_profit": 300, "gross_profit": 500,
        "cost_of_sales": 500, "pretax_income": 250, "tax_expense": 50,
        "discontinued_ops_income": 0, "interest_expense": 20, "net_income": 200,
    }
    q1 = {key: value / 4 for key, value in fields.items()}
    q2 = {key: value / 4 for key, value in fields.items()}
    q3 = {key: value / 4 for key, value in fields.items()}
    q4 = {key: None for key in fields}
    q4["gross_profit"] = 999

    fills = derive_q4_values(fields, q1, q2, q3, q4)

    assert fills["cost_of_sales"] == 125
    assert fills["pretax_income"] == 62.5
    assert "gross_profit" not in fills


def test_q4_does_not_fill_when_any_input_is_null():
    annual = {"cost_of_sales": 100}
    q1 = {"cost_of_sales": 25}
    q2 = {"cost_of_sales": None}
    q3 = {"cost_of_sales": 25}
    assert derive_q4_values(annual, q1, q2, q3, {"cost_of_sales": None}) == {}


def test_all_requested_line_items_use_annual_minus_three_quarters():
    fields = ("gross_profit", "cost_of_sales", "pretax_income", "tax_expense",
              "discontinued_ops_income", "interest_expense")
    annual = {field: 1000 for field in fields}
    q1 = {field: 100 for field in fields}
    q2 = {field: 200 for field in fields}
    q3 = {field: 300 for field in fields}
    assert derive_q4_values(annual, q1, q2, q3, {}) == {field: 400 for field in fields}
