import json
from pathlib import Path


OUT = Path(__file__).parents[1] / "research_outputs" / "sessionA_false55_reclass_20261107_v5.json"


def _doc():
    return json.loads(OUT.read_text())


def test_production_function_path_is_recorded():
    d = _doc()
    assert d["function_path"]["production"] == "fin_truth.expected_financial_fnguide_basis"
    assert "fin_truth.py:430-460" in d["function_path"]["locations"]


def test_q4_241560_and_q3_900260_have_operating_components():
    rows = {tuple(x["key"]): x for x in _doc()["cells"]}
    q4 = rows[("241560", 2025, 4, "CFS", "revenue")]
    q3 = rows[("900260", 2025, 3, "CFS", "revenue")]
    assert "annual_krw" in q4["fx"] and "q3_3m_krw" in q4["fx"]
    assert q3["fx"]["period_basis"] == "average"


def test_annual_900070_records_operating_path_and_raw_evidence():
    rows = {tuple(x["key"]): x for x in _doc()["cells"]}
    row = rows[("900070", 2023, 0, "CFS", "revenue")]
    assert row["raw_evidence"][0]["rcept_no"]
    assert row["raw_evidence"][0]["account_id"]
    assert row["fx"]["function"] == "fin_truth.expected_financial_fnguide_basis"


def test_fx_basis_has_independent_rate_table_evidence():
    rows = [x for x in _doc()["cells"] if x["classification"] == "FX_BASIS"]
    assert rows
    assert all(x["fx"]["independent_table_available"] for x in rows)


def test_regression_cases_are_rejected_by_invariants():
    rows = {tuple(x["key"]): x for x in _doc()["cells"]}
    assert rows[("241560", 2025, 4, "CFS", "revenue")]["classification"] == "운영경로불일치_불변식위반"
    assert "FARTHER_FROM_FNGUIDE" in rows[("241560", 2025, 4, "CFS", "revenue")]["question"]
    assert rows[("900260", 2025, 3, "CFS", "revenue")]["classification"] == "운영경로불일치_불변식위반"
    assert rows[("900250", 2025, 3, "CFS", "revenue")]["classification"] == "운영경로불일치_불변식위반"
    assert "SCALE_OUTLIER" in rows[("900070", 2023, 0, "CFS", "revenue")]["question"]


def test_q4_operating_route_reproduction_is_measured():
    row = next(x for x in _doc()["cells"] if tuple(x["key"]) == ("241560", 2025, 4, "CFS", "revenue"))
    assert row["storage_route"]["file"] == "q4_d6_writer.py"
    assert row["storage_route"]["lines"] == "9-34"
    assert row["operating_policy_value"] == row["fx"]["q4_operating_result"]
    assert row["operating_policy_value"] != row["db_value"]
