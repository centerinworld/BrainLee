import json
from pathlib import Path


OUT = Path(__file__).parents[1] / "research_outputs" / "sessionA_false55_reclass_20261107_v2.json"


def test_reclassification_is_exhaustive_and_removes_exceptions():
    doc = json.loads(OUT.read_text())
    assert doc["count"] == 55
    assert sum(doc["classification_counts"].values()) == 55
    assert doc["exception_candidates_removed"] == 16
    assert doc["classification_counts"]["FX_BASIS"] == 16


def test_fx_basis_rows_have_two_implied_rates_and_raw_evidence():
    doc = json.loads(OUT.read_text())
    rows = [x for x in doc["rows"] if x["reason_code"] == "FX_BASIS"]
    assert all(x["raw_currency"] in {"CNY", "USD"} for x in rows)
    assert all(x["db_policy_fx_rate"] and x["fnguide_implied_fx_rate"] for x in rows)
    assert all(x["rcept_no"] and x["account_id"] for x in rows)


def test_no_ledger_write_and_no_candidate_approval():
    doc = json.loads(OUT.read_text())
    assert doc["db_writes"] == 0
    assert doc["candidate_rows"] == []
