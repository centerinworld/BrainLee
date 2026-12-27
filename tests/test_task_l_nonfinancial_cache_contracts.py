"""Offline contracts for Task L's non-financial endpoint caches."""

import ast
from pathlib import Path
from types import SimpleNamespace

from endpoint_swr_cache import SWRCache
import endpoint_swr_cache as swr_module
from routes import task_approvals


ROOT = Path(__file__).resolve().parents[1]


def _function(path, name):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    return next(node for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name)


def test_task_l_routes_have_bounded_cache_ttls():
    tags = _function("routes/stock_analysis_rs.py", "get_tag_theme_composition")
    decorator = next(d for d in tags.decorator_list
                     if isinstance(d, ast.Call) and isinstance(d.func, ast.Name)
                     and d.func.id == "swr_endpoint")
    assert ast.literal_eval(decorator.args[0]) == ("stock-analysis-rs", "theme-composition-tags")
    assert ast.literal_eval(decorator.args[1]) == 180

    source = (ROOT / "routes/task_approvals.py").read_text(encoding="utf-8")
    assert '"task-approvals", "pending", _CACHE_VERSION' in source
    assert '"task-approvals", "ledger", _CACHE_VERSION, task_key, bounded_limit' in source
    assert "registry.pending_tasks, 5" in source
    assert "return endpoint_swr_cache.get(key, compute, 5)" in source


def test_approval_write_bumps_generation_and_invalidates_cached_reads(monkeypatch):
    cache = SWRCache(max_entries=8)
    monkeypatch.setattr(swr_module, "endpoint_swr_cache", cache)
    monkeypatch.setattr(task_approvals, "endpoint_swr_cache", cache)
    monkeypatch.setattr(task_approvals.registry, "record_decision", lambda **kwargs: {"ok": True})
    before = task_approvals._CACHE_VERSION
    result = task_approvals._decide("approve", SimpleNamespace(
        task_key="task", approved_by="human", audit_note="sufficient reason", confirm=True))
    assert result == {"ok": True}
    assert task_approvals._CACHE_VERSION == before + 1

