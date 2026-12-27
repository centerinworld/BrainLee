from __future__ import annotations

import importlib.util
from pathlib import Path


SCRIPT = Path(__file__).parents[1] / "scripts/ops/dedupe_dup_rows_20261117.py"
SPEC = importlib.util.spec_from_file_location("dedupe_20261117", SCRIPT)
MOD = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MOD)


class _Row(tuple):
    def __new__(cls, *values):
        return super().__new__(cls, values)

    def __getitem__(self, item):
        if isinstance(item, str):
            return super().__getitem__({"count": 0, "duplicate_groups": 0, "rows_to_delete": 1,
                                        "excess_rows": 2, "differing_groups": 3,
                                        "identical_groups": 4}[item])
        return super().__getitem__(item)


class FakeConn:
    def __init__(self):
        self.sql = []
        self.commits = 0
        self.rollbacks = 0

    def execute(self, sql, params=()):
        self.sql.append((sql, params))
        if "COUNT(*) AS duplicate_groups" in sql:
            return type("R", (), {"fetchone": lambda s: _Row(3, 2, 5, 1, 2)})()
        return type("R", (), {"fetchone": lambda s: _Row(0), "rowcount": 0})()

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        pass


def test_specs_match_authoritative_grains():
    assert MOD.TABLES["financial_data"] == ("stock_code", "year", "quarter", "is_annual", "report_type")
    assert MOD.TABLES["cash_flow_data"] == MOD.TABLES["financial_data"]
    assert MOD.TABLES["dart_employee_count"] == ("stock_code", "year", "reprt_code", "acmtn_dscd")
    assert MOD.TABLES["tenbagger_results"] == ("run_time", "stock_code")


def test_dry_run_stats_report_diff_groups_without_writes():
    conn = FakeConn()
    report = MOD.inspect_table(conn, "financial_data")
    assert report["duplicate_groups"] == 3
    assert report["rows_to_delete"] == 2
    assert report["duplicate_rows_differ_in_value"] is True
    assert not any("DELETE" in sql for sql, _ in conn.sql)


def test_apply_requires_approval_ref():
    import pytest

    with pytest.raises(SystemExit):
        MOD.main(["--apply"])

