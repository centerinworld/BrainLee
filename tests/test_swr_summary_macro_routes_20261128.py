"""Offline contract tests for the two slow read-only endpoint wrappers."""

import ast
import pathlib
import threading
import time

from endpoint_swr_cache import SWRCache


ROOT = pathlib.Path(__file__).resolve().parents[1]


def _function_source(path: str, name: str) -> ast.FunctionDef:
    tree = ast.parse((ROOT / path).read_text())
    return next(node for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == name)


def _assert_swr_wrapper(path: str, name: str, key: str, ttl: int, compute: str):
    node = _function_source(path, name)
    calls = [node_ for node_ in ast.walk(node)
             if isinstance(node_, ast.Call)
             and isinstance(node_.func, ast.Attribute)
             and node_.func.attr == "get"]
    assert any(
        ast.literal_eval(call.args[0].elts[0]) == key
        and ast.literal_eval(next(keyword.value for keyword in call.keywords
                                   if keyword.arg == "ttl")) == ttl
        and isinstance(call.args[1], ast.Name)
        and call.args[1].id == compute
        for call in calls
        if call.args and isinstance(call.args[0], ast.Tuple)
    )


def test_slow_routes_use_deduplicated_swr_wrappers():
    _assert_swr_wrapper(
        "routes/us_virtual_trading.py",
        "combined_virtual_summary",
        "us-virtual-combined-summary",
        60,
        "_compute_combined_virtual_summary",
    )
    _assert_swr_wrapper(
        "main.py",
        "get_realtime_macro",
        "realtime-macro",
        300,
        "_compute_realtime_macro",
    )


def test_swr_route_shape_is_stale_immediate_and_refreshes_once():
    cache = SWRCache()
    stale = {"index": {"KOSPI": {"value": 1}}, "total": {"equity_krw": 10}}
    fresh = {"index": {"KOSPI": {"value": 2}}, "total": {"equity_krw": 20}}
    started = threading.Event()
    release = threading.Event()
    calls = []

    def compute():
        calls.append(1)
        started.set()
        assert release.wait(2)
        return fresh

    assert cache.get("summary", lambda: stale, 60) == stale
    assert cache.get("summary", compute, 0) == stale
    assert cache.get("summary", compute, 0) == stale
    assert started.wait(1)
    release.set()
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        if cache.get("summary", compute, 60) == fresh:
            break
        time.sleep(0.01)
    assert cache.get("summary", compute, 60) == fresh
    assert calls == [1]

