import importlib.util
from pathlib import Path


SCRIPT = Path(__file__).parents[1] / "scripts" / "add_valuation_history_per_ttm_20260925.py"
spec = importlib.util.spec_from_file_location("ttm_writer", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def test_missing_single_basis_window_has_reason_and_null_values():
    financial = [("000001", 2026, 1, "CFS", 10.0)]
    valuation = [(7, "000001", 2026, 1, 1000.0, 25.0, 40.0, "CFS", None)]
    plan, _ = mod.build_plan(financial, valuation)
    assert plan[0]["new_ttm"] is None
    assert plan[0]["new_per"] is None
    assert plan[0]["new_basis"] is None
    assert plan[0]["new_reason"] == "no_single_basis_4q_window"


def test_writer_persists_reason_and_guards_old_reason():
    source = SCRIPT.read_text()
    assert "ADD COLUMN IF NOT EXISTS ttm_reason TEXT DEFAULT NULL" in source
    assert "SET ttm_net_income=?,per_ttm=?,ttm_basis=?,ttm_reason=?" in source
    assert "AND ttm_reason IS NOT DISTINCT FROM ?" in source
    assert 'readback_columns = "id,ttm_net_income,per_ttm,ttm_basis"' in source
    assert '(",ttm_reason" if has_ttm_reason else "")' in source


def test_build_plan_accepts_five_column_current_schema_rows():
    financial = [("A", 2024, q, "CFS", 10.0) for q in range(1, 5)]
    plan, _ = mod.build_plan(financial, [(1, "A", 2024, 4, 1.0)])
    assert plan[0]["old_ttm"] is None
    assert plan[0]["new_ttm"] == 40.0


def test_build_plan_accepts_eight_column_rows():
    financial = [("A", 2024, q, "CFS", 10.0) for q in range(1, 5)]
    plan, _ = mod.build_plan(financial, [(1, "A", 2024, 4, 1.0, None, None, None)])
    assert plan[0]["old_reason"] is None


def test_build_plan_accepts_nine_column_rows():
    financial = [("A", 2024, q, "CFS", 10.0) for q in range(1, 5)]
    plan, _ = mod.build_plan(financial, [(1, "A", 2024, 4, 1.0, 40.0, 2.5, "CFS", "kept")])
    assert plan[0]["old_reason"] == "kept"
    assert plan[0]["new_ttm"] == 40.0


def test_contract_failure_details_accepts_both_optional_reason_row_shapes():
    financial = [("A", 2024, q, "CFS", float(q * 10)) for q in range(1, 5)]
    rows = [
        (1, "A", 2024, 4, 1.0, 90.0, 1.0, "CFS"),
        (2, "A", 2024, 4, 1.0, 90.0, 1.0, "CFS", "kept"),
    ]
    details = mod.contract_failure_details(financial, rows, min_year=2023)
    assert details[1]["current_basis_sum"] == 100.0
    assert details[2]["current_basis_sum"] == 100.0
    assert details[1]["contract_class"] == details[2]["contract_class"] == "ttm_material_mismatch"


def test_safety_filter_returns_excluded_rows_with_reason():
    item = {"id": 1, "stock_code": "FX", "year": 2024, "quarter": 4,
            "new_ttm": 40.0, "new_basis": "CFS", "old_ttm": 40.0}
    kept, stats, excluded = mod.filter_safe_ttm_plan(
        [item], {1}, {"FX"}, set(), return_excluded=True
    )
    assert kept == []
    assert stats["excluded_fx_rows"] == 1
    assert excluded[0]["id"] == 1
    assert excluded[0]["excluded_reason"] == "excluded_fx_rows"
