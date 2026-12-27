"""BT-FIX P0-2 price and point-in-time universe contract.

This module is deliberately small and side-effect free.  The legacy replay
path does not import or call it; only approved BT-FIX run-sets opt in.
"""
from __future__ import annotations

from typing import Any, Iterable
from btfix_runsets import ALLOWED_PREFIXES, is_allowed

REBASE_PREFIX = ALLOWED_PREFIXES[0]


def enabled(run_set_id: str | None) -> bool:
    return is_allowed(run_set_id)


def enforce(run_set_id: str | None, adjusted_prices: bool | None,
            asof_mktcap: bool, pit_universe: bool,
            *, pit_financials: bool | None = None) -> tuple[bool, bool, bool]:
    """Return enforced P0-2 flags; reject partial opt-in configurations."""
    if not enabled(run_set_id):
        if (adjusted_prices is True or pit_universe is True
                or pit_financials is True):
            raise ValueError(
                "BT-FIX adjusted_prices/pit_universe/pit_financials flags "
                "require an approved BT-FIX run_set_id"
            )
        return bool(adjusted_prices), bool(asof_mktcap), bool(pit_universe)
    if (adjusted_prices is False or asof_mktcap is False
            or pit_universe is False or pit_financials is False):
        raise ValueError("BT-FIX P0-2 requires adjusted_prices, asof_mktcap and pit_universe")
    return True, True, True


def approximate_quality(value: Any) -> bool:
    """Approximate/current/ineligible cohorts are never promotion-eligible."""
    text = str(value or "").lower()
    return any(token in text for token in ("approx", "fallback", "current", "ineligible"))


def normalize_day(value: Any) -> str:
    """Normalize ISO and compact YYYYMMDD values before interval comparison."""
    text = str(value or "")[:10]
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:]}"
    return text


def pit_universe_eligible(intervals: Iterable[tuple], day: Any) -> bool:
    """Return whether *day* is inside a confirmed tradable interval."""
    target = normalize_day(day)
    if not target:
        return False
    for effective_from, effective_to, is_tradable, is_etf_etn, market, security_type, quality in intervals:
        start = normalize_day(effective_from)
        end = normalize_day(effective_to) if effective_to else ""
        if not start or (end and start >= end):
            continue
        if approximate_quality(quality):
            continue
        if not is_tradable or is_etf_etn or market not in ("KOSPI", "KOSDAQ"):
            continue
        if security_type and security_type == "preferred":
            continue
        if start <= target and (not end or target < end):
            return True
    return False


def filter_price_rows_pit(rows: Iterable[tuple], intervals: Iterable[tuple]) -> list[tuple]:
    """Keep only rows whose dates were inside a confirmed PIT interval.

    This is applied while building the indicator series, not only when a
    signal candidate is evaluated.  Consequently pre-listing history cannot
    warm up an MA/return indicator for a later signal date.
    """
    return [row for row in rows if pit_universe_eligible(intervals, row[0])]


def pit_universe_sql() -> str:
    """SQL fragment for date-effective, non-approximate listed securities."""
    return """JOIN security_master_history sm ON sm.stock_code=ph.stock_code
      AND substr(ph.date,1,10)>=sm.effective_from
      AND (sm.effective_to IS NULL OR substr(ph.date,1,10)<sm.effective_to)
      AND sm.is_tradable=1 AND sm.is_etf_etn=0
      AND sm.market IN ('KOSPI','KOSDAQ')
      AND (sm.security_type IS NULL OR sm.security_type != 'preferred')
      AND COALESCE(sm.interval_quality,'') NOT LIKE '%approx%'
      AND COALESCE(sm.interval_quality,'') NOT LIKE '%fallback%'
      AND COALESCE(sm.interval_quality,'') NOT LIKE '%current%'
      AND COALESCE(sm.interval_quality,'') NOT LIKE '%ineligible%'"""


def report_from_entries(entries: dict[str, dict]) -> dict[str, int]:
    """Summarize adjusted-price coverage without inventing missing factors."""
    total = len(entries)
    adjusted = sum(1 for item in entries.values()
                   if any(float(f) != 1.0 for f in item.get("adj_factor", ())))
    blocked = sum(1 for item in entries.values() if item.get("breaks"))
    return {"stocks": total, "stocks_adjusted": adjusted,
            "stocks_with_unresolved_breaks": blocked,
            "stocks_without_confirmed_factor": total - adjusted}
