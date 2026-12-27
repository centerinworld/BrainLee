"""Read-only price freshness observability for daily collectors."""
from __future__ import annotations

import logging
from datetime import date
from typing import Callable

logger = logging.getLogger(__name__)


def log_price_freshness(
    source: str, expected_date: date | str, conn_factory: Callable | None = None
) -> dict:
    """Log one non-failing freshness snapshot from the canonical price table."""
    expected = str(expected_date)[:10]
    last_success_date = None
    coverage = 0
    try:
        if conn_factory is None:
            from db_utils import connect_stock_db

            conn_factory = lambda: connect_stock_db(timeout=30, readonly=True)
        conn = conn_factory()
        try:
            row = conn.execute(
                "SELECT MAX(date) FROM price_history WHERE close > 0"
            ).fetchone()
            last_success_date = str(row[0])[:10] if row and row[0] is not None else None
            row = conn.execute(
                "SELECT COUNT(*) FROM price_history WHERE date = %s AND close > 0",
                (expected,),
            ).fetchone()
            coverage = int(row[0]) if row and row[0] is not None else 0
        finally:
            conn.close()
    except Exception:
        # Freshness must never change collector or scheduler behavior.
        last_success_date = None
        coverage = 0

    stale = last_success_date != expected
    level = logger.warning if stale else logger.info
    level(
        "price_freshness source=%s expected_date=%s last_success_date=%s coverage=%s stale=%s",
        source,
        expected,
        last_success_date,
        coverage,
        stale,
    )
    return {
        "source": source,
        "expected_date": expected,
        "last_success_date": last_success_date,
        "coverage": coverage,
        "stale": stale,
    }
