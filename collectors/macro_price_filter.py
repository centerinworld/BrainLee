"""Small, side-effect-free filters for macro prices entering price_history.

The implementation lives in the shared :mod:`weekend_write_guard` module so the
realtime path, the collector dict rows and the DB-cursor boundary cannot drift
apart.  ``WEEKEND_TRADING_SYMBOLS`` stays a module global here because existing
tests monkeypatch it and expect the filter to observe the patch.
"""

from __future__ import annotations

from weekend_write_guard import WEEKEND_TRADING_SYMBOLS, filter_price_rows

"""Symbols whose venue trades on Saturday/Sunday.

The current macro universe contains no weekend-trading instruments.  If a
crypto or other weekend market is added, put its exact Yahoo symbol here and
pass the symbol to :func:`drop_weekend_macro_rows`; ordinary macro/FX/futures
symbols remain weekday-only by default.

This is a backward-compatible re-export of
:data:`weekend_write_guard.WEEKEND_TRADING_SYMBOLS` so there is one canonical
allowlist.  Tests monkeypatch this module attribute; the function below reads
it at call time.
"""


def drop_weekend_macro_rows(prices: list, symbol: str | None = None) -> list:
    """Keep weekday rows, except for explicitly allowlisted symbols.

    Yahoo can return Saturday/Sunday FX snapshots (notably USDKRW=X). They
    must not become domestic ``price_history.MAX(date)`` candidates.
    """
    return filter_price_rows(prices, symbol, weekend_symbols=WEEKEND_TRADING_SYMBOLS)
