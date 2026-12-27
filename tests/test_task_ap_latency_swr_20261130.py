"""Offline contract tests for AP's slow non-financial GET endpoint caches."""

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _function(path: str, name: str):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"), filename=path)
    return next(
        node for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == name
    )


def _swr_decorator(path: str, name: str):
    node = _function(path, name)
    return next(
        decorator for decorator in node.decorator_list
        if isinstance(decorator, ast.Call)
        and isinstance(decorator.func, ast.Name)
        and decorator.func.id == "swr_endpoint"
    )


def test_slow_get_endpoints_have_bounded_swr_ttls():
    cases = [
        ("main.py", "get_db_stats", ("dashboard-stats",), 60),
        ("routes/trend.py", "get_trend_holdings", ("trend", "holdings"), 30),
        ("routes/trend.py", "get_virtual_performance", ("trend", "performance"), 30),
        (
            "routes/backtest.py",
            "get_strategy_center_audit",
            ("backtest", "strategy-center-audit"),
            300,
        ),
    ]
    for path, name, key, ttl in cases:
        decorator = _swr_decorator(path, name)
        assert ast.literal_eval(decorator.args[0]) == key
        assert ast.literal_eval(decorator.args[1]) == ttl


def test_trend_holdings_cache_key_has_no_unused_request_scoped_dependency():
    node = _function("routes/trend.py", "get_trend_holdings")
    assert all(
        not (
            isinstance(argument, ast.arg)
            and argument.arg == "db"
        )
        for argument in node.args.args + node.args.kwonlyargs
    )


def test_hub_status_keeps_probe_specific_short_cache_and_stale_grace():
    source = (ROOT / "routes/hub.py").read_text(encoding="utf-8")
    assert "TTL = 15.0" in source
    assert "STALE_GRACE = 120.0" in source
    assert "_with_flap_suppression" in source


def test_strategy_center_audit_is_in_deferred_startup_warmup():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    warmup = source[source.index("def _warm_cache"):source.index('@app.on_event("shutdown")')]
    assert '"routes.backtest", fromlist=["get_strategy_center_audit"]' in warmup
    assert "get_strategy_center_audit()" in warmup

