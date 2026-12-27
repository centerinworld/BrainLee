import json
import importlib
import sys


def test_entrypoint_rolls_back_before_sql_after_raw_phase(tmp_path, monkeypatch):
    output = tmp_path / "coverage.json"
    entrypoint = importlib.import_module("scripts.review.build_field_verification_20261003")
    events = []

    class Connection:
        def execute(self, query):
            events.append("execute")
            return type("Result", (), {"fetchall": lambda self: []})()

        def rollback(self):
            events.append("rollback")

    entrypoint.connect_primary_db = lambda **kwargs: Connection()

    def raw_phase(conn):
        events.append("raw")
        return [], [], []

    monkeypatch.setattr(entrypoint, "rows_from_connection", raw_phase)
    old_argv = sys.argv
    sys.argv = ["build_field_verification_20261003.py", "--coverage-report", str(output)]
    try:
        entrypoint.main()
    finally:
        sys.argv = old_argv

    raw_index = events.index("raw")
    assert events[raw_index:raw_index + 3] == ["raw", "rollback", "execute"]


def test_entrypoint_emits_all_field_coverage(tmp_path):
    fixture = tmp_path / "fixture.json"
    output = tmp_path / "coverage.json"
    fixture.write_text(json.dumps({"rows": [
        {"field": "cost_of_sales", "period": "2024Q4", "value": None},
        {"field": "gross_profit", "period": "2024A", "value": 100},
    ], "source_rows": [
        {"field": "cost_of_sales", "period": "2024Q4", "value": 12},
        {"field": "gross_profit", "period": "2024A", "value": 100.000001},
    ]}), encoding="utf-8")
    entrypoint = importlib.import_module("scripts.review.build_field_verification_20261003")
    entrypoint.connect_primary_db = lambda **kwargs: type("Connection", (), {
        "execute": lambda self, query: None,
    })()
    old_argv = sys.argv
    sys.argv = ["build_field_verification_20261003.py", "--coverage-report", str(output),
                "--coverage-input", str(fixture), "--dart-tier"]
    try:
        entrypoint.main()
    finally:
        sys.argv = old_argv
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["overall"]["cells_total"] == 2
    assert report["overall"]["NULL"] == 1
    assert report["overall"]["verified"] == 1
    assert report["overall"]["unverifiable"] == 0
    assert report["dart_confirmed"]["tier"] == "dart_confirmed"
    assert "verified" not in report["dart_confirmed"]["total"]


def test_entrypoint_wires_unverifiable_dart_013_list(tmp_path):
    fixture = tmp_path / "fixture.json"
    unv013 = tmp_path / "unverifiable.csv"
    output = tmp_path / "coverage.json"
    fixture.write_text(json.dumps({"rows": [{
        "stock_code": "A", "year": 2025, "quarter": 0, "is_annual": True,
        "report_type": "CFS", "basis": "CFS", "field": "revenue", "value": None,
    }], "source_rows": []}), encoding="utf-8")
    unv013.write_text("stock_code,year,quarter,is_annual,report_type,basis,field\nA,2025,0,True,CFS,CFS,revenue\n", encoding="utf-8")
    entrypoint = importlib.import_module("scripts.review.build_field_verification_20261003")
    entrypoint.connect_primary_db = lambda **kwargs: type("Connection", (), {
        "execute": lambda self, query: None,
    })()
    old_argv = sys.argv
    sys.argv = ["build_field_verification_20261003.py", "--coverage-report", str(output),
                "--coverage-input", str(fixture), "--unverifiable-dart-013", str(unv013)]
    try:
        entrypoint.main()
    finally:
        sys.argv = old_argv
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["overall"]["unverifiable_dart_013"] == 0
    assert report["overall"]["cells_total"] == 1
    assert report["overall"]["NULL"] == 1


def test_entrypoint_skips_dart_tier_by_default(tmp_path, monkeypatch):
    fixture = tmp_path / "fixture.json"
    output = tmp_path / "coverage.json"
    fixture.write_text(json.dumps({"rows": [], "source_rows": []}), encoding="utf-8")
    entrypoint = importlib.import_module("scripts.review.build_field_verification_20261003")
    entrypoint.connect_primary_db = lambda **kwargs: type("Connection", (), {
        "execute": lambda self, query: None,
    })()
    monkeypatch.setattr(entrypoint, "dart_confirmed_coverage",
                        lambda *args, **kwargs: {"tier": "dart_confirmed"})
    old_argv = sys.argv
    sys.argv = ["build_field_verification_20261003.py", "--coverage-report", str(output),
                "--coverage-input", str(fixture)]
    try:
        entrypoint.main()
    finally:
        sys.argv = old_argv
    report = json.loads(output.read_text(encoding="utf-8"))
    assert "dart_confirmed" not in report
    assert report["verified_dart_extended"]["tier"] == "dart_confirmed"


def test_entrypoint_excludes_differing_cells_from_verified(tmp_path):
    fixture = tmp_path / "fixture.json"
    output = tmp_path / "coverage.json"
    fixture.write_text(json.dumps({"rows": [
        {"field": "revenue", "period": "2024A", "value": 10_000_000},
    ], "source_rows": [
        {"field": "revenue", "period": "2024A", "value": 20_000_001},
    ]}), encoding="utf-8")
    entrypoint = importlib.import_module("scripts.review.build_field_verification_20261003")
    entrypoint.connect_primary_db = lambda **kwargs: type("Connection", (), {
        "execute": lambda self, query: None,
    })()
    old_argv = sys.argv
    sys.argv = ["build_field_verification_20261003.py", "--coverage-report", str(output),
                "--coverage-input", str(fixture)]
    try:
        entrypoint.main()
    finally:
        sys.argv = old_argv
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["overall"]["verified"] == 0
    assert report["overall"]["differ"] == 1
    assert report["overall"]["coverage_pct"] == 0.0
def test_fold_extended_moves_only_primary_unresolved_cells():
    from scripts.review.kpi_display_coverage import fold_dart_extended_coverage
    key = (("A", 2025, 0, True, "CFS", "CFS"), "cash")
    report = {"fields": [{"field": "cash", "cells_total": 3, "verified": 1,
                           "differ": 0, "unverifiable": 1, "NULL": 1,
                           "unverifiable_dart_013": 0}],
              "overall": {"cells_total": 3, "verified": 1, "differ": 0,
                           "unverifiable": 1, "NULL": 1,
                           "unverifiable_dart_013": 0, "coverage_pct": 33.3333}}
    dart = {"cells": [{"stock_code": "A", "year": 2025, "quarter": 0,
                        "report_type": "CFS", "field": "cash",
                        "cause_class": "within_2m_float32"}]}
    folded = fold_dart_extended_coverage(report, dart, primary_unverifiable={key})
    item = folded["fields"][0]
    assert (item["verified"], item["differ"], item["unverifiable"], item["NULL"]) == (2, 0, 0, 1)
    assert item["cells_total"] == item["verified"] + item["differ"] + item["unverifiable"] + item["NULL"] + item["unverifiable_dart_013"]
    assert folded["coverage_pct_primary_only"] == 33.3333
