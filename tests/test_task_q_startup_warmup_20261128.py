"""Offline contract tests for Task Q startup warm-ups."""

import ast
import pathlib


MAIN = pathlib.Path(__file__).resolve().parents[1] / "main.py"


def _warm_cache_function() -> ast.FunctionDef:
    tree = ast.parse(MAIN.read_text(encoding="utf-8"), filename=str(MAIN))
    return next(node for node in ast.walk(tree)
                if isinstance(node, ast.FunctionDef) and node.name == "_warm_cache")


def _warmup_loop() -> ast.For:
    return next(node for node in _warm_cache_function().body
                if isinstance(node, ast.For)
                and isinstance(node.target, ast.Name)
                and node.target.id == "warm_fn")


def _lambda_calls(loop: ast.For) -> list[ast.Call]:
    calls = []
    for lambda_node in ast.walk(loop.iter):
        if isinstance(lambda_node, ast.Lambda):
            calls.extend(node for node in ast.walk(lambda_node.body)
                         if isinstance(node, ast.Call))
    return calls


def test_nonfinancial_startup_warmups_call_the_route_handlers():
    calls = _lambda_calls(_warmup_loop())
    assert any(
        isinstance(call.func, ast.Subscript)
        and isinstance(call.func.value, ast.Call)
        and isinstance(call.func.value.func, ast.Name)
        and call.func.value.func.id == "globals"
        and isinstance(call.func.slice, ast.Constant)
        and call.func.slice.value == "get_db_stats"
        for call in calls
    )
    imported_handlers = {
        (call.func.attr, next(keyword.value.elts[0].value
                              for keyword in call.func.value.keywords
                              if keyword.arg == "fromlist"))
        for call in calls
        if isinstance(call.func, ast.Attribute)
        and isinstance(call.func.value, ast.Call)
        and isinstance(call.func.value.func, ast.Name)
        and call.func.value.func.id == "__import__"
        and any(keyword.arg == "fromlist"
                and isinstance(keyword.value, ast.List)
                and keyword.value.elts
                and isinstance(keyword.value.elts[0], ast.Constant)
                for keyword in call.func.value.keywords)
    }
    assert ("get_dashboard", "get_dashboard") in imported_handlers
    assert ("get_report_sectors", "get_report_sectors") in imported_handlers


def test_nonfinancial_warmups_are_in_the_guarded_sequential_loop():
    loop = _warmup_loop()
    assert any(isinstance(node, ast.If)
               and any(isinstance(call, ast.Call)
                       and isinstance(call.func, ast.Name)
                       and call.func.id == "_startup_memory_guard"
                       for call in ast.walk(node))
               for node in loop.body)
    assert any(isinstance(call, ast.Call)
               and isinstance(call.func, ast.Attribute)
               and call.func.attr == "sleep"
               for call in ast.walk(loop))
