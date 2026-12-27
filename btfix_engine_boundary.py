"""Shared BT-FIX strategy-loader boundary.

The 162-cell runner loads a heterogeneous strategy catalogue.  This module is
the single adapter point: unsupported legacy wrapper kwargs are not dropped;
they are carried in a context consumed by the common simulator and order
executor.  The adapter is active only for the registered BT-FIX run-set.
"""
from __future__ import annotations

import contextvars
import inspect
import os
from functools import wraps
from contextlib import contextmanager
from typing import Any, Callable, Iterator
from btfix_runsets import is_allowed

BT_FIX_FLAGS = (
    "pit_financials", "adjusted_prices", "asof_mktcap", "pit_universe",
    "execution_contract", "survivorship_contract", "run_set_id", "run_set_member",
)
REQUIRED_TRUE_FLAGS = (
    "pit_financials", "adjusted_prices", "asof_mktcap", "pit_universe",
    "execution_contract", "survivorship_contract",
)

# Static classification for the RERUN-162 catalogue.  A strategy is runnable
# only when its data, survivorship, and fill path terminate in backtest_common.
# The evidence strings are deliberately file/line references so a new direct
# reader cannot be hidden behind a wrapper that merely accepts the flags.
STRATEGY_CLASSIFICATION = {
    "v1_value": {"kind": "shared_engine", "evidence": "backtest_strategies/v1.py:31 (_run_generic_backtest)"},
    "v5": {"kind": "shared_engine", "evidence": "backtest_strategies/v5.py:78 (_run_generic_backtest)"},
    "v10": {"kind": "shared_engine", "evidence": "backtest_strategies/v10.py:29 (_run_generic_backtest)"},
    "v11": {"kind": "shared_engine", "evidence": "backtest_strategies/v11.py:30 (_run_generic_backtest)"},
    "v_trend": {"kind": "shared_engine", "evidence": "backtest_strategies/v1.py:31 (_run_generic_backtest)"},
    "vbr": {"kind": "shared_engine", "evidence": "backtest_strategies/hidden_rev.py:108 (_run_generic_backtest)"},
    "composite": {"kind": "direct_path", "evidence": "backtest_strategies/composite.py:279 (own DB/event loop)"},
    "contract_momentum": {"kind": "shared_engine", "evidence": "backtest_strategies/contract_momentum.py:117 (_run_btfix_contract_momentum; P1-5/P1-6 boundaries)"},
    "deep_recovery": {"kind": "direct_path", "evidence": "backtest_strategies/deep_recovery.py:107 (own DB/event loop)"},
    "earnings_conviction": {"kind": "direct_path", "evidence": "backtest_strategies/earnings_conviction.py:136 (own DB/event loop)"},
    "earnings_supply_discovery": {"kind": "direct_path", "evidence": "backtest_strategies/earnings_supply_discovery.py:106 (own DB/event loop)"},
    "extreme_dd_volume": {"kind": "direct_path", "evidence": "backtest_strategies/extreme_dd_volume.py:120 (own DB/event loop)"},
    "golden_cross": {"kind": "direct_path", "evidence": "backtest_strategies/golden_cross.py:132 (own DB/event loop)"},
    "high_profit_compound": {"kind": "direct_path", "evidence": "backtest_strategies/high_profit_compound.py:68 (own DB/event loop)"},
    "low_base_breakout": {"kind": "direct_path", "evidence": "backtest_strategies/low_base_breakout.py:92 (own DB/event loop)"},
    "megatrend": {"kind": "direct_path", "evidence": "backtest_strategies/megatrend.py:180 (own DB/event loop)"},
    "minervini": {"kind": "direct_path", "evidence": "backtest_strategies/minervini_trend_template.py:165 (own KOSPI DB read)"},
    "moonshot_turnaround": {"kind": "direct_path", "evidence": "backtest_strategies/moonshot_turnaround.py:138 (own DB/event loop)"},
    "recovery": {"kind": "direct_path", "evidence": "backtest_strategies/recovery.py:146 (own DB/event loop)"},
    "regime_adaptive": {"kind": "direct_path", "evidence": "backtest_strategies/regime_adaptive.py:70 (own DB/event loop)"},
    "se_momentum": {"kind": "direct_path", "evidence": "backtest_strategies/se_momentum.py:112 (own DB/event loop)"},
    "sector_focus": {"kind": "direct_path", "evidence": "backtest_strategies/sector.py:220 (own DB/event loop)"},
    "turnaround": {"kind": "direct_path", "evidence": "backtest_strategies/turnaround.py:145 (own DB/event loop)"},
    "v12": {"kind": "direct_path", "evidence": "backtest_strategies/v12.py:594 (own DB/event loop)"},
    "v2": {"kind": "direct_path", "evidence": "backtest_strategies/v2.py:27 (_build_piotroski_map DB read)"},
    "v8": {"kind": "direct_path", "evidence": "backtest_strategies/v8.py:55/805 (own DB reads/event loop)"},
    "v4": {"kind": "direct_path", "evidence": "backtest_strategies/base.py:59 (own portfolio/DB path)"},
}


def classification(strategy: str) -> dict[str, str]:
    """Return the pre-reviewed static classification, failing closed."""
    try:
        return dict(STRATEGY_CLASSIFICATION[strategy])
    except KeyError as exc:
        raise ValueError(f"unclassified BT-FIX strategy: {strategy}") from exc


def read_only_mode() -> bool:
    """Whether a backtest primary connection must be read-only."""
    sink = os.environ.get("BT_FILE_SINK_DIR")
    run_set = os.environ.get("BT_RUN_SET_ID", "")
    return bool(sink) or is_allowed(run_set)
_CONTEXT: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "btfix_engine_contract", default=None
)


def enabled(run_set_id: Any) -> bool:
    # The 2026-11-16 BT-WIRE run-set is a successor to the rebase pilot.  Keep
    # the allow-list explicit so ordinary/legacy backtests do not inherit BT-FIX
    # semantics merely because they happen to pass similarly named kwargs.
    return is_allowed(run_set_id)


def current() -> dict[str, Any] | None:
    value = _CONTEXT.get()
    return dict(value) if value else None


def active_flags(explicit: dict[str, Any] | None = None) -> dict[str, Any]:
    """Merge explicit strategy flags with the active run-set contract.

    Direct-reader strategies use this at their data boundary.  Keeping the
    merge here prevents each reader from inventing its own BT-FIX defaults.
    """
    out = dict(explicit or {})
    active = current()
    if active:
        out.update(active)
    return out


def require_contract(strategy: str, explicit: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return the effective contract and fail closed on partial BT-FIX wiring.

    This is deliberately a data-boundary assertion, not a second set of
    strategy defaults.  Direct-reader strategies call it before opening their
    first connection, so a loader that bypasses the shared engine cannot run
    with a partial or legacy data contract.
    """
    flags = active_flags(explicit)
    if not enabled(flags.get("run_set_id")):
        return flags
    missing = [name for name in REQUIRED_TRUE_FLAGS if flags.get(name) is not True]
    if missing:
        raise ValueError(f"{strategy} BT-FIX contract missing required flags: {','.join(missing)}")
    if not flags.get("run_set_member"):
        raise ValueError(f"{strategy} BT-FIX contract missing run_set_member")
    return flags


def direct_reader(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Decorate a strategy that reads DB rows outside ``_run_generic_backtest``."""
    @wraps(fn)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        effective = require_contract(fn.__name__, kwargs)
        params = inspect.signature(fn).parameters
        accepts_kwargs = any(
            p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()
        )
        forwarded = dict(kwargs)
        for name in BT_FIX_FLAGS:
            if name in params or accepts_kwargs:
                forwarded[name] = effective[name]
        return fn(*args, **forwarded)
    return wrapped


@contextmanager
def contract(kwargs: dict[str, Any]) -> Iterator[dict[str, Any]]:
    run_set_id = kwargs.get("run_set_id")
    if not enabled(run_set_id):
        yield {}
        return
    required = {
        "pit_financials": True,
        "adjusted_prices": True,
        "asof_mktcap": True,
        "pit_universe": True,
        "execution_contract": True,
        "survivorship_contract": True,
        "run_set_id": run_set_id,
        "run_set_member": kwargs.get("run_set_member"),
    }
    token = _CONTEXT.set(required)
    try:
        yield dict(required)
    finally:
        _CONTEXT.reset(token)


def call(fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Any:
    """Call any strategy wrapper under the normalized BT-FIX contract."""
    supplied = dict(kwargs)
    with contract(supplied) as forced:
        if forced:
            require_contract(getattr(fn, "__name__", "strategy_wrapper"), forced)
        params = inspect.signature(fn).parameters
        accepts_kwargs = any(
            p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()
        )
        forwarded = dict(kwargs)
        for name, value in forced.items():
            if name in params or accepts_kwargs:
                forwarded[name] = value
        # Legacy wrappers do not declare the contract kwargs.  Their direct
        # reads still see the context, while modern wrappers receive explicit
        # values as ordinary kwargs.
        for name in BT_FIX_FLAGS:
            if name not in params and not accepts_kwargs:
                forwarded.pop(name, None)
        return fn(*args, **forwarded)


def merge_engine_kwargs(values: dict[str, Any]) -> dict[str, Any]:
    """Apply the active contract at a shared engine boundary."""
    active = current()
    if not active:
        return values
    out = dict(values)
    out.update(active)
    return out


def execute_order(sd: dict[str, Any], index: int, side: str, *,
                  previous_close: float | None = None,
                  requested_qty: int | None = None,
                  trade_date: str | None = None,
                  mkt_cap_억: float = 500,
                  execution_stats: dict[str, Any] | None = None) -> dict[str, Any]:
    """Shared fill boundary for direct-reader strategy engines.

    The generic engine owns this policy; direct readers must call this adapter
    instead of selecting an open and subtracting cash themselves.  Legacy
    calls retain the historical helper behavior, while BT-FIX always enables
    P1-5 through ``common_execute_order``.
    """
    from backtest_common import common_execute_order
    active = current()
    return common_execute_order(
        sd, index, side, previous_close, False,
        price_limit=True, halt=True, participation=True, costs=True,
        execution_stats=execution_stats,
        execution_contract=bool(active), requested_qty=requested_qty,
        trade_date=trade_date, mkt_cap_억=mkt_cap_억,
    )


def load_survivorship_contract(conn: Any, stock_codes: list[str],
                               start_date: str, end_date: str) -> dict[str, Any]:
    """Load P1-6 terminal/restriction evidence at a direct-reader boundary."""
    if not current():
        return {"events": {}, "restrictions": []}
    from btfix_p1_6 import load_events, load_restriction_events
    return {
        "events": load_events(conn, stock_codes, start_date, end_date),
        "restrictions": load_restriction_events(conn, stock_codes, start_date, end_date),
    }
