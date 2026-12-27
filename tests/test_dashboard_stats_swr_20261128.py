"""Offline contract tests for the dashboard stats SWR wrapper."""

import ast
import pathlib


MAIN = pathlib.Path(__file__).resolve().parents[1] / "main.py"


def _function(name: str) -> ast.FunctionDef:
    tree = ast.parse(MAIN.read_text(encoding="utf-8"))
    return next(node for node in ast.walk(tree)
                if isinstance(node, ast.FunctionDef) and node.name == name)


def test_dashboard_stats_uses_swr_for_60_seconds():
    node = _function("get_db_stats")
    assert not node.args.args

    calls = [call for call in ast.walk(node)
             if isinstance(call, ast.Call)
             and isinstance(call.func, ast.Attribute)
             and call.func.attr == "get"]
    assert any(
        ast.literal_eval(call.args[0].elts[0]) == "dashboard-stats"
        and isinstance(call.args[1], ast.Name)
        and call.args[1].id == "_compute_db_stats"
        and ast.literal_eval(next(keyword.value for keyword in call.keywords
                                  if keyword.arg == "ttl")) == 60
        for call in calls
        if len(call.args) >= 2
        and isinstance(call.args[0], ast.Tuple)
    )


def test_dashboard_stats_compute_opens_and_closes_its_own_session():
    node = _function("_compute_db_stats")
    assert any(
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Name)
        and call.func.id == "_SessionLocal"
        for call in ast.walk(node)
    )
    assert any(
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and call.func.attr == "close"
        for call in ast.walk(node)
    )
    assert any(isinstance(child, ast.Try) and child.finalbody for child in node.body)
