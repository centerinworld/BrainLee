import pytest
from unverifiable_field_contract import classify_row, summarize

def row(code, evidence=None, resolved=False):
    return {"reason_code": code, "evidence": evidence or {"source": "test"}, "resolved": resolved}

@pytest.mark.parametrize("code", ["UNVERIFIABLE_DART_013", "UNVERIFIABLE_FOREIGN_UNIT", "UNVERIFIABLE_ACCOUNT_NOT_DISCLOSED"])
def test_required_categories_are_unverifiable(code):
    assert classify_row(row(code)) == "unverifiable"

def test_resolved_exception_is_separate():
    assert classify_row(row(None, resolved=True)) == "resolved_exception"

@pytest.mark.parametrize("code", ["NOPE", "", None])
def test_unknown_or_malformed_fails_closed(code):
    with pytest.raises(ValueError): classify_row(row(code))

def test_dry_run_zero_write_shape():
    assert summarize([row("UNVERIFIABLE_DART_013"), row(None, resolved=True)]) == {
        "unverifiable": 1, "UNVERIFIABLE_DART_013": 1, "resolved_exception": 1}
