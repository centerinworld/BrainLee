import json

from collectors.fnguide_financial_collector import _snapshot_annual_columns
from scripts.review.build_field_verification_20261003 import snapshot_provenance


def test_duplicate_annual_label_keeps_first_confirmed_column():
    header = [
        {"YYMM": "2025/12", "EP_CHK": None, "CD": "VAL3"},
        {"YYMM": "2026/12", "EP_CHK": "E", "CD": "VAL4"},
        {"YYMM": "2025/12", "EP_CHK": " ", "CD": "VAL5"},
    ]
    assert _snapshot_annual_columns(header) == {2025: "VAL3"}


def test_estimate_only_annual_column_is_excluded():
    header = [{"YYMM": "2026/12", "EP_CHK": "E", "CD": "VAL4"}]
    assert _snapshot_annual_columns(header) == {}


def test_snapshot_provenance_is_fail_closed_when_missing():
    assert snapshot_provenance(json.dumps({})) == {}
    assert snapshot_provenance("not-json") == {}


def test_snapshot_provenance_accepts_parent_preferred_parser_marker():
    value = snapshot_provenance(json.dumps({"_provenance": {
        "parser_version": "wcomp_parser_v2_parent_preferred",
        "net_income_basis": "parent_preferred",
    }}))
    assert value["net_income_basis"] == "parent_preferred"
