"""Scheduled, bounded KIS order-book collection.

The collector remains the only writer.  This module only supplies the
schedule, a small watchlist universe, and the existing authenticated KIS
request function.
"""

from __future__ import annotations

import logging
import os
import time
from datetime import date, datetime
from typing import Any, Callable

from db_utils import connect_stock_db

from .kis_orderbook_daily import UniverseItem, collect_many, load_universe

logger = logging.getLogger(__name__)

JOB_NAME = "KIS호가수집"
DEFAULT_UNIVERSE_CAP = 20
DEFAULT_REQUEST_INTERVAL = 1.1
MARKET_OPEN = (9, 0)
MARKET_CLOSE = (15, 30)


def is_market_window(now: datetime, trading_day: Callable[[date], bool]) -> bool:
    """Return whether an order-book poll is allowed right now."""
    return trading_day(now.date()) and (MARKET_OPEN <= (now.hour, now.minute) < MARKET_CLOSE)


def _watchlist_items(conn: Any, asof: str, cap: int) -> list[UniverseItem]:
    """Load at most ``cap`` reproducible universe rows from the watchlist."""
    items = load_universe(conn, asof)
    wanted = {str(row[0]) for row in conn.execute(
        "SELECT DISTINCT stock_code FROM watchlist WHERE stock_code IS NOT NULL AND stock_code <> ''"
    ).fetchall()}
    return [item for item in items if item.stock_code in wanted][:max(0, int(cap))]


def run_once(
    *,
    now: datetime | None = None,
    conn: Any | None = None,
    items: list[UniverseItem] | None = None,
    request: Callable[[str], dict[str, Any]] | None = None,
    raw_root: Any | None = None,
    cap: int = DEFAULT_UNIVERSE_CAP,
    request_interval: float = DEFAULT_REQUEST_INTERVAL,
    sleep: Callable[[float], None] = time.sleep,
    stop_event: Any | None = None,
    trading_day: Callable[[date], bool] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Run one bounded poll; ``dry_run`` is explicit and never implied."""
    from scheduler import is_kr_trading_day

    now = now or datetime.now()
    trading_day = trading_day or is_kr_trading_day
    if not is_market_window(now, trading_day):
        return {"skipped": True, "reason": "outside_market_window"}

    owned_conn = conn is None
    if owned_conn:
        conn = connect_stock_db(timeout=30)
    try:
        target_date = now.date().isoformat()
        selected = items if items is not None else _watchlist_items(conn, target_date, cap)
        if request is None:
            from kis_client import kis_client
            request = lambda code: {"orderbook": kis_client.get_orderbook(code) or {}}
        kwargs: dict[str, Any] = {"conn": conn, "dry_run": dry_run, "run_id": f"kis_orderbook_{target_date}_watchlist"}
        if raw_root is not None:
            kwargs["raw_root"] = raw_root
        result: dict[str, Any] = {
            "run_id": kwargs["run_id"],
            "target_date": target_date,
            "universe_count": len(selected),
            "complete": 0,
            "incomplete": 0,
            "retryable_failure": 0,
            "permanent_failure": 0,
            "failures": 0,
            "results": [],
        }
        for index, item in enumerate(selected):
            if stop_event is not None and stop_event.is_set():
                break
            try:
                one = collect_many([item], target_date, request, **kwargs)
            except Exception:
                result["failures"] += 1
                logger.exception("[%s] symbol collection failed: %s", JOB_NAME, item.stock_code)
            else:
                for key in ("complete", "incomplete", "retryable_failure", "permanent_failure"):
                    result[key] += one.get(key, 0)
                result["results"].extend(one.get("results", []))

            if index + 1 < len(selected) and request_interval > 0:
                if stop_event is not None:
                    if stop_event.wait(request_interval):
                        break
                else:
                    sleep(request_interval)
        return result
    finally:
        if owned_conn:
            conn.close()


def run_scheduler_loop(stop_event: Any, *, interval_seconds: int = 300) -> None:
    """Poll during market hours only when explicitly enabled; otherwise idle."""
    while not stop_event.is_set():
        if os.environ.get("KIS_ORDERBOOK_JOB_ENABLED") != "1":
            if stop_event.wait(interval_seconds):
                break
            continue
        try:
            run_once()
        except Exception:
            logger.exception("[%s] isolated failure", JOB_NAME)
        if stop_event.wait(interval_seconds):
            break
