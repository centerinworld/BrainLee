from datetime import datetime

from scripts.review.build_field_verification_20261003 import (
    load_unverifiable_cells, summarize_kpi_scope, validate_unverifiable_evidence,
)


class _Result:
    def __init__(self, rows): self.rows = rows
    def fetchone(self): return self.rows[0]
    def fetchall(self): return self.rows


class _Conn:
    def execute(self, sql, params=()):
        if "SELECT EXISTS" in sql:
            return _Result([(True,)])
        return _Result([("448900", 2023, 0, "CFS", "capex", "UNVERIFIABLE_DART_013",
                         {"queried_at": "2026-11-20", "endpoint": "x", "response_code": {},
                          "other_report_type_absent": True}, datetime(2026, 11, 21))])

    def rollback(self): pass


def test_legacy_013_loads_and_remains_counted_as_open_item():
    loaded = load_unverifiable_cells(_Conn())
    assert loaded[("448900", 2023, 0, "CFS", "capex")] == "UNVERIFIABLE_DART_013"
    assert loaded.legacy_013_without_raw_response == 1
    row = ("448900", 2023, 0, "CFS", "capex", None, None, None, "미확인", "", None, None)
    summary = summarize_kpi_scope([row], {"CapEx": {"capex"}}, {}, loaded)
    assert summary["CapEx"]["total_cells"] == 0
    assert summary["CapEx"]["legacy_013_without_raw_response"] == 1


def test_new_style_dart_013_without_raw_path_remains_rejected():
    evidence = {"queried_at": "2026-11-24", "endpoint": "x", "response_code": {},
                "other_report_type_absent": True}
    assert not validate_unverifiable_evidence("UNVERIFIABLE_DART_013", evidence)
