from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import add_valuation_history_per_ttm_20260925 as mod  # noqa: E402
import data_contract_audit_20260925 as audit  # noqa: E402


def test_contract_proves_one_quarter_restatement_with_current_unchanged_quarters():
    assert audit.classify_ttm_consistency(90.0, [30.0, 20.0, 25.0, 25.0], [[20.0], [], [], []]) == "proven_restatement"


def test_contract_does_not_infer_restatement_from_change_history_alone():
    assert audit.classify_ttm_consistency(90.0, [30.0, 20.0, 25.0, 25.0], [[18.0], [], [], []]) == "true_mismatch"
    assert audit.classify_ttm_consistency(90.0, [30.0, 20.0, 25.0, 25.0], [[], [], [], []]) == "unproven_no_history"


def test_contract_current_match_is_ok_even_with_history():
    assert audit.classify_ttm_consistency(100.0, [30.0, 20.0, 25.0, 25.0], [[20.0], [], [], []]) == "ok"


def test_build_plan_prefers_complete_cfs_and_only_returns_changes():
    financial = [("A", 2024, q, "CFS", q * 10.0) for q in range(1, 5)]
    valuations = [
        (1, "A", 2024, 4, 1.0, 90.0, 1_000_000.0 / 90.0, "CFS"),
        (2, "A", 2024, 4, 1.0, 100.0, 1_000_000.0, "CFS"),
    ]
    plan, stats = mod.build_plan(financial, valuations)
    assert [row["id"] for row in plan] == [1]
    assert plan[0]["new_ttm"] == 100.0 and plan[0]["new_basis"] == "CFS"
    assert stats["changed_rows"] == 1 and stats["noop_rows"] == 1
    assert stats["ttm_value_changed_rows"] == 1
    assert stats["ttm_filled_rows"] == 0 and stats["ttm_cleared_rows"] == 0


def test_build_plan_uses_ofs_only_when_the_whole_window_exists():
    financial = [("A", 2024, q, "CFS", 10.0) for q in range(2, 5)]
    financial += [("A", 2024, q, "OFS", 5.0) for q in range(1, 5)]
    plan, stats = mod.build_plan(financial, [(1, "A", 2024, 4, 2.0, None, None, None)])
    assert plan[0]["new_ttm"] == 20.0 and plan[0]["new_basis"] == "OFS"
    assert stats["ofs_basis_windows"] == 1


def test_conflicting_duplicate_quarter_invalidates_that_basis():
    financial = [("A", 2024, q, "CFS", 10.0) for q in range(1, 5)]
    financial.append(("A", 2024, 2, "CFS", 99.0))
    plan, stats = mod.build_plan(financial, [(1, "A", 2024, 4, 2.0, 40.0, 5_000_000.0, "CFS")])
    assert plan[0]["new_ttm"] is None and plan[0]["new_basis"] is None
    assert stats["conflicting_quarter_windows"] == 1


def test_contract_failure_scope_matches_current_basis_and_recent_years():
    financial = [("A", 2024, q, "CFS", 10.0) for q in range(1, 5)]
    financial += [("B", 2024, q, "OFS", 5.0) for q in range(1, 5)]
    valuations = [
        (1, "A", 2024, 4, 1.0, 40.0, 1.0, "CFS"),
        (2, "A", 2024, 4, 1.0, 38.0, 1.0, "CFS"),
        (3, "B", 2024, 4, 1.0, 20.0, 1.0, "CFS"),
        (4, "A", 2022, 4, 1.0, 39.0, 1.0, "CFS"),
        (5, "A", 2024, 4, 1.0, 39.0, None, "CFS"),
    ]
    assert mod.contract_failure_ids(financial, valuations, min_year=2023) == {2, 3}
    details = mod.contract_failure_details(financial, valuations, min_year=2023)
    assert details[2]["contract_class"] == "ttm_material_mismatch"
    assert details[3]["contract_class"] == "missing_current_basis_window"


def test_latest_contract_failure_scope_keeps_one_latest_row_per_stock():
    rows = [
        (1, "A", 2025, 4, 1.0), (2, "A", 2026, 1, 1.0),
        (3, "B", 2024, 4, 1.0), (4, "B", 2025, 1, 1.0),
    ]
    rows = [row + (40.0, 40.0) for row in rows]
    assert mod.latest_contract_failure_ids(rows, {1, 2, 3, 4}, 2024) == {2, 4}
    assert mod.latest_contract_failure_ids(rows, {1, 3}, 2024) == set()


def test_ids_file_reads_ids_and_ignores_comments(tmp_path):
    path = tmp_path / "ids.txt"
    path.write_text("1\n# source note\n2 # latest\n\n", encoding="utf-8")
    assert mod.read_ids_file(str(path)) == {1, 2}


def _verified(code, year, quarter, basis="CFS"):
    return (code, year, quarter, basis)


def test_safe_ttm_filter_excludes_fx_unverified_clear_and_high_risk_rows():
    rows = [
        {"id": 1, "stock_code": "FX", "year": 2024, "quarter": 4, "old_ttm": 100.0, "new_ttm": 110.0, "new_basis": "CFS"},
        {"id": 2, "stock_code": "OK", "year": 2024, "quarter": 4, "old_ttm": 100.0, "new_ttm": 110.0, "new_basis": "CFS"},
        {"id": 3, "stock_code": "MISS", "year": 2024, "quarter": 4, "old_ttm": 100.0, "new_ttm": 110.0, "new_basis": "CFS"},
        {"id": 4, "stock_code": "BIG", "year": 2024, "quarter": 4, "old_ttm": 100.0, "new_ttm": -650.0, "new_basis": "CFS"},
        {"id": 5, "stock_code": "CLEAR", "year": 2024, "quarter": 4, "old_ttm": 100.0, "new_ttm": None, "new_basis": None},
    ]
    verified = {_verified("OK", 2024, q) for q in range(1, 5)}
    verified |= {_verified("BIG", 2024, q) for q in range(1, 5)}
    verified |= {_verified("FX", 2024, q) for q in range(1, 5)}
    kept, stats = mod.filter_safe_ttm_plan(rows, {1, 2, 3, 4, 5}, {"FX"}, verified)
    assert [r["id"] for r in kept] == [2]
    assert stats == {
        "input_failure_rows": 5,
        "excluded_fx_rows": 1,
        "excluded_unverified_window_rows": 1,
        "excluded_clear_rows": 1,
        "excluded_high_risk_rows": 1,
        "excluded_q4_annual_mismatch_rows": 0,
        "eligible_q4_by_annual_rows": 0,
        "eligible_rows": 1,
    }


def test_safe_ttm_filter_can_include_high_risk_only_when_explicit():
    row = {"id": 1, "stock_code": "BIG", "year": 2024, "quarter": 4, "old_ttm": 100.0, "new_ttm": -650.0, "new_basis": "CFS"}
    verified = {_verified("BIG", 2024, q) for q in range(1, 5)}
    kept, stats = mod.filter_safe_ttm_plan([row], {1}, set(), verified, include_high_risk=True)
    assert [r["id"] for r in kept] == [1]
    assert stats["eligible_rows"] == 1


def test_quarter_keys_roll_back_across_fiscal_year():
    assert mod._quarter_keys(2025, 1) == {(2024, 2), (2024, 3), (2024, 4), (2025, 1)}


def test_q4_can_use_matching_verified_annual_value():
    row = {"id": 1, "stock_code": "A", "year": 2024, "quarter": 4,
           "old_ttm": 90.0, "new_ttm": 100.0, "new_basis": "CFS"}
    kept, stats = mod.filter_safe_ttm_plan(
        [row], {1}, set(), set(), {("A", 2024, "CFS"): 100.0}
    )
    assert [r["id"] for r in kept] == [1]
    assert stats["eligible_q4_by_annual_rows"] == 1


def test_q4_is_blocked_when_it_differs_from_verified_annual_value():
    row = {"id": 1, "stock_code": "A", "year": 2024, "quarter": 4,
           "old_ttm": 90.0, "new_ttm": 99.0, "new_basis": "CFS"}
    kept, stats = mod.filter_safe_ttm_plan(
        [row], {1}, set(), set(), {("A", 2024, "CFS"): 100.0}
    )
    assert kept == []
    assert stats["excluded_q4_annual_mismatch_rows"] == 1


def test_fnguide_rounded_agreement_keys_accept_only_within_half_eok():
    from scripts.add_valuation_history_per_ttm_20260925 import fnguide_rounded_agreement_keys
    fin = [("A", 2025, 1, "CFS", 361_286_053.0), ("A", 2025, 2, "CFS", 6_155_758_290.0), ("B", 2025, 1, "OFS", 10.0)]
    snap = [("A", 2025, 1, "CFS", 400_000_000.0), ("A", 2025, 2, "CFS", 6_784_000_000.0)]
    assert fnguide_rounded_agreement_keys(fin, snap) == {("A", 2025, 1, "CFS")}
