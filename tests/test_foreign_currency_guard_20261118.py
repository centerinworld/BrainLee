from __future__ import annotations

import csv
import importlib.util
import json
import re
import sys
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT / "scripts" / "review"


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, REVIEW / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


guard = _load("reporting_currency_guard_test", "reporting_currency_guard.py")
convert = _load("convert_foreign_currency_test", "convert_foreign_currency_20261003.py")
align = _load("align_depreciation_test", "align_depreciation_annual_20261013.py")
doc = _load("parse_depreciation_doc_test", "parse_cf_adj_dep_from_doc_20261013.py")


CONFIG_ROWS = [
    ("900120", "CNY"),
    ("950210", "USD"),
    ("950170", "JPY"),
    ("950260", "?(외국 신규 상장, 통화 미확인)"),
    ("950999", None),
    ("900290", "CNY→KRW 부분 환산(run-1)"),
    ("900110", "CNY→KRW 환산완료(run-1)"),
    ("900888", "USD"),
    ("900888", "CNY"),
    ("005930", "KRW"),
]


class _Rows:
    def __init__(self, rows):
        self._rows = list(rows)

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None


class ReadOnlyViolation(AssertionError):
    pass


class ReadOnlyConnectionDouble:
    """Fixture connection that fails on every write and snapshots canonical rows."""

    def __init__(self, config_rows=None, financial_rows=None, cashflow_cells=None, canonical=None):
        self.config_rows = list(config_rows or [])
        self.financial_rows = list(financial_rows or [])
        self.cashflow_cells = list(cashflow_cells or [])
        self.canonical = list(canonical or [])
        self.canonical_before = list(self.canonical)
        self.statements = []
        self.writes = []

    def execute(self, sql, params=()):
        upper = " ".join(str(sql).upper().split())
        self.statements.append((str(sql), params))
        if re.match(r"^(INSERT|UPDATE|DELETE|CREATE|ALTER|DROP|TRUNCATE|GRANT|REVOKE|COMMIT|ROLLBACK)\b", upper) or re.search(
            r"\b(SETVAL|NEXTVAL)\s*\(", upper
        ):
            self.writes.append((str(sql), params))
            raise ReadOnlyViolation(f"dry-run attempted a write: {sql}")
        if "FROM STOCK_COLLECTION_CONFIG" in upper:
            return _Rows(self.config_rows)
        if "SELECT DISTINCT STOCK_CODE, YEAR, REPORT_TYPE FROM CASH_FLOW_DATA" in upper:
            return _Rows(self.cashflow_cells)
        if "FROM CASH_FLOW_DATA" in upper:
            return _Rows([])
        if upper.startswith("SELECT ID, STOCK_CODE, YEAR"):
            selected = set(params) if isinstance(params, (list, tuple, set)) else set()
            return _Rows([row for row in self.financial_rows if not selected or row[1] in selected])
        return _Rows([])


def _connect_double(monkeypatch, module, connection):
    calls = []

    def connect(**kwargs):
        calls.append(kwargs)
        return connection

    monkeypatch.setattr(module, "connect_primary_db", connect)
    return calls


def _summary(stdout: str) -> dict:
    marker = "보고통화 가드: "
    return json.loads(stdout.split(marker, 1)[1].splitlines()[0])


def _conversion_rows():
    rows = []
    for rid, code in enumerate(("900120", "950210", "950170", "950260", "950999", "900888"), start=1):
        rows.append((rid, code, 2024, 0, 1, "CFS", 100.0, None, None, None, None, None, None, None, None))
    return rows


def _fixture_fx():
    dates = pd.to_datetime(["2024-01-02", "2024-12-30"])
    return {
        "USD": pd.Series([1000.0, 1000.0], index=dates),
        "CNY": pd.Series([1000.0, 1000.0], index=dates),
    }


def test_classifier_separates_known_currencies_and_holds_unknown_missing_and_partial():
    decisions = guard.classify_config_rows(CONFIG_ROWS)

    assert decisions["900120"].status == "CONVERTIBLE"
    assert decisions["950210"].status == "CONVERTIBLE"
    assert decisions["950170"].status == "KNOWN_UNSUPPORTED"
    assert decisions["950260"].status == "UNKNOWN"
    assert decisions["950999"].status == "MISSING"
    assert decisions["900290"].status == "PARTIAL"
    assert decisions["900110"].status == "ALREADY_CONVERTED"
    assert decisions["900888"].status == "AMBIGUOUS"
    assert decisions["005930"].status == "KRW"
    assert guard.conversion_candidate_codes(decisions) == {"900120", "950210"}
    assert guard.depreciation_held_codes(decisions) == {
        "900120", "950210", "950170", "950260", "950999", "900290", "900110", "900888"
    }


def test_dynamic_config_additions_are_seen_without_a_hardcoded_symbol_list():
    source = (REVIEW / "convert_foreign_currency_20261003.py").read_text(encoding="utf-8")
    assert "HOLD = {" not in source
    assert "900120" not in source
    assert "950210" not in source

    before = guard.classify_config_rows([("900120", "CNY")])
    after = guard.classify_config_rows([("900120", "CNY"), ("999998", "USD"), ("999999", "JPY")])
    assert guard.conversion_candidate_codes(before) == {"900120"}
    assert guard.conversion_candidate_codes(after) == {"900120", "999998"}
    assert after["999999"].status == "KNOWN_UNSUPPORTED"
    assert guard.classify_config_rows([("900120", " usd "), ("900120", "USD")])["900120"].status == "CONVERTIBLE"


def test_conversion_cli_holds_non_candidates_and_is_idempotent(monkeypatch, tmp_path, capsys):
    (tmp_path / "dart_cf_full.jsonl").write_text(
        "\n".join(json.dumps({"code": code, "vals": {"revenue": 100}}) for code in ("900120", "950210"))
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(convert, "OUT", tmp_path)
    monkeypatch.setattr(convert, "rates", _fixture_fx)
    canonical = [("900120", 2024, "revenue", 123.0), ("950260", 2024, "revenue", 456.0)]

    def run_once():
        connection = ReadOnlyConnectionDouble(
            config_rows=CONFIG_ROWS,
            financial_rows=_conversion_rows(),
            canonical=canonical,
        )
        calls = _connect_double(monkeypatch, convert, connection)
        monkeypatch.setattr(sys, "argv", ["convert_foreign_currency_20261003.py"])
        convert.main()
        return connection, calls

    first, first_calls = run_once()
    out1 = capsys.readouterr().out
    plan1 = (tmp_path / "foreign_currency_plan.csv").read_bytes()
    second, second_calls = run_once()
    out2 = capsys.readouterr().out
    plan2 = (tmp_path / "foreign_currency_plan.csv").read_bytes()

    assert out1 == out2
    assert plan1 == plan2
    assert first.writes == second.writes == []
    assert all(c["readonly"] is True for c in first_calls)
    assert all(c["readonly"] is True for c in second_calls)
    assert first.canonical == first.canonical_before == canonical
    with (tmp_path / "foreign_currency_plan.csv").open(newline="", encoding="utf-8") as fh:
        plan = list(csv.DictReader(fh))
    assert {row["stock_code"] for row in plan} == {"900120", "950210"}
    summary = _summary(out1)
    assert summary["status_codes"]["UNKNOWN"] == ["950260"]
    assert summary["status_codes"]["MISSING"] == ["950999"]
    assert summary["status_codes"]["KNOWN_UNSUPPORTED"] == ["950170"]
    assert summary["status_codes"]["AMBIGUOUS"] == ["900888"]
    assert summary["status_codes"]["PARTIAL"] == ["900290"]
    assert summary["status_codes"]["ALREADY_CONVERTED"] == ["900110"]
    assert summary["currency_codes"]["CNY"] == ["900110", "900120", "900290"]
    assert summary["currency_codes"]["USD"] == ["950210"]
    assert summary["currency_codes"]["JPY"] == ["950170"]
    assert set(summary["conversion_held"]) == {
        "950170", "950260", "950999", "900290", "900110", "900888", "005930"
    }


def test_depreciation_cli_holds_all_dynamic_non_krw_rows_and_is_idempotent(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(align, "OUT", tmp_path)
    monkeypatch.setattr(align, "raw_dep", lambda *_args: None)
    cells = [("900120", 2020, "CFS"), ("950260", 2020, "CFS"), ("005930", 2020, "CFS")]
    canonical = [("900120", 2020, "depreciation", 777.0)]

    def run_once():
        connection = ReadOnlyConnectionDouble(config_rows=CONFIG_ROWS, cashflow_cells=cells, canonical=canonical)
        calls = _connect_double(monkeypatch, align, connection)
        monkeypatch.setattr(sys, "argv", ["align_depreciation_annual_20261013.py"])
        align.main()
        return connection, calls

    first, first_calls = run_once()
    out1 = capsys.readouterr().out
    csv1 = (tmp_path / "reviewed_cells_depreciation_align_20261013.csv").read_bytes()
    second, _ = run_once()
    out2 = capsys.readouterr().out
    csv2 = (tmp_path / "reviewed_cells_depreciation_align_20261013.csv").read_bytes()

    assert out1 == out2
    assert csv1 == csv2
    assert first.writes == second.writes == []
    assert all(c["readonly"] is True for c in first_calls)
    assert first.canonical == first.canonical_before == canonical
    assert align.fx_held(first) == guard.depreciation_held_codes(guard.classify_config_rows(CONFIG_ROWS))
    summary = _summary(out1)
    assert summary["status_codes"]["UNKNOWN"] == ["950260"]
    assert summary["status_codes"]["KNOWN_UNSUPPORTED"] == ["950170"]
    assert "005930" not in summary["depreciation_held"]


def test_document_parser_cli_uses_the_same_currency_hold(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(doc, "OUT", tmp_path)
    connection = ReadOnlyConnectionDouble(
        config_rows=CONFIG_ROWS,
        cashflow_cells=[("900120", 2020, "OFS", 1.0), ("950260", 2020, "CFS", 2.0)],
        canonical=[("900120", 2020, "depreciation", 3.0)],
    )
    calls = _connect_double(monkeypatch, doc, connection)
    monkeypatch.setattr(sys, "argv", ["parse_cf_adj_dep_from_doc_20261013.py", "--years", "2020-2020"])

    doc.main()
    stdout = capsys.readouterr().out

    assert connection.writes == []
    assert all(c["readonly"] is True for c in calls)
    assert connection.canonical == connection.canonical_before
    assert "대상 0칸" in stdout
    assert "보고통화 보류" in stdout
    with (tmp_path / "cf_adj_dep_from_doc_20261013.csv").open(newline="", encoding="utf-8") as fh:
        assert list(csv.reader(fh)) == [
            ["stock_code", "year", "report_type", "db_value", "doc_current", "doc_prior", "next_report_prior", "confirmed", "agrees_db"]
        ]
