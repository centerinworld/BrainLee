"""Read-only benchmark construction for BT-FIX P0-4.

The adapter is intentionally independent of the live backtest write path.  It
accepts a DB-API connection opened read-only by the caller, uses only
``price_history`` and the date-effective security master, and returns plain
serialisable dictionaries.  A benchmark is never silently shortened: missing
calendar observations or missing PIT prices raise ``BenchmarkCoverageError``.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence
from btfix_runsets import ALLOWED_PREFIXES, is_allowed

REBASE_PREFIX = ALLOWED_PREFIXES[0]
INDEX_CODES = {"KOSPI": "^KS11", "KOSDAQ": "^KQ11"}
DEFAULT_INITIAL_CASH = 100_000_000.0
DEFAULT_FEE_RATE = 0.00015
DEFAULT_SELL_TAX_BY_YEAR = {
    2020: 0.00250, 2021: 0.00230, 2022: 0.00230,
    2023: 0.00200, 2024: 0.00180, 2025: 0.00150,
}


class BenchmarkCoverageError(ValueError):
    """Raised when a benchmark cannot cover the requested comparison calendar."""


def _day_gap(left: str, right: str) -> int | None:
    from datetime import date as _date
    try:
        return (_date.fromisoformat(str(right)[:10]) - _date.fromisoformat(str(left)[:10])).days
    except Exception:
        return None


@dataclass(frozen=True)
class CostModel:
    fee_rate: float = DEFAULT_FEE_RATE
    sell_tax_by_year: Mapping[int, float] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.sell_tax_by_year is None:
            object.__setattr__(self, "sell_tax_by_year", DEFAULT_SELL_TAX_BY_YEAR)
        if self.fee_rate < 0 or any(float(v) < 0 for v in self.sell_tax_by_year.values()):
            raise ValueError("cost rates must be non-negative")

    def sell_tax(self, day: str) -> float:
        return float(self.sell_tax_by_year.get(int(str(day)[:4]), 0.0015))

    def buy_rate(self) -> float:
        return float(self.fee_rate)

    def sell_rate(self, day: str) -> float:
        return float(self.fee_rate) + self.sell_tax(day)


def enforce_run_set(run_set_id: str) -> None:
    if not is_allowed(run_set_id):
        raise ValueError("BT-FIX P0-4 requires an approved BT-FIX run_set_id")


def _iso(value: Any) -> str:
    text = str(value)[:10]
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return text


def _rows(conn: Any, sql: str, params: Sequence[Any] = ()) -> list[tuple]:
    return [tuple(row) for row in conn.execute(sql, tuple(params)).fetchall()]


def _calendar_from_curve(equity_curve: Sequence[Mapping[str, Any]]) -> list[str]:
    days = [_iso(row.get("date")) for row in equity_curve]
    if not days or any(not day or len(day) != 10 for day in days):
        raise BenchmarkCoverageError("strategy equity curve has no usable daily calendar")
    if days != sorted(set(days)):
        raise BenchmarkCoverageError("strategy equity curve calendar is not strictly increasing")
    return days


def _overlay_series(overlay: Mapping[str, Any] | None, symbol: str,
                    days: Sequence[str]) -> tuple[dict[str, float], dict[str, Any] | None]:
    """Validate an external index overlay; never invent or extrapolate a value."""
    if not overlay:
        return {}, None
    if str(overlay.get("symbol") or "") != symbol:
        raise BenchmarkCoverageError(f"index overlay symbol {overlay.get('symbol')!r} does not match {symbol}")
    series = overlay.get("series")
    if not isinstance(series, Mapping) or not series:
        raise BenchmarkCoverageError("index overlay has no series")
    values: dict[str, float] = {}
    for day, close in series.items():
        key = _iso(day)
        if len(key) != 10:
            raise BenchmarkCoverageError(f"index overlay has a malformed date: {day!r}")
        try:
            number = float(close)
        except (TypeError, ValueError):
            raise BenchmarkCoverageError(f"index overlay has a non-numeric close on {key}")
        if not math.isfinite(number) or number <= 0:
            raise BenchmarkCoverageError(f"index overlay has a non-positive close on {key}")
        values[key] = number
    validation = overlay.get("validation")
    return values, {"source": overlay.get("source"), "symbol": symbol,
                    "fetched_at": overlay.get("fetched_at"),
                    "series_sha256": overlay.get("series_sha256"),
                    "validation": dict(validation) if isinstance(validation, Mapping) else None}


def load_index_series(conn: Any, market: str, calendar: Sequence[str],
                      overlay: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Load a price-index series and reject any missing comparison date.

    ``overlay`` is an optional, externally sourced price-index history used
    only for dates the primary store has no observation for.  It is validated
    by the caller against the overlapping canonical observations and every
    value it contributes is listed in the returned ``sources`` block.
    """
    market = str(market).upper()
    if market not in INDEX_CODES:
        raise ValueError(f"unsupported index market: {market}")
    days = [_iso(day) for day in calendar]
    rows = _rows(conn, """SELECT date, close FROM price_history
        WHERE stock_code=? AND date>=? AND date<=? AND close>0 ORDER BY date""",
                 (INDEX_CODES[market], days[0], days[-1]))
    values = {_iso(day): float(close) for day, close in rows}
    from_price_history = len(values)
    from_official_daily = 0
    # Some rerun windows have the official index close in the daily-price
    # mirror while the price_history mirror is incomplete.  Use that observed
    # row-by-row fallback; never carry forward or interpolate an index value.
    missing = [day for day in days if day not in values]
    if missing:
        fallback = _rows(conn, """SELECT bas_dt, close_price FROM stock_price_daily
            WHERE stock_code=? AND bas_dt>=? AND bas_dt<=? AND close_price>0""",
                         (INDEX_CODES[market], days[0].replace("-", ""),
                          days[-1].replace("-", "")))
        # The price_history mirror is canonical.  An official mirror row may
        # fill a hole, but it must never replace a canonical value that is
        # already present for the same date.
        for day, close in fallback:
            key = _iso(day)
            if key not in values:
                values[key] = float(close)
                from_official_daily += 1
    overlay_values, overlay_meta = _overlay_series(overlay, INDEX_CODES[market], days)
    from_overlay = 0
    for day in days:
        if day not in values and day in overlay_values:
            values[day] = overlay_values[day]
            from_overlay += 1
    missing = [day for day in days if day not in values]
    if missing:
        raise BenchmarkCoverageError(f"{market} index gap on {len(missing)} calendar days: {missing[:5]}")
    if from_overlay and not (overlay_meta or {}).get("validation"):
        raise BenchmarkCoverageError(
            f"{market} index overlay was used without an overlap validation record")
    if from_overlay:
        against = (overlay_meta or {}).get("validation") or {}
        if against.get("status") != "ok":
            raise BenchmarkCoverageError(
                f"{market} index overlay failed its canonical-overlap validation: {against.get('status')}")
    return {
        "market": market, "symbol": INDEX_CODES[market], "basis": "price_index_only",
        "source": "price_history.close with stock_price_daily.close_price fallback",
        "corporate_action_basis": "none; price index only",
        "total_return_like": False, "calendar": days,
        "values": [values[day] for day in days],
        "coverage": {"expected": len(days), "observed": len(days), "missing": []},
        "sources": {"price_history": from_price_history,
                    "stock_price_daily": from_official_daily,
                    "external_overlay": from_overlay,
                    "overlay": overlay_meta if from_overlay else None},
    }


def _pit_universe(conn: Any, day: str) -> tuple[list[str], dict[str, str | None]]:
    """Return the PIT-eligible codes and each code's dated master end.

    KRX preferred shares use a ``K`` suffix (``00593K``) even though the
    security-master ``security_type`` for them is often the generic
    ``주권``/``listed_equity``.  They are not commons and must not enter the
    equal-weight universe: doing so produced same-day price gaps and
    preferred-share returns inside a common-equity benchmark.
    """
    rows = _rows(conn, """SELECT stock_code, effective_to FROM security_master_history
        WHERE effective_from<=? AND (effective_to IS NULL OR effective_to>?)
          AND is_tradable=1 AND is_etf_etn=0 AND market IN ('KOSPI','KOSDAQ')
          AND (security_type IS NULL OR security_type!='preferred')
          AND stock_code NOT LIKE '%K'
          AND COALESCE(interval_quality,'') NOT LIKE '%approx%'
          AND COALESCE(interval_quality,'') NOT LIKE '%fallback%'
          AND COALESCE(interval_quality,'') NOT LIKE '%current%'
          AND COALESCE(interval_quality,'') NOT LIKE '%ineligible%'
        ORDER BY stock_code""", (day, day))
    codes: list[str] = []
    ends: dict[str, str | None] = {}
    for row in rows:
        code = str(row[0])
        codes.append(code)
        ends[code] = _iso(row[1]) if len(row) > 1 and row[1] else None
    return codes, ends


def _pit_codes(conn: Any, day: str) -> list[str]:
    return _pit_universe(conn, day)[0]


def load_pit_universe_prices(conn: Any, calendar: Sequence[str]) -> tuple[dict[str, dict[str, float]], dict[str, int], dict[str, set[str]], dict[str, dict[str, float]]]:
    """Return close prices by day/code and PIT eligible counts.

    Price history is the available daily price basis.  Corporate-action
    adjusted history is not silently synthesized here; the report labels this
    benchmark as price-only and the missing-price gate remains strict.
    """
    days = [_iso(day) for day in calendar]
    universe: dict[str, set[str]] = {}
    universe_end: dict[str, dict[str, str | None]] = {}
    for day in days:
        codes, ends = _pit_universe(conn, day)
        universe[day] = set(codes)
        universe_end[day] = ends
    empty_days = [day for day in days if not universe[day]]
    if empty_days:
        raise BenchmarkCoverageError(f"PIT universe is empty on {len(empty_days)} calendar days")
    codes = sorted({code for values in universe.values() for code in values})
    if not codes:
        raise BenchmarkCoverageError("PIT universe is empty for comparison calendar")
    placeholders = ",".join("?" for _ in codes)
    rows = _rows(conn, f"""SELECT stock_code,date,close FROM price_history
        WHERE stock_code IN ({placeholders}) AND date>=? AND date<=? AND close>0""",
                 (*codes, days[0], days[-1]))
    prices: dict[str, dict[str, float]] = {}
    for code, day, close in rows:
        prices.setdefault(_iso(day), {})[str(code)] = float(close)
    canonical_rows = len(rows)
    # price_history is canonical for the benchmark.  A small number of
    # security-master days have an official row in stock_price_daily but a
    # missing mirror row in price_history; use that real row, never a carry
    # forward or synthetic mark, and retain the strict gate for both sources.
    fallback_fills = 0
    missing_pairs = [
        (day, code) for day in days for code in universe[day]
        if code not in prices.get(day, {})
    ]
    if missing_pairs:
        codes = sorted({code for _, code in missing_pairs})
        ph = ",".join("?" for _ in codes)
        fallback = _rows(conn, f"""SELECT stock_code,bas_dt,close_price
            FROM stock_price_daily
            WHERE stock_code IN ({ph}) AND bas_dt>=? AND bas_dt<=? AND close_price>0""",
            (*codes, days[0].replace("-", ""), days[-1].replace("-", "")))
        fallback_by_key = {(_iso(day), str(code)): float(close)
                          for code, day, close in fallback}
        for day, code in missing_pairs:
            value = fallback_by_key.get((day, code))
            if value is not None:
                prices.setdefault(day, {})[code] = value
                fallback_fills += 1
    for day in days:
        missing = sorted(code for code in universe[day] if code not in prices.get(day, {}))
        if missing:
            raise BenchmarkCoverageError(f"PIT universe price gap on {day}: {len(missing)} names")
    # A name held through yesterday must be markable at today's close before
    # it can leave the PIT universe.  Without this transition check, the
    # benchmark silently drops a delisting/suspension return at the boundary.
    #
    # Two transitions are distinguishable with evidence:
    #   * the name is still in today's PIT universe but has no price  -> a real
    #     data gap, fail closed;
    #   * the name left the universe and the security master carries a dated
    #     end (``effective_to <= today``) -> a terminal exit.  It is marked at
    #     its last observed close and removed from the holdings; it is never
    #     carried forward past the day it left.
    exits: dict[str, dict[str, float]] = {}
    exit_evidence: dict[str, str] = {}
    exit_days: dict[str, str] = {}
    for previous, day in zip(days, days[1:]):
        missing = sorted(code for code in universe[previous] if code not in prices.get(day, {}))
        true_gaps, exit_marks = [], {}
        for code in missing:
            if code in universe[day]:
                true_gaps.append(code)
                continue
            # Use the effective end of the interval that was active on the
            # previous day.  A later relisting must not rewrite the evidence
            # for an earlier terminal exit.
            end = universe_end.get(previous, {}).get(code)
            if end and _day_gap(end, day) is not None and end <= day:
                exit_marks[code] = float(prices[previous][code])
                exit_evidence.setdefault(code, end)
                exit_days.setdefault(code, day)
            else:
                true_gaps.append(code)
        if true_gaps:
            raise BenchmarkCoverageError(
                f"PIT prior-universe next-close gap on {previous}->{day}: {len(true_gaps)} names"
            )
        if exit_marks:
            for code, value in exit_marks.items():
                prices.setdefault(day, {})[code] = value
            exits[day] = exit_marks
    return prices, {day: len(universe[day]) for day in days}, universe, {
        "marks": exits, "evidence": exit_evidence, "days": exit_days,
        "sources": {"price_history_pairs": canonical_rows,
                    "stock_price_daily_fills": fallback_fills},
        "true_gap_count": 0,
    }


def _returns(values: Sequence[float]) -> list[float]:
    return [float(values[i] / values[i - 1] - 1.0) for i in range(1, len(values))]


def _drawdown(values: Sequence[float]) -> float:
    peak = float(values[0])
    worst = 0.0
    for value in values:
        peak = max(peak, float(value))
        worst = min(worst, float(value) / peak - 1.0)
    return worst


def series_metrics(values: Sequence[float], periods_per_year: int = 252) -> dict[str, float]:
    if len(values) < 2 or any(not math.isfinite(float(v)) or float(v) <= 0 for v in values):
        raise ValueError("equity series must contain finite positive values")
    rets = _returns(values)
    stdev = math.sqrt(sum((r - sum(rets) / len(rets)) ** 2 for r in rets) / (len(rets) - 1)) if len(rets) > 1 else 0.0
    sharpe = (sum(rets) / len(rets)) / stdev * math.sqrt(periods_per_year) if stdev else 0.0
    return {
        "total_return": float(values[-1] / values[0] - 1.0),
        "cagr": float((values[-1] / values[0]) ** (periods_per_year / max(len(rets), 1)) - 1.0),
        "mdd": float(_drawdown(values)), "sharpe": float(sharpe),
    }


def _costed_index(values: Sequence[float], calendar: Sequence[str], initial_cash: float, costs: CostModel) -> list[float]:
    equity = [float(initial_cash)]
    buy_rate = costs.buy_rate()
    sell_rate = costs.sell_rate(calendar[-1])
    investable = initial_cash * (1.0 - buy_rate)
    for value in values[1:]:
        equity.append(investable * float(value) / float(values[0]))
    equity[-1] *= 1.0 - sell_rate
    return equity


def equal_weight_series(prices: Mapping[str, Mapping[str, float]], counts: Mapping[str, int],
                        calendar: Sequence[str], initial_cash: float, costs: CostModel,
                        universe: Mapping[str, Iterable[str]] | None = None,
                        exits: Mapping[str, Any] | None = None) -> list[float]:
    """Daily-rebalanced PIT-universe equal-weight, with the common cost model."""
    days = [_iso(day) for day in calendar]
    universe = universe or {day: prices[day].keys() for day in days}
    exit_days = {code: day for day, codes in ((exits or {}).get("marks") or {}).items()
                 for code in codes}
    first_codes = set(universe[days[0]])
    first = {code: prices[days[0]][code] for code in first_codes}
    if not first:
        raise BenchmarkCoverageError("PIT equal-weight universe is empty on first date")
    weights = {code: 1.0 / len(first) for code in first}
    # Keep the curve's first point on the same pre-entry cash basis as the
    # index/strategy curves. The initial buy fee is charged on the first
    # holding transition below; starting at post-fee cash would hide that fee
    # from total-return metrics.
    equity = [float(initial_cash)]
    for previous, day in zip(days, days[1:]):
        previous_codes = set(universe[previous])
        current_codes = set(universe[day])
        for code in current_codes:
            if code not in prices.get(day, {}):
                raise BenchmarkCoverageError(f"PIT equal-weight price gap on {day}: {code}")
        for code in previous_codes:
            if code not in prices.get(day, {}) and code not in exit_days:
                raise BenchmarkCoverageError(
                    f"PIT equal-weight holding price gap on {day}: {code} (no dated exit evidence)")
        # A name that leaves the universe is sold at its last observed close;
        # ``load_pit_universe_prices`` writes that mark into ``prices[day]``.
        # Using the mark below keeps the exit return in the curve instead of
        # silently dropping the holding.
        current = {code: prices[day][code] for code in current_codes}
        current_weights = {code: 1.0 / len(current) for code in current}
        gross = sum(weights[code] * prices[day][code] / prices[previous][code]
                    for code in previous_codes
                    if code in prices.get(previous, {}) and code in prices.get(day, {}))
        # Rebalance after marking the prior day's holdings to today's close.
        # This captures price-drift turnover as well as PIT membership changes.
        drifted = {code: weights[code] * prices[day][code] / prices[previous][code] / gross
                   for code in previous_codes
                   if code in prices.get(previous, {}) and code in prices.get(day, {})}
        turnover = sum(abs(current_weights.get(code, 0.0) - drifted.get(code, 0.0))
                       for code in current_codes | previous_codes) / 2.0
        # ``turnover`` is the one-way sell (and buy) fraction because both
        # portfolios are fully invested.  Apply the same sell-side tax used
        # by the strategy/null cost model; omitting it understates the cost of
        # daily equal-weight rebalancing.
        rebalance_cost = costs.fee_rate * turnover + costs.sell_tax(day) * turnover
        entry_cost = costs.buy_rate() if previous == days[0] else 0.0
        equity.append(equity[-1] * gross * (1.0 - entry_cost - rebalance_cost))
        weights = current_weights
    equity[-1] *= 1.0 - costs.sell_rate(days[-1])
    return equity


def _random_null_series(prices: Mapping[str, Mapping[str, float]], calendar: Sequence[str],
                        trades: Sequence[Mapping[str, Any]], initial_cash: float,
                        costs: CostModel, seed: int,
                        universe: Mapping[str, Iterable[str]] | None = None,
                        exits: Mapping[str, Any] | None = None) -> list[float]:
    """Random-entry null using the observed entry/exit schedule and holding spans."""
    days = [_iso(day) for day in calendar]
    rng = random.Random(seed)
    slots = [(days.index(_iso(t["entry_date"])),
              days.index(_iso(t["exit_date"])))
             for t in trades if _iso(t.get("entry_date")) in days and _iso(t.get("exit_date")) in days]
    if not slots:
        raise BenchmarkCoverageError("strategy has no in-window trades for the null schedule")
    if any(entry > exit_ for entry, exit_ in slots):
        raise BenchmarkCoverageError("random-entry null requires non-negative holding periods")
    universe = universe or {day: prices[day].keys() for day in days}
    codes_by_day = {day: sorted(universe[day]) for day in days}
    exit_days = {code: day for day, codes in ((exits or {}).get("marks") or {}).items()
                 for code in codes}

    def _holding_price(code: str, day: str, previous: str) -> float:
        if code in prices.get(day, {}):
            return prices[day][code]
        # A random holding can delist mid-span.  Its dated security-master end
        # is evidence for a terminal exit; hold the last close (0% after the
        # exit) until the pre-registered schedule exits the slot.
        exit_day = exit_days.get(code)
        if exit_day and day >= exit_day and code in prices.get(exit_day, {}):
            return prices[exit_day][code]
        raise BenchmarkCoverageError(
            f"random-entry holding price gap on {previous}->{day}: {code}")
    equity = [float(initial_cash)]
    holdings: dict[int, tuple[str, int]] = {}
    n_slots = len(slots)
    initial_entries = 0
    for slot, (entry, exit_) in enumerate(slots):
        if entry == 0 and entry < exit_:
            choices = codes_by_day[days[entry]]
            if not choices:
                raise BenchmarkCoverageError(f"random-entry PIT universe is empty on {days[entry]}")
            holdings[slot] = (rng.choice(choices), exit_)
            initial_entries += 1
    initial_same_day_exits = 0
    for slot, (entry, exit_) in enumerate(slots):
        if entry == exit_ == 0:
            choices = codes_by_day[days[entry]]
            if not choices:
                raise BenchmarkCoverageError(f"random-entry PIT universe is empty on {days[entry]}")
            # A same-day entry/exit has no holding-period return, but it still
            # incurs the common buy fee and sell fee/tax at that close.
            rng.choice(choices)
            initial_same_day_exits += 1
    equity[0] *= 1.0 - (
        costs.fee_rate * (initial_entries + initial_same_day_exits) / n_slots
        + costs.sell_rate(days[0]) * initial_same_day_exits / n_slots
    )
    for i, day in enumerate(days[1:], start=1):
        gross = 1.0
        for code, exit_ in holdings.values():
            previous_day = days[i - 1]
            previous_price = _holding_price(code, previous_day, previous_day)
            current_price = _holding_price(code, day, previous_day)
            gross += (current_price / previous_price - 1.0) / n_slots
        entries = 0
        exits = 0
        for slot, (entry, exit_) in enumerate(slots):
            if i == entry:
                choices = codes_by_day[days[entry]]
                if not choices:
                    raise BenchmarkCoverageError(f"random-entry PIT universe is empty on {days[entry]}")
                holdings[slot] = (rng.choice(choices), exit_)
                entries += 1
            if i == exit_:
                exits += 1
        # Entries are made at the entry close, so no day-(entry-1)->entry
        # return is included. Exits include the return through the exit close.
        turnover = (entries + exits) / n_slots
        tax = exits * costs.sell_tax(day) / n_slots
        equity.append(equity[-1] * gross * (1.0 - costs.fee_rate * turnover - tax))
        for slot, (_, exit_) in list(holdings.items()):
            if i >= exit_:
                del holdings[slot]
    if holdings:
        raise BenchmarkCoverageError("random-entry null has unclosed holdings")
    return equity


def _tracking_metrics(strategy: Sequence[float], benchmark: Sequence[float], periods_per_year: int = 252) -> dict[str, float]:
    sr = _returns(strategy); br = _returns(benchmark)
    excess = [a - b for a, b in zip(sr, br)]
    mean = sum(excess) / len(excess)
    var = sum((x - mean) ** 2 for x in excess) / max(1, len(excess) - 1)
    tracking_error = math.sqrt(var) * math.sqrt(periods_per_year)
    # Tracking error is reported annualized, but IR is the annualized excess
    # mean divided by daily tracking volatility: daily mean/sd * sqrt(PPY).
    daily_tracking_error = math.sqrt(var)
    info = mean / daily_tracking_error * math.sqrt(periods_per_year) if daily_tracking_error else 0.0
    bm_mean = sum(br) / len(br); stdev_b = sum((x - bm_mean) ** 2 for x in br) / max(1, len(br) - 1)
    cov = sum((a - sum(sr) / len(sr)) * (b - bm_mean) for a, b in zip(sr, br)) / max(1, len(sr) - 1)
    beta = cov / stdev_b if stdev_b else 0.0
    alpha_daily = sum(sr) / len(sr) - beta * bm_mean
    return {"excess_total_return": float(strategy[-1] / strategy[0] - benchmark[-1] / benchmark[0]),
            "information_ratio": float(info), "beta": float(beta),
            "alpha_annualized": float(alpha_daily * periods_per_year),
            "tracking_error_annualized": float(tracking_error),
            "excess_returns": excess}


def benchmark_hash(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def build_benchmarks(conn: Any, *, run_set_id: str, strategy_result: Mapping[str, Any],
                     initial_cash: float = DEFAULT_INITIAL_CASH, seed: int = 20261115,
                     draws: int = 100, costs: CostModel | None = None,
                     feed_excess_to_p0_3: bool = False,
                     index_overlays: Mapping[str, Mapping[str, Any]] | None = None) -> dict[str, Any]:
    enforce_run_set(run_set_id)
    if draws < 100:
        raise ValueError("random-entry null requires at least 100 draws")
    costs = costs or CostModel()
    curve = strategy_result.get("_equity_full") or strategy_result.get("equity_curve")
    calendar = _calendar_from_curve(curve)
    strategy_values = [float(row["equity"]) for row in curve]
    overlays = index_overlays or {}
    index = {market: load_index_series(conn, market, calendar, overlay=overlays.get(market))
             for market in INDEX_CODES}
    prices, counts, universe, exits = load_pit_universe_prices(conn, calendar)
    equal_weight = equal_weight_series(prices, counts, calendar, initial_cash, costs, universe,
                                       exits=exits)
    strategy_metrics = series_metrics(strategy_values)
    benchmarks: dict[str, Any] = {}
    for market, data in index.items():
        values = _costed_index(data["values"], calendar, initial_cash, costs)
        benchmarks[market] = {"metadata": {k: v for k, v in data.items() if k != "values"},
                              "metrics": series_metrics(values), "equity": values}
    benchmarks["equal_weight_pit"] = {
        "metadata": {"basis": "price_only", "source": "price_history.close",
                      "corporate_action_basis": "none; unadjusted close basis",
                      "rebalancing": "daily", "pit_universe": True,
                      "universe_counts": counts,
                      "coverage": {"expected_calendar_days": len(calendar),
                                   "observed_calendar_days": len(prices), "missing_calendar_days": [],
                                   "min_names": min(counts.values()), "max_names": max(counts.values()),
                                   "true_gap_count": int(exits.get("true_gap_count", 0)),
                                   "terminal_exits": len(exits.get("evidence") or {}),
                                   "terminal_exit_days": len(exits.get("marks") or {}),
                                   "terminal_exit_events": [
                                       {"stock_code": code, "last_universe_day": exits["days"].get(code),
                                        "master_effective_to": end}
                                       for code, end in sorted((exits.get("evidence") or {}).items())
                                   ],
                                   "price_source_counts": dict(exits.get("sources") or {})}},
        "metrics": series_metrics(equal_weight), "equity": equal_weight,
    }
    for name, data in benchmarks.items():
        data["comparison"] = _tracking_metrics(strategy_values, data["equity"])
    trades = strategy_result.get("trades") or []
    nulls = []
    for draw in range(draws):
        null_values = _random_null_series(prices, calendar, trades, initial_cash, costs, seed + draw,
                                          universe, exits=exits)
        nulls.append(series_metrics(null_values)["total_return"])
    strategy_return = strategy_metrics["total_return"]
    less = sum(value <= strategy_return for value in nulls)
    percentile = 100.0 * less / len(nulls)
    result: dict[str, Any] = {
        "run_set_id": run_set_id, "calendar": {"start": calendar[0], "end": calendar[-1], "days": len(calendar)},
        "cost_model": {"fee_rate": costs.fee_rate, "sell_tax_by_year": dict(costs.sell_tax_by_year)},
        "strategy": {"metrics": strategy_metrics}, "benchmarks": benchmarks,
        "random_entry_null": {"seed": seed, "draws": draws, "same_trade_schedule": True,
                               "returns": nulls, "strategy_percentile": percentile},
        "benchmark_hash": benchmark_hash({"calendar": calendar, "counts": counts, "cost_model": result_costs(costs),
                                           "benchmarks": {k: {"metadata": v["metadata"],
                                                              "equity": v["equity"]}
                                                          for k, v in benchmarks.items()}}),
        "benchmark_coverage_ok": True,
        "coverage_summary": {"expected_calendar_days": len(calendar),
                             "observed_calendar_days": len(prices),
                             "true_gap_count": int(exits.get("true_gap_count", 0)),
                             "terminal_exits": len(exits.get("evidence") or {}),
                             "price_source_counts": dict(exits.get("sources") or {})},
        "read_only": True, "file_sink_only": True,
    }
    if feed_excess_to_p0_3:
        result["p0_3_excess"] = {name: p0_3_excess(strategy_values, data["equity"]) for name, data in benchmarks.items()}
    return result


def result_costs(costs: CostModel) -> dict[str, Any]:
    return {"fee_rate": costs.fee_rate, "sell_tax_by_year": dict(costs.sell_tax_by_year)}


def p0_3_excess(strategy: Sequence[float], benchmark: Sequence[float]) -> dict[str, Any]:
    """Optional P0-3 handoff: validate the paired excess series, no DB access."""
    import btfix_p0_3
    excess = _tracking_metrics(strategy, benchmark)["excess_returns"]
    ci = btfix_p0_3.bootstrap_ci(excess, metric="cagr", n_bootstrap=200, seed=20261115)
    return {"series": excess, "cagr_ci": ci, "source": "paired_daily_excess_returns"}
