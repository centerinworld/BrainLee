import ast
from pathlib import Path

import pytest


MAIN = Path(__file__).resolve().parents[1] / "main.py"


def _warm_cache_function():
    tree = ast.parse(MAIN.read_text(encoding="utf-8"), filename=str(MAIN))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_warm_cache":
            return node
    raise AssertionError("startup _warm_cache function not found")


def _surge_drop_loops():
    node = _warm_cache_function()
    return [
        item
        for item in node.body
        if isinstance(item, ast.For)
        and isinstance(item.target, ast.Name)
        and item.target.id == "warm_fn"
        and any(isinstance(child, ast.Lambda) for child in ast.walk(item.iter))
    ]


def _lambda_calls(loop):
    calls = []
    for lambda_node in [n for n in ast.walk(loop.iter) if isinstance(n, ast.Lambda)]:
        calls.extend(n for n in ast.walk(lambda_node.body) if isinstance(n, ast.Call))
    return calls


def _handler_call(loop, handler):
    matches = []
    for call in _lambda_calls(loop):
        if isinstance(call.func, ast.Attribute) and call.func.attr == handler:
            matches.append(call)
    assert len(matches) == 1, f"expected one {handler} warmup call"
    return matches[0]


def _keyword_values(call):
    return {keyword.arg: ast.literal_eval(keyword.value) for keyword in call.keywords}


def test_surge_drop_cold_endpoints_are_after_delay_and_use_frontend_defaults():
    loops = _surge_drop_loops()
    assert len(loops) == 2, "expected existing warmups plus a separate expensive loop"

    warm_node = _warm_cache_function()
    expensive_loop = loops[-1]
    expensive_index = next(
        index for index, item in enumerate(warm_node.body)
        if isinstance(item, ast.For)
        and any(
            isinstance(call.func, ast.Attribute) and call.func.attr == "get_backtest"
            for call in _lambda_calls(item)
        )
    )
    assert isinstance(warm_node.body[expensive_index - 1], ast.Expr)
    delay = warm_node.body[expensive_index - 1].value
    assert isinstance(delay, ast.Call)
    assert isinstance(delay.func, ast.Attribute) and delay.func.attr == "sleep"
    assert ast.literal_eval(delay.args[0]) == 1

    assert _keyword_values(_handler_call(expensive_loop, "get_backtest")) == {
        "start": None, "end": None, "lookback_sessions": 120,
        "min_runup_pct": 40, "min_crash_pct": 10, "hold_days": 10,
        "round_trip_cost_bps": 0, "risk_managed": False,
    }
    assert _keyword_values(_handler_call(expensive_loop, "compare_strategies")) == {
        "start": None, "end": None, "min_crash_pct": 10, "hold_days": 10,
    }
    assert _keyword_values(_handler_call(expensive_loop, "walk_forward")) == {
        "start": None, "end": None, "min_crash_pct": 10, "hold_days": 10,
    }
    assert _keyword_values(_handler_call(expensive_loop, "operational_backtest")) == {
        "start": None, "end": None, "hold_days": 10,
        "round_trip_cost_bps": 50, "max_positions": 10,
    }


def test_expensive_warmup_loop_keeps_each_endpoint_failure_isolated():
    loop = _surge_drop_loops()[-1]
    try_blocks = [node for node in loop.body if isinstance(node, ast.Try)]
    assert len(try_blocks) == 1
    assert len(try_blocks[0].handlers) == 1
    assert isinstance(try_blocks[0].handlers[0].type, ast.Name)
    assert try_blocks[0].handlers[0].type.id == "Exception"


@pytest.mark.parametrize(
    ("handler_name", "compute_name", "defaults", "changed"),
    [
        (
            "get_backtest", "_compute_get_backtest",
            {"start": None, "end": None, "lookback_sessions": 120, "min_runup_pct": 40,
             "min_crash_pct": 10, "hold_days": 10, "round_trip_cost_bps": 0, "risk_managed": False},
            {"hold_days": 11},
        ),
        (
            "compare_strategies", "_compute_compare_strategies",
            {"start": None, "end": None, "min_crash_pct": 10, "hold_days": 10},
            {"hold_days": 11},
        ),
        (
            "walk_forward", "_compute_walk_forward",
            {"start": None, "end": None, "min_crash_pct": 10, "hold_days": 10},
            {"hold_days": 11},
        ),
        (
            "operational_backtest", "_compute_operational_backtest",
            {"start": None, "end": None, "hold_days": 10, "round_trip_cost_bps": 50, "max_positions": 10},
            {"max_positions": 11},
        ),
    ],
)
def test_expensive_handlers_cache_frontend_defaults_and_split_effective_args(
    monkeypatch, handler_name, compute_name, defaults, changed
):
    import routes.surge_drop as surge_drop
    from endpoint_swr_cache import SWRCache

    calls = []

    def fake_compute(**kwargs):
        calls.append(kwargs)
        return {"computed": len(calls), "args": kwargs}

    monkeypatch.setattr(surge_drop, "endpoint_swr_cache", SWRCache())
    monkeypatch.setattr(surge_drop, compute_name, fake_compute)
    handler = getattr(surge_drop, handler_name)
    warm_defaults = _keyword_values(_handler_call(_surge_drop_loops()[-1], handler_name))
    assert warm_defaults == defaults

    first = handler(**defaults)
    second = handler(**defaults)
    assert first == second
    assert len(calls) == 1

    changed_args = {**defaults, **changed}
    assert handler(**changed_args)["computed"] == 2
    assert len(calls) == 2

    # The startup warm-up passes these explicit values, matching the frontend's
    # omitted-parameter defaults and therefore the same cache key.
    assert len(surge_drop.endpoint_swr_cache._items) == 2
