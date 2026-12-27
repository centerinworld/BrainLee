from __future__ import annotations

import importlib.util
from pathlib import Path
import sys


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/ops/resolve_quarterly_risks_with_dart.py"
spec = importlib.util.spec_from_file_location("resolve_quarterly_risks_with_dart", SCRIPT)
resolver = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = resolver
assert spec.loader is not None
spec.loader.exec_module(resolver)


class _Result:
    def __init__(self, row=None):
        self.row = row

    def fetchone(self):
        return self.row


class _FakePostgresConnection:
    def __init__(self):
        self.statements = []

    def execute(self, sql, params=()):
        self.statements.append((sql, params))
        if sql.lstrip().upper().startswith("SELECT ID"):
            return _Result(None)
        if sql.lstrip().upper().startswith("INSERT INTO CASH_FLOW_DATA"):
            return _Result((417,))
        raise AssertionError(f"unexpected SQL: {sql}")


def test_insert_reads_postgres_identity_with_returning():
    conn = _FakePostgresConnection()

    outcome = resolver.upsert_cf_row(
        conn,
        "005930",
        2026,
        1,
        0,
        "CFS",
        {"operating_cf": 1.0},
        "test-run",
    )

    assert outcome == {"row_id": 417, "protected_fields": []}
    insert_sql = next(sql for sql, _ in conn.statements if "INSERT INTO cash_flow_data" in sql)
    assert "RETURNING id" in insert_sql
    assert not any("last_insert_rowid" in sql.lower() for sql, _ in conn.statements)


class _MalformedFrame:
    def to_dict(self, orient):
        assert orient == "records"
        return [
            123,
            {"account_nm": "감가상각비", "thstrm_amount": "-42"},
            {"account_nm": "영업활동현금흐름", "thstrm_amount": "100"},
        ]


def test_parser_skips_scalar_rows_and_keeps_mapping_rows():
    parsed = resolver.parse_cashflow(_MalformedFrame())

    assert parsed["operating_cf"] == 100.0
    assert parsed["depreciation"] == 42.0
    assert parsed["investing_cf"] is None


def test_non_december_skip_returns_same_shape_as_writes(monkeypatch):
    import fiscal_period
    monkeypatch.setattr(fiscal_period, "fiscal_month", lambda code: 3)
    outcome = resolver.upsert_cf_row(None, "000001", 2026, 1, 0, "CFS", {}, "test-run")
    assert outcome["skipped"] is True and outcome.get("protected_fields") == []
