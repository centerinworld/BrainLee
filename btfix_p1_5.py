"""BT-FIX P1-5 execution contract.

The contract is deliberately pure: it consumes a daily bar and returns a fill
decision.  The legacy engine is unchanged unless the rebase run-set enables
the contract at its engine boundary.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from typing import Any, Mapping
from btfix_runsets import ALLOWED_PREFIXES, is_allowed

REBASE_PREFIX = ALLOWED_PREFIXES[0]
CONTRACT_VERSION = "btfix-p1-5-v1"
DEFAULT_FEE_RATE = 0.00015
DEFAULT_MAX_PARTICIPATION = 0.10
DEFAULT_SELL_TAX_BY_YEAR = {
    2020: 0.00250, 2021: 0.00230, 2022: 0.00230,
    2023: 0.00200, 2024: 0.00180, 2025: 0.00150, 2026: 0.00150,
}
SLIPPAGE_TIERS = ((10_000, 0.001), (1_000, 0.002), (100, 0.004), (0, 0.008))
PARTICIPATION_SLIPPAGE_K = 0.0005


@dataclass(frozen=True)
class ExecutionContract:
    signal_timing: str = "close_D"
    execution_timing: str = "next_open"
    fee_rate: float = DEFAULT_FEE_RATE
    sell_tax_by_year: Mapping[int, float] | None = None
    max_participation: float = DEFAULT_MAX_PARTICIPATION
    settlement_days: int = 2
    price_limit_policy: str = "price_integrity.price_band"
    tick_policy: str = "krx_standard_v1"
    slippage_policy: str = "market_cap_tier_plus_participation_v1"

    def __post_init__(self) -> None:
        taxes = self.sell_tax_by_year or DEFAULT_SELL_TAX_BY_YEAR
        object.__setattr__(self, "sell_tax_by_year", dict(taxes))
        if self.execution_timing not in {"next_open", "vwap", "close"}:
            raise ValueError("execution_timing must be next_open, vwap, or close")
        if not 0 <= self.fee_rate or not 0 <= self.max_participation <= 1:
            raise ValueError("invalid fee or participation rate")
        if self.settlement_days < 0:
            raise ValueError("settlement_days must be non-negative")

    def sell_tax(self, day: str) -> float:
        return float(self.sell_tax_by_year.get(int(str(day)[:4]), 0.0015))

    def payload(self) -> dict[str, Any]:
        return {"contract_version": CONTRACT_VERSION, **asdict(self)}

    def fingerprint(self) -> str:
        raw = json.dumps(self.payload(), sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()


DEFAULT_CONTRACT = ExecutionContract()


def enabled(run_set_id: str | None) -> bool:
    return is_allowed(run_set_id)


def enforce(run_set_id: str | None, requested: bool | None) -> bool:
    """Enforce the P1-5 opt-in boundary without changing legacy runs."""
    if not enabled(run_set_id):
        if requested is True:
            raise ValueError(f"BT-FIX P1-5 requires an approved run_set_id ({ALLOWED_PREFIXES[0]}* or newer)")
        return False
    if requested is False:
        raise ValueError("BT-FIX P1-5 is mandatory for an approved BT-FIX run_set")
    return True


def krx_tick_size(price: float, day: str | None = None) -> int:
    """Return the KRX tick size effective on ``day``.

    The live/paper helper uses the unified 2023-01-25 table.  Older bars use
    the pre-unification table; both use the exchange's nearest-tick rounding.
    """
    p = float(price)
    if day and str(day)[:10] < "2023-01-25":
        if p < 1_000: return 1
        if p < 5_000: return 5
        if p < 10_000: return 10
        if p < 50_000: return 50
        if p < 100_000: return 100
        if p < 500_000: return 500
        return 1_000
    if p < 2_000: return 1
    if p < 5_000: return 5
    if p < 20_000: return 10
    if p < 50_000: return 50
    if p < 200_000: return 100
    if p < 500_000: return 500
    return 1_000


def round_to_tick(price: float, side: str, day: str | None = None) -> float:
    """Use the same nearest-tick rounding as the live/paper path.

    ``side`` remains in the adapter signature for compatibility; KIS/PAPER
    rounds both sides identically.  The tick table below is the same one
    ``routes.kis_trading.round_to_tick_size`` uses, but it is kept local on
    purpose: importing that router module executes ``_init_tables()`` and
    ``ensure_live_data_schema()`` at import time, which issues CREATE TABLE
    statements.  A BT-FIX run holds a read-only PostgreSQL connection, so that
    import aborted every fill with ``ReadOnlySqlTransaction``.  The execution
    adapter must never depend on a module with import-time DDL.
    """
    tick = krx_tick_size(price, day)
    return float(round(float(price) / tick) * tick)


def _bar_value(bar: Mapping[str, Any], *names: str) -> float | None:
    for name in names:
        value = bar.get(name)
        if value is not None and float(value) > 0:
            return float(value)
    return None


def slippage_rate(mkt_cap_억: float, participation_ratio: float) -> float:
    base = next(rate for threshold, rate in SLIPPAGE_TIERS if float(mkt_cap_억) >= threshold)
    return base + max(float(participation_ratio), 0.0) * PARTICIPATION_SLIPPAGE_K


def fill_order(bar: Mapping[str, Any], *, day: str, side: str,
               previous_close: float | None = None, requested_qty: int | None = None,
               mkt_cap_억: float = 500, contract: ExecutionContract = DEFAULT_CONTRACT) -> dict[str, Any]:
    """Return a deterministic, possibly partial, fill for one execution day."""
    side = str(side).lower()
    if side not in {"buy", "sell"}:
        raise ValueError("side must be buy or sell")
    volume = max(float(bar.get("volume", bar.get("v", 0)) or 0), 0.0)
    op = _bar_value(bar, "open", "o")
    if bar.get("status") in {"HALT", "SUSPENDED", "LIQUIDATION_TRADING"} or volume <= 0:
        return {"filled": False, "reason": "HALT_OR_NO_TRADE", "quantity": 0}
    if contract.execution_timing == "next_open":
        price = op
    elif contract.execution_timing == "vwap":
        price = _bar_value(bar, "vwap", "VWAP")
    else:
        price = _bar_value(bar, "close", "c")
    if price is None:
        return {"filled": False, "reason": "EXECUTION_PRICE_MISSING", "quantity": 0}
    price = round_to_tick(price, side, day)
    if previous_close and previous_close > 0:
        from price_integrity import price_band
        lo, hi = price_band(day)
        ratio = price / float(previous_close)
        if side == "buy" and ratio >= hi - 1e-12:
            return {"filled": False, "reason": "LIMIT_UP_BUY", "quantity": 0, "price": price}
        if side == "sell" and ratio <= lo + 1e-12:
            return {"filled": False, "reason": "LIMIT_DOWN_SELL", "quantity": 0, "price": price}
    max_qty = int(math.floor(volume * contract.max_participation + 1e-12))
    quantity = max_qty if requested_qty is None else min(max(int(requested_qty), 0), max_qty)
    if quantity <= 0:
        return {"filled": False, "reason": "PARTICIPATION", "quantity": 0,
                "max_quantity": max_qty, "price": price}
    participation = (quantity / volume) if volume > 0 else 1.0
    slip = slippage_rate(mkt_cap_억, participation)
    return {"filled": True, "reason": None, "price": price, "quantity": quantity,
            "max_quantity": max_qty, "partial": requested_qty is not None and quantity < requested_qty,
            "volume": volume,
            "participation_ratio": participation, "slippage_rate": slip,
            "fee_rate": contract.fee_rate,
            "sell_tax_rate": contract.sell_tax(day) if side == "sell" else 0.0,
            "settlement_days": contract.settlement_days}


def reserved_buy_quantity(budget: float, price: float, mkt_cap_억: float, day: str,
                          max_quantity: int | None = None,
                          contract: ExecutionContract = DEFAULT_CONTRACT) -> int:
    """Size a buy with the fee reserve held back before cash is committed."""
    rate = contract.fee_rate + slippage_rate(mkt_cap_억, contract.max_participation)
    qty = int(max(0.0, float(budget)) // (float(price) * (1.0 + rate)))
    return min(qty, max_quantity) if max_quantity is not None else qty


def reserved_buy_amount(quantity: int, price: float, mkt_cap_억: float, day: str,
                        participation_ratio: float = 0.0,
                        contract: ExecutionContract = DEFAULT_CONTRACT) -> float:
    """Cash commitment for a buy, including the fee/slippage reserve."""
    rate = contract.fee_rate + slippage_rate(mkt_cap_억, participation_ratio)
    return float(quantity) * float(price) * (1.0 + rate)


def settlement_due(execution_index: int, current_index: int,
                   contract: ExecutionContract = DEFAULT_CONTRACT) -> bool:
    """Whether sale proceeds are available under the declared trading-day lag."""
    return int(current_index) >= int(execution_index) + int(contract.settlement_days)
