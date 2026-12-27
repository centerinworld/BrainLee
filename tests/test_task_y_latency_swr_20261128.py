"""Offline contracts for Task Y's read-only latency caches."""

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _function(path: str, name: str):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"), filename=path)
    return next(node for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == name)


def _swr_decorator(path: str, name: str):
    node = _function(path, name)
    return next(d for d in node.decorator_list
                if isinstance(d, ast.Call)
                and isinstance(d.func, ast.Name)
                and d.func.id == "swr_endpoint")


def test_task_y_read_only_routes_have_expected_swr_ttls():
    cases = [
        ("main.py", "get_db_stats", ("dashboard-stats",), 60),
        ("routes/backtest.py", "get_strategy_research_summary",
         ("backtest", "strategy-research", "summary"), 300),
        ("routes/strategy_data_lab.py", "get_strategy_data_lab",
         ("strategy-data-lab", "overview"), 300),
    ]
    for path, name, key, ttl in cases:
        decorator = _swr_decorator(path, name)
        assert ast.literal_eval(decorator.args[0]) == key
        assert ast.literal_eval(decorator.args[1]) == ttl



def test_startup_warms_only_the_cheap_strategy_data_lab_cache():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    assert '"routes.strategy_data_lab"' in source
    assert "get_strategy_data_lab" in source
    # 2026-11-29: strategy research summary (first call ~10s) is warmed too, but only inside the
    # deferred/serialized startup warm-up (after the delay, memory guard, gap), never on the request path.
    assert "get_strategy_research_summary" in source[source.index("def _warm_cache"):source.index("@app.on_event(\"shutdown\")")]
