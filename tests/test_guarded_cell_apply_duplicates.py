import importlib.util
from pathlib import Path


SCRIPT = Path(__file__).parents[1] / "scripts/ops/guarded_cell_apply.py"
spec = importlib.util.spec_from_file_location("guarded_cell_apply", SCRIPT)
guarded = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guarded)


def row(op="UPDATE_GUARDED", table="financial_data", row_id="727182", field="total_equity"):
    return {"op": op, "table": table, "row_id": row_id, "field": field}


def test_duplicate_update_keys_are_rejected():
    _, problems, _ = guarded.validate([row(), row()])
    assert any("duplicate row_id/field" in problem for problem in problems)


def test_distinct_update_keys_keep_existing_behavior():
    _, problems, _ = guarded.validate([row(row_id="1"), row(row_id="2")])
    assert problems == []


def test_delete_conflicts_with_any_other_row_for_same_row_id():
    _, problems, _ = guarded.validate([
        row(op="DELETE_GUARDED", field="*"),
        row(row_id="727182", field="revenue"),
    ])
    assert any("DELETE_GUARDED row 1 conflicts with row 2" in problem for problem in problems)
