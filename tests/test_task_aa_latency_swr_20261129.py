"""Offline contracts for Task AA's read-only latency caches."""

import ast
from pathlib import Path

import endpoint_swr_cache as swr_module
from endpoint_swr_cache import SWRCache


ROOT = Path(__file__).resolve().parents[1]


CASES = [
    ("routes/backtest.py", "get_strategy_center_audit", ("backtest", "strategy-center-audit")),
    ("routes/backtest.py", "get_experiment_ledger", ("backtest", "experiment-ledger")),
    ("routes/backtest.py", "get_strategy_research_summary", ("backtest", "strategy-research", "summary")),
    ("routes/strategy_data_lab.py", "get_strategy_data_lab", ("strategy-data-lab", "overview")),
]


def _function(path, name):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"), filename=path)
    return next(node for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == name)


def test_task_aa_read_only_routes_use_300_second_swr():
    for path, name, key in CASES:
        node = _function(path, name)
        decorator = next(d for d in node.decorator_list
                         if isinstance(d, ast.Call)
                         and isinstance(d.func, ast.Name)
                         and d.func.id == "swr_endpoint")
        assert ast.literal_eval(decorator.args[0]) == key
        assert ast.literal_eval(decorator.args[1]) == 300


def test_task_aa_swr_key_includes_all_query_kwargs(monkeypatch):
    cache = SWRCache()
    monkeypatch.setattr(swr_module, "endpoint_swr_cache", cache)
    calls = []

    @swr_module.swr_endpoint(("task-aa", "query"), 300)
    def compute(*, limit=10, strategy_key=None):
        calls.append((limit, strategy_key))
        return {"limit": limit, "strategy_key": strategy_key}

    assert compute(limit=10, strategy_key="a") == {"limit": 10, "strategy_key": "a"}
    assert compute(limit=10, strategy_key="b") == {"limit": 10, "strategy_key": "b"}
    assert compute(limit=10, strategy_key="a") == {"limit": 10, "strategy_key": "a"}
    assert calls == [(10, "a"), (10, "b")]
    assert len(cache._items) == 2
