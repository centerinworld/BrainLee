"""Regression coverage for startup write-gate schema failures."""

import ast
from pathlib import Path
from unittest.mock import Mock


def _load_startup_event():
    source = (Path(__file__).parents[1] / "main.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    function = next(node for node in tree.body if isinstance(node, ast.AsyncFunctionDef)
                    and node.name == "startup_event")
    function.decorator_list = []
    namespace = {
        "logger": Mock(),
        "connect_primary_db": Mock(),
        "_wg_ensure_schema": Mock(),
        "_scheduler": Mock(),
        "_th": Mock(),
        "_tm": Mock(),
        "_run_screener_precompute": Mock(),
    }
    exec(compile(ast.Module(body=[function], type_ignores=[]), "main.py", "exec"), namespace)
    return namespace["startup_event"], namespace


def test_startup_event_continues_when_write_gate_schema_fails(monkeypatch):
    startup_event, namespace = _load_startup_event()
    conn = Mock()
    namespace["connect_primary_db"].return_value = conn
    namespace["_wg_ensure_schema"].side_effect = RuntimeError("lock timeout")

    notifier_load = Mock()
    metrics_start = Mock()
    monkeypatch.setitem(__import__("sys").modules, "notifier", Mock(load_history=notifier_load))
    monkeypatch.setitem(
        __import__("sys").modules,
        "write_protection",
        Mock(start_periodic_write_protection_metrics=metrics_start),
    )

    import asyncio
    asyncio.run(startup_event())

    conn.close.assert_called_once_with()
    notifier_load.assert_called_once_with()
    metrics_start.assert_called_once_with()
    namespace["_scheduler"].start.assert_called_once_with()
    namespace["logger"].warning.assert_called_once()
