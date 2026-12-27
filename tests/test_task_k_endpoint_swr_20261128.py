"""Offline contracts for Task K's non-financial endpoint SWR wrappers."""

import ast
import pathlib

from endpoint_swr_cache import SWRCache
import endpoint_swr_cache as swr_module


ROOT = pathlib.Path(__file__).resolve().parents[1]


CASES = [
    ("routes/global_macro.py", "get_dashboard", ("global-macro", "dashboard"), 300),
    ("routes/global_macro.py", "get_roadmap", ("global-macro", "roadmap"), 900),
    ("routes/global_macro.py", "get_stats", ("global-macro", "stats"), 300),
    ("routes/telegram.py", "get_daily_mentions", ("telegram-mentions", "daily"), 300),
    ("routes/telegram.py", "get_weekly_mentions", ("telegram-mentions", "weekly"), 300),
    ("routes/telegram.py", "get_monthly_mentions", ("telegram-mentions", "monthly"), 300),
    ("routes/reports.py", "get_report_sectors", ("reports", "sectors"), 600),
    ("routes/antigravity_status.py", "get_full_monitoring_status", ("antigravity", "monitoring-status"), 15),
    ("routes/company_intelligence.py", "get_cherry_family_status", ("company-intelligence", "cherry-family-status"), 300),
]


def _function(path, name):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    return next(node for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == name)


def test_task_k_routes_use_fixed_bounded_swr_keys():
    for path, name, key, ttl in CASES:
        node = _function(path, name)
        decorator = next(d for d in node.decorator_list
                         if isinstance(d, ast.Call)
                         and isinstance(d.func, ast.Name)
                         and d.func.id == "swr_endpoint")
        assert ast.literal_eval(decorator.args[0]) == key
        assert ast.literal_eval(decorator.args[1]) == ttl


def test_swr_endpoint_returns_cached_copy_and_only_computes_once(monkeypatch):
    cache = SWRCache(max_entries=2)
    monkeypatch.setattr(swr_module, "endpoint_swr_cache", cache)
    calls = []

    @swr_module.swr_endpoint(("task-k", "fixed"), 60)
    def compute():
        calls.append(1)
        return {"items": [1]}

    first = compute()
    first["items"].append(2)
    second = compute()

    assert second == {"items": [1]}
    assert calls == [1]
    assert list(cache._items) == [("task-k", "fixed")]

