import json

import pytest

from scripts.review.build_field_verification_20261003 import (
    load_unverifiable_cells,
    validate_unverifiable_evidence,
)


def base(**extra):
    out = {
        "raw_paths": ["a", "b"], "rcept_nos": ["1", "2"],
        "period_values": {"q1": 1}, "inconsistency_type": "누계 감소",
        "correction_filing_check": {"result_count": 0},
        "fnguide_value": 2,
    }
    out.update(extra)
    return out


def test_value_numeric_passes():
    assert validate_unverifiable_evidence("UNVERIFIABLE_SOURCE_INCONSISTENT", base(db_state="VALUE", db_value=1.5))


def test_null_with_positive_row_id_and_json_null_passes():
    assert validate_unverifiable_evidence("UNVERIFIABLE_SOURCE_INCONSISTENT", base(db_state="NULL", db_value=None, db_row_id=123))


@pytest.mark.parametrize("row_id", [None, 0, -1, True])
def test_null_requires_positive_integer_row_id(row_id):
    assert not validate_unverifiable_evidence("UNVERIFIABLE_SOURCE_INCONSISTENT", base(db_state="NULL", db_value=None, db_row_id=row_id))


@pytest.mark.parametrize("value", ["NULL", 0])
def test_null_rejects_string_or_zero_placeholder(value):
    assert not validate_unverifiable_evidence("UNVERIFIABLE_SOURCE_INCONSISTENT", base(db_state="NULL", db_value=value, db_row_id=123))


def test_value_rejects_null_db_value():
    assert not validate_unverifiable_evidence("UNVERIFIABLE_SOURCE_INCONSISTENT", base(db_state="VALUE", db_value=None))


def test_other_reason_codes_do_not_gain_null_contract():
    assert not validate_unverifiable_evidence("UNVERIFIABLE_DART_013", {"db_state": "NULL", "db_value": None, "queried_at": "x", "endpoint": "x", "response_code": {}, "other_report_type_absent": True})


def test_legacy_source_inconsistent_without_state_still_requires_db_value():
    assert not validate_unverifiable_evidence("UNVERIFIABLE_SOURCE_INCONSISTENT", base())
    assert validate_unverifiable_evidence("UNVERIFIABLE_SOURCE_INCONSISTENT", base(db_value=1))


@pytest.mark.parametrize("state", ["X", None, "", "null", "value", True, 0])
def test_present_unknown_db_state_rejects_even_with_numeric_db_value(state):
    assert not validate_unverifiable_evidence(
        "UNVERIFIABLE_SOURCE_INCONSISTENT", base(db_state=state, db_value=1)
    )


class Result:
    def __init__(self, rows): self.rows = rows
    def fetchone(self): return self.rows[0] if self.rows else None
    def fetchall(self): return self.rows


class Conn:
    def __init__(self, row, key=("000001", 2025, 3, "CFS", "capex"), evidence=None):
        self.row = row
        self.key = key
        self.evidence = evidence or base(db_state="NULL", db_value=None, db_row_id=7)
    def execute(self, sql, params=()):
        if "SELECT EXISTS" in sql: return Result([(True,)])
        if "FROM financial_field_unverifiable" in sql:
            return Result([(*self.key, "UNVERIFIABLE_SOURCE_INCONSISTENT", json.dumps(self.evidence))])
        if "FROM cash_flow_data" in sql: return Result([self.row] if self.row else [])
        raise AssertionError(sql)
    def rollback(self): pass


def test_load_null_row_key_mismatch_is_rejected():
    with pytest.raises(RuntimeError, match="DB_ROW_MISMATCH"):
        load_unverifiable_cells(Conn(("000002", 2025, 3, "CFS", False, None)))


def test_load_null_row_not_null_value_is_rejected():
    with pytest.raises(RuntimeError, match="DB_ROW_MISMATCH"):
        load_unverifiable_cells(Conn(("000001", 2025, 3, "CFS", False, 10)))


def test_quarter_capex_q_null_passes_when_annual_capex_is_populated():
    evidence = base(db_state="NULL", db_value=None, db_row_id=7)
    conn = Conn(("000001", 2025, 3, "CFS", False, None))
    assert load_unverifiable_cells(conn)


def test_quarter_capex_q_populated_rejects_even_when_annual_capex_is_null():
    evidence = base(db_state="NULL", db_value=None, db_row_id=7)
    conn = Conn(("000001", 2025, 3, "CFS", False, 12))
    with pytest.raises(RuntimeError, match="DB_ROW_MISMATCH"):
        load_unverifiable_cells(conn)


def test_annual_capex_null_passes():
    conn = Conn(("000001", 2025, 0, "CFS", True, None), key=("000001", 2025, 0, "CFS", "capex"))
    assert load_unverifiable_cells(conn)


def test_annual_capex_populated_rejects():
    conn = Conn(("000001", 2025, 0, "CFS", True, 12), key=("000001", 2025, 0, "CFS", "capex"))
    with pytest.raises(RuntimeError, match="DB_ROW_MISMATCH"):
        load_unverifiable_cells(conn)


def test_null_contract_rejects_unsupported_field():
    evidence = base(db_state="NULL", db_value=None, db_row_id=7)
    with pytest.raises(RuntimeError, match="UNSUPPORTED_NULL_FIELD"):
        load_unverifiable_cells(Conn(
            ("000001", 2025, 3, "CFS", False, None),
            key=("000001", 2025, 3, "CFS", "net_income"), evidence=evidence,
        ))


def test_is_annual_mismatch_rejects():
    conn = Conn(("000001", 2025, 3, "CFS", True, None))
    with pytest.raises(RuntimeError, match="DB_ROW_MISMATCH"):
        load_unverifiable_cells(conn)

