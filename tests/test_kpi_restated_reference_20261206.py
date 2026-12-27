"""KPI DART reference follows the restated/first-reported policy per period type.

Policy: docs/RESTATED_CONSISTENCY_POLICY_20261028.md (<=2022 restated annual and
Q1-Q3; 2023+ Q1-Q3 first reported, annual restated, Q4 flow = annual - Q3
cumulative) and FINANCIAL_STATEMENTS.md section 2-1 (Q4 balance = annual).
"""
import sys

import pytest

import scripts.review.kpi_display_coverage as coverage

BN = 1_000_000_000


def _fake_fin_norm(tmp_path, values, files):
    """values: {(fiscal_year, quarter, column): value}; files: [(year, quarter)]."""
    class N:
        RAW_DART = tmp_path

        @staticmethod
        def dart_key_for_fiscal(code, year, quarter):
            return year, quarter

        @staticmethod
        def raw(code, year, quarter, fs, field, col="thstrm_amount"):
            return values.get((year, quarter, col))

        @staticmethod
        def dart_raw_path(code, year, quarter, fs):
            return tmp_path / str(code) / f"{year}_{quarter}_{fs}.json.gz"

    (tmp_path / "A").mkdir(exist_ok=True)
    for year, quarter in files:
        import gzip, json
        rows = []
        for col in ("thstrm_amount", "frmtrm_amount"):
            value = values.get((year, quarter, col))
            if value is not None:
                rows.append({"sj_div": "IS", "account_id": "ifrs-full_BasicEarningsLossPerShare", col: str(value)})
        (tmp_path / f"A/{year}_{quarter}_CFS.json.gz").write_bytes(gzip.compress(json.dumps(rows).encode()))
    return N


def _row(year, quarter, field, value):
    return {"stock_code": "A", "year": year, "quarter": quarter, "is_annual": quarter == 0,
            "report_type": "CFS", "basis": "CFS", "field": field, "value": value}


def _cover(monkeypatch, tmp_path, values, files, row, extra_sources=()):
    monkeypatch.setitem(sys.modules, "fin_norm", _fake_fin_norm(tmp_path, values, files))
    sources = list(extra_sources) + coverage.dart_source_rows([row], [], raw_root=tmp_path, fields=(row["field"],))
    period = coverage.displayed_field_coverage([row], sources, fields=(row["field"],))
    diff = coverage.classify_all_diff_cells([row], sources)
    return period[0], diff, sources


def test_q4_balance_uses_restated_annual(monkeypatch, tmp_path):
    # 178920 2024 Q4 equity: DB 335.16bn = 2025 annual frmtrm; 2024 annual thstrm 337.91bn.
    values = {(2024, 0, "thstrm_amount"): 337.91 * BN, (2025, 0, "frmtrm_amount"): 335.16 * BN}
    item, diff, sources = _cover(monkeypatch, tmp_path, values, [(2024, 0), (2025, 0)],
                                 _row(2024, 4, "total_equity", 335.16 * BN))
    assert sources[0]["value"] == 335.16 * BN
    assert sources[0]["policy_kind"] == "q4_balance=restated_annual"
    assert item["verified"] == 1 and item["differ"] == 0
    assert item["verified_via_restated"] == 0 and diff == []
    # The first-reported annual balance is a legacy match, counted separately.
    item, diff, _ = _cover(monkeypatch, tmp_path, values, [(2024, 0), (2025, 0)],
                           _row(2024, 4, "total_equity", 337.91 * BN))
    assert item["verified"] == 1 and item["verified_via_first_reported"] == 1
    assert item["alternative_kind_counts"] == {"first_reported:first_reported_annual": 1} and diff == []


def test_annual_eps_uses_as_filed_even_when_restated_differs(monkeypatch, tmp_path):
    values = {(2024, 0, "thstrm_amount"): 480.0, (2025, 0, "frmtrm_amount"): 479.54}
    monkeypatch.setitem(sys.modules, "fin_norm", _fake_fin_norm(tmp_path, values, [(2024, 0), (2025, 0)]))
    row = _row(2024, 0, "eps", 480.0)
    tier = coverage.dart_confirmed_coverage([row], [], raw_root=tmp_path, fields=("eps",))
    assert tier["cells"][0]["dart_value"] == 480.0
    assert tier["cells"][0]["dart_policy_kind"] == "as_filed_annual"
    assert tier["total"] == {"dart_confirmed": 1, "dart_differ": 0, "without_any_source": 0}


def test_annual_eps_equal_only_to_restated_value_differs(monkeypatch, tmp_path):
    values = {(2024, 0, "thstrm_amount"): 480.0, (2025, 0, "frmtrm_amount"): 479.54}
    monkeypatch.setitem(sys.modules, "fin_norm", _fake_fin_norm(tmp_path, values, [(2024, 0), (2025, 0)]))
    tier = coverage.dart_confirmed_coverage([_row(2024, 0, "eps", 479.54)], [], raw_root=tmp_path, fields=("eps",))
    assert tier["total"] == {"dart_confirmed": 0, "dart_differ": 1, "without_any_source": 0}


def test_annual_revenue_policy_remains_restated(monkeypatch, tmp_path):
    values = {(2024, 0, "thstrm_amount"): 100.0, (2025, 0, "frmtrm_amount"): 90.0}
    monkeypatch.setitem(sys.modules, "fin_norm", _fake_fin_norm(tmp_path, values, [(2024, 0), (2025, 0)]))
    tier = coverage.dart_confirmed_coverage([_row(2024, 0, "revenue", 90.0)], [], raw_root=tmp_path, fields=("revenue",))
    assert tier["cells"][0]["dart_policy_kind"] == "restated_annual"
    assert tier["total"] == {"dart_confirmed": 1, "dart_differ": 0, "without_any_source": 0}


def test_q4_balance_interim_restated_year_end_is_counted_alternative(monkeypatch, tmp_path):
    values = {(2024, 0, "thstrm_amount"): 337.91 * BN, (2025, 2, "frmtrm_amount"): 335.80 * BN}
    item, diff, _ = _cover(monkeypatch, tmp_path, values, [(2024, 0), (2025, 2)],
                           _row(2024, 4, "total_equity", 335.80 * BN))
    assert item["verified"] == 1
    assert item["verified_via_restated"] == 1
    assert item["alternative_kind_counts"] == {"restated:restated_year_end_next_q2": 1}
    assert diff == []


def test_2023_plus_quarter_flow_restated_is_alternative(monkeypatch, tmp_path):
    values = {(2024, 2, "thstrm_amount"): 10 * BN, (2025, 2, "frmtrm_q_amount"): 9 * BN}
    files = [(2024, 2), (2025, 2)]
    item, diff, sources = _cover(monkeypatch, tmp_path, values, files, _row(2024, 2, "revenue", 9 * BN))
    assert sources[0]["value"] == 10 * BN  # policy: first reported for 2023+
    assert item["verified"] == 1 and item["verified_via_restated"] == 1 and diff == []
    item, _, _ = _cover(monkeypatch, tmp_path, values, files, _row(2024, 2, "revenue", 10 * BN))
    assert item["verified"] == 1 and item["verified_via_restated"] == 0


def test_2022_quarter_flow_policy_is_restated(monkeypatch, tmp_path):
    values = {(2022, 2, "thstrm_amount"): 10 * BN, (2023, 2, "frmtrm_q_amount"): 9 * BN}
    files = [(2022, 2), (2023, 2)]
    item, _, sources = _cover(monkeypatch, tmp_path, values, files, _row(2022, 2, "revenue", 9 * BN))
    assert sources[0]["value"] == 9 * BN and sources[0]["policy_kind"] == "restated_q3m"
    assert item["verified"] == 1 and item["verified_via_restated"] == 0
    item, diff, _ = _cover(monkeypatch, tmp_path, values, files, _row(2022, 2, "revenue", 10 * BN))
    assert item["verified"] == 1 and item["verified_via_first_reported"] == 1 and diff == []
    item, diff, _ = _cover(monkeypatch, tmp_path, values, files, _row(2022, 2, "revenue", 11 * BN))
    assert item["differ"] == 1 and len(diff) == 1


def test_missing_first_reported_quarter_stays_unverifiable(monkeypatch, tmp_path):
    # 309710 2025 Q1: no CFS filing for the period, only 2026 Q1 CFS comparatives.
    values = {(2026, 1, "frmtrm_q_amount"): 13 * BN}
    item, diff, sources = _cover(monkeypatch, tmp_path, values, [(2025, 0), (2026, 1)],
                                 _row(2025, 1, "revenue", 16.9 * BN))
    assert sources == [] and item["unverifiable"] == 1 and diff == []


def test_quarter_balance_has_no_restated_alternative(monkeypatch, tmp_path):
    # Quarterly-report BS frmtrm_amount is the prior year-end, never the same quarter-end.
    values = {(2024, 2, "thstrm_amount"): 10 * BN, (2025, 2, "frmtrm_amount"): 9 * BN}
    item, diff, _ = _cover(monkeypatch, tmp_path, values, [(2024, 2), (2025, 2)],
                           _row(2024, 2, "total_assets", 9 * BN))
    assert item["differ"] == 1 and len(diff) == 1


def test_q4_flow_uses_restated_annual_and_accepts_restated_ytd3(monkeypatch, tmp_path):
    values = {(2024, 0, "thstrm_amount"): 100 * BN, (2025, 0, "frmtrm_amount"): 90 * BN,
              (2024, 3, "thstrm_add_amount"): 70 * BN, (2025, 3, "frmtrm_add_amount"): 65 * BN}
    files = [(2024, 0), (2024, 3), (2025, 0), (2025, 3)]
    item, _, sources = _cover(monkeypatch, tmp_path, values, files, _row(2024, 4, "revenue", 20 * BN))
    assert sources[0]["value"] == 20 * BN  # restated annual - first-reported Q3 cumulative
    assert item["verified"] == 1 and item["verified_via_restated"] == 0
    item, diff, _ = _cover(monkeypatch, tmp_path, values, files, _row(2024, 4, "revenue", 25 * BN))
    assert item["verified"] == 1 and item["verified_via_restated"] == 1 and diff == []
    item, diff, _ = _cover(monkeypatch, tmp_path, values, files, _row(2024, 4, "revenue", 30 * BN))
    # first-reported annual - first-reported ytd3 (legacy D-6) is counted, not policy
    assert item["verified"] == 1 and item["verified_via_first_reported"] == 1 and diff == []
    item, diff, _ = _cover(monkeypatch, tmp_path, values, files, _row(2024, 4, "revenue", 31 * BN))
    assert item["differ"] == 1 and len(diff) == 1


def test_fnguide_equal_to_db_overrides_differing_dart(monkeypatch, tmp_path):
    values = {(2024, 2, "thstrm_amount"): 10 * BN}
    fnguide = dict(_row(2024, 2, "revenue", 12 * BN))
    item, diff, _ = _cover(monkeypatch, tmp_path, values, [(2024, 2)], _row(2024, 2, "revenue", 12 * BN),
                           extra_sources=[fnguide])
    assert item["verified"] == 1 and item["verified_via_fnguide_override"] == 1 and diff == []
    fnguide["value"] = 13 * BN
    item, diff, _ = _cover(monkeypatch, tmp_path, values, [(2024, 2)], _row(2024, 2, "revenue", 12 * BN),
                           extra_sources=[fnguide])
    assert item["differ"] == 1 and item["verified_via_fnguide_override"] == 0 and len(diff) == 1


def test_summary_reports_via_counters_inside_verified():
    rows = [{"field": "revenue", "period": "2024Q2", "cells_total": 3, "verified": 3, "differ": 0,
             "unverifiable": 0, "NULL": 0, "verified_via_restated": 1, "verified_via_fnguide_override": 1,
             "verified_via_first_reported": 0, "alternative_kind_counts": {"restated:restated_q3m": 1}}]
    overall = coverage.summarize_coverage(rows)["overall"]
    assert overall["verified_via_restated"] == 1
    assert overall["verified_via_fnguide_override"] == 1
    assert overall["verified_primary_reference"] == 1
    assert overall["verified_via_alternative_by_kind"] == {"restated:restated_q3m": 1}
