"""Price/turnover accumulation strategy for the standard backtest engine.

This is the promotable implementation of the research candidate.  It avoids
absolute 60-day thresholds: every feature is ranked against the symbol's own
trailing 252-session history, which keeps the signal adaptive across regimes.
"""
from __future__ import annotations

from datetime import datetime

from backtest_common import _run_generic_backtest


def _percentile(values: list[float], value: float) -> float:
    clean = [float(v) for v in values if v is not None]
    if not clean or value is None:
        return 0.0
    return sum(v <= value for v in clean) / len(clean)


def _is_buy_rank_accumulation(
    i: int, sim_start_i: int, dates: list, prices: list, volumes: list,
    frn_net: list, inst_net: list, fin_rows: list, **_kwargs,
) -> bool:
    if i < max(sim_start_i, 80):
        return False
    # Match the validated research execution: one decision near the end of
    # each trading week, rather than repeatedly buying the same signal daily.
    if i + 1 < len(dates):
        try:
            d0 = datetime.fromisoformat(str(dates[i])[:10])
            d1 = datetime.fromisoformat(str(dates[i + 1])[:10])
            if (d1 - d0).days < 3:
                return False
        except (TypeError, ValueError):
            return False
    p = [float(x or 0) for x in prices]
    v = [float(x or 0) for x in volumes]
    if p[i] <= 0 or v[i] <= 0 or i < 60:
        return False
    start = max(1, i - 252)
    ret60 = p[i] / p[i - 60] - 1.0 if p[i - 60] > 0 else -9.0
    ma20 = sum(p[i - 19:i + 1]) / 20.0
    ma60 = sum(p[i - 59:i + 1]) / 60.0
    if ma60 <= 0 or p[i] <= ma60 or ma20 <= ma60:
        return False

    amount = [p[j] * v[j] for j in range(len(p))]
    prior60 = [x for x in amount[max(0, i - 80):i - 20] if x > 0]
    recent20 = [x for x in amount[i - 19:i + 1] if x > 0]
    if len(prior60) < 20 or len(recent20) < 10:
        return False
    amount_ratio = (sum(recent20) / len(recent20)) / (sum(prior60) / len(prior60))
    daily_ret = [p[j] / p[j - 1] - 1.0 if p[j - 1] > 0 else 0.0 for j in range(1, len(p))]
    # daily_ret[k - 1] is the return ending on session k; keep the
    # corresponding turnover on that same session.
    flow_start = max(1, i - 19)
    up_amount = sum(amount[k] for k in range(flow_start, i + 1) if daily_ret[k - 1] > 0)
    down_amount = sum(amount[k] for k in range(flow_start, i + 1) if daily_ret[k - 1] < 0)
    up_down = (up_amount + 1.0) / (down_amount + 1.0)

    clv_values = []
    for j in range(max(1, i - 19), i + 1):
        # OHLC is unavailable in the generic signal callback; close-to-close
        # pressure is used as a conservative proxy for close-location value.
        clv_values.append((1.0 if p[j] >= p[j - 1] else -1.0) * amount[j])
    clv = sum(clv_values) / max(sum(amount[i - 19:i + 1]), 1.0)
    supply = sum((float(frn_net[j] or 0) + float(inst_net[j] or 0)) * p[j] for j in range(max(0, i - 19), i + 1))
    supply_ratio = supply / max(sum(amount[i - 19:i + 1]), 1.0)

    history = range(start, i)
    ret_hist = [p[j] / p[j - 60] - 1.0 for j in history if j >= 60 and p[j - 60] > 0]
    amount_hist = []
    flow_hist = []
    clv_hist = []
    supply_hist = []
    for j in history:
        if j < 60:
            continue
        old = amount[max(0, j - 80):j - 20]
        new = amount[j - 19:j + 1]
        if len(new) < 10 or len(old) < 20 or not sum(old):
            continue
        amount_hist.append((sum(new) / len(new)) / (sum(old) / len(old)))
        flow_hist.append((sum(amount[k] for k in range(max(1, j - 19), j + 1) if daily_ret[k - 1] > 0) + 1.0) /
                         (sum(amount[k] for k in range(max(1, j - 19), j + 1) if daily_ret[k - 1] < 0) + 1.0))
        clv_hist.append(sum((1.0 if p[k] >= p[k - 1] else -1.0) * amount[k] for k in range(max(1, j - 19), j + 1)) /
                        max(sum(amount[j - 19:j + 1]), 1.0))
        supply_hist.append(sum((float(frn_net[k] or 0) + float(inst_net[k] or 0)) * p[k] for k in range(max(0, j - 19), j + 1)) /
                           max(sum(amount[j - 19:j + 1]), 1.0))
    ranks = [
        _percentile(ret_hist, ret60),
        _percentile(amount_hist, amount_ratio),
        _percentile(flow_hist, up_down),
        _percentile(clv_hist, clv),
        _percentile(supply_hist, supply_ratio),
    ]
    return sum(rank >= 0.60 for rank in ranks) >= 3


def _sell_rank_accumulation(i: int, sd: dict, _pos: dict) -> str | None:
    """Exit only after a confirmed long-trend break, before generic stops."""
    prices = [float(x or 0) for x in sd.get("prices", [])]
    if i < 120 or prices[i] <= 0:
        return None
    ma120 = sum(prices[i - 119:i + 1]) / 120.0
    ma20 = sum(prices[i - 19:i + 1]) / 20.0
    ma60 = sum(prices[i - 59:i + 1]) / 60.0
    if prices[i] < ma120 and ma20 < ma60:
        return "장기추세 붕괴"
    return None


def run_backtest_rank_accumulation(
    start_date: str, end_date: str, per_stock: float = 10_000_000,
    max_positions: int = 5, run_name: str = None, run_id: str = None,
    data_asof_ts: str = None, adjusted_prices: bool = None,
    stop_loss: float = -0.20, trail_stop: float = -0.30,
    fast_crash_gate: bool = True, vol_scale_gate: bool = True,
    max_new_per_month: int = 5,
    trend_exit: bool = True,
) -> str:
    return _run_generic_backtest(
        version="RANK_ACCUMULATION",
        signal_fn=_is_buy_rank_accumulation,
        start_date=start_date, end_date=end_date,
        per_stock=per_stock, max_positions=max_positions,
        run_name=run_name or f"상대순위 매집 {start_date[:7]}~{end_date[:7]}",
        run_id=run_id, stop_loss=stop_loss, take_profit=9.99,
        trail_stop=trail_stop, mktcap_min=300, max_new_per_month=max_new_per_month,
        use_market_filter=True, strategy_key="rank_accumulation",
        sell_signal_fn=_sell_rank_accumulation if trend_exit else None,
        fast_crash_gate=fast_crash_gate, vol_scale_gate=vol_scale_gate,
        vol_scale_factor=0.5, vol_scale_smooth=True,
        asof_mktcap=True, data_asof_ts=data_asof_ts,
        adjusted_prices=adjusted_prices,
    )
