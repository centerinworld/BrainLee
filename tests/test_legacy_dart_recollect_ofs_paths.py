"""Regression contracts for independent CFS/OFS recollection.

The collector is deliberately not imported here: importing it loads live API
credentials. These tests pin the source-level safety invariants without DB or
network access.
"""
from pathlib import Path


SOURCE = (Path(__file__).resolve().parents[1] /
          "scripts/ops/legacy_dart_recollect.py").read_text(encoding="utf-8")


def test_cfs_and_ofs_are_processed_independently():
    assert 'fs_plan = ("CFS", "OFS") if with_ofs else ("CFS",)' in SOURCE
    assert 'fetch_dart(corp_code, year, code, fs_div)' in SOURCE
    assert 'fetch_dart(corp_code, year, "11011", fs_div)' in SOURCE
    assert 'ap.add_argument("--with-ofs", action="store_true"' in SOURCE


def test_report_type_is_not_hardcoded_to_cfs_on_writes():
    assert "report_type=?" in SOURCE
    assert "report_type='CFS'" not in SOURCE[SOURCE.index("def update_financial_quarter"):SOURCE.index("def update_cf_annual")]
    assert "get_annual_revenue(conn, sc, year, fs_div)" in SOURCE


def test_q4_uses_fin_truth_d6_and_column_kind():
    assert "expected_financial_fnguide_basis(sc, year, 4, fs_div, field, kind)" in SOURCE
    assert "financial_column_kind({\"quarter\": 4, \"is_annual\": False}, field)" in SOURCE
    assert 'Q4_EXPECTED_NONE' in SOURCE


def test_flagged_path_caches_raw_without_overwrite():
    assert "if path.exists():" in SOURCE
    assert "gzip.compress(json.dumps(rows" in SOURCE


def test_dart_depreciation_is_null_only_fallback():
    assert "dart_fallback" in SOURCE
    assert "existing[2] is None" in SOURCE
    assert "'+dart_fallback'" in SOURCE


def test_existing_non_legacy_rows_remain_protected():
    assert "existing[1] not in ('legacy_collected', 'data_quality_null', 'dart_recollect_annual')" in SOURCE
    assert "existing[1] not in ('legacy_collected', 'data_quality_null')" in SOURCE
