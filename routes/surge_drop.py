"""급등 후 2거래일 급락 종목 탐색 및 룩어헤드 방지 백테스트.

The screen uses bounded, point-in-time price, sector, market-relative and
investor-flow reads.  All reads are PostgreSQL-only and apply the same
fail-closed candle gates used by the canonical price policy.
"""
from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager
from datetime import date, timedelta
from bisect import bisect_right
from statistics import mean, median
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from db_compat import PostgresCompatConnection, connect_primary_db
from endpoint_swr_cache import endpoint_swr_cache

router = APIRouter()

_MARKETS = ("KOSPI", "유가증권", "KOSDAQ", "코스닥")

_STRATEGY_CONFIGS = (
    {"id": "base_120", "label": "급락 이벤트 포착", "lookback": 120, "runup": 40, "variant": "base"},
    {"id": "short_40", "label": "단기 급락 이벤트", "lookback": 40, "runup": 25, "variant": "short_runup"},
    {"id": "trend_120", "label": "이벤트 + 추세 확인", "lookback": 120, "runup": 40, "variant": "trend"},
    {"id": "sector_120", "label": "이벤트 + 주도섹터", "lookback": 120, "runup": 40, "variant": "sector"},
    {"id": "sector_trend_120", "label": "이벤트 + 추세 + 주도섹터", "lookback": 120, "runup": 40, "variant": "sector_trend"},
    {"id": "balanced_60", "label": "균형형 60일 + 추세 + 주도섹터", "lookback": 60, "runup": 25, "variant": "sector_trend"},
    {"id": "relative_120", "label": "이벤트 + 시장대비 강도", "lookback": 120, "runup": 40, "variant": "relative"},
    {"id": "flow_60", "label": "균형형 + 외국인·기관 수급", "lookback": 60, "runup": 25, "variant": "flow"},
    {"id": "resilient_60", "label": "조건1: 상승 지속 + 급락 섹터 선방", "lookback": 60, "runup": 40, "variant": "sector_resilient"},
    {"id": "post_crash_60", "label": "조건2: 상승 지속 + 종목 급락 후 지속성", "lookback": 60, "runup": 40, "variant": "post_crash"},
    {"id": "jackpot_60", "label": "조건1 OR 조건2 통합형", "lookback": 60, "runup": 40, "variant": "jackpot"},
    {"id": "category_led_120", "label": "카테고리 주도 + 120일 구조형", "lookback": 120, "runup": 60, "variant": "category_led"},
    {"id": "full_60", "label": "균형형 + 시장대비 강도", "lookback": 60, "runup": 25, "variant": "full"},
)


def _iso(raw: str | None, field: str) -> str | None:
    if raw is None or not str(raw).strip():
        return None
    try:
        return date.fromisoformat(str(raw)[:10]).isoformat()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"{field}는 YYYY-MM-DD 형식이어야 합니다.") from exc


def _latest_date(conn) -> str | None:
    # substr(date)로 MAX를 구하면 전체 스캔(7초+)이므로, 인덱스로 최신일을 구한 뒤 최근 구간에서만 확인한다.
    mx = conn.execute("SELECT MAX(date) FROM price_history").fetchone()
    if not mx or not mx[0]:
        return None
    lower = (date.fromisoformat(str(mx[0])[:10]) - timedelta(days=30)).isoformat()
    row = conn.execute(
        "SELECT MAX(substr(date,1,10)) FROM price_history WHERE date >= ? AND close > 0 AND volume >= 0",
        (lower,),
    ).fetchone()
    return str(row[0]) if row and row[0] else None


def _load_series_snapshot_read(conn, start: str, end: str) -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
    """Load canonical daily candles grouped by code and latest listed metadata."""
    universe_rows = conn.execute(
        """
        SELECT DISTINCT ON (stock_code)
               stock_code, stock_name, market, market_cap, sector_large
        FROM stock_universe
        WHERE market IN ('KOSPI','유가증권','KOSDAQ','코스닥')
        ORDER BY stock_code, base_date DESC NULLS LAST, id DESC
        """
    ).fetchall()
    latest_universe = {str(row[0]): row for row in universe_rows}
    rows = []
    price_sql = """
        SELECT p.stock_code, p.date, p.close, p.volume,
               EXISTS (
                   SELECT 1 FROM semiconductor_valuestream sv
                   WHERE sv.stock_code = p.stock_code
               ) AS is_semiconductor,
               (SELECT sv.lv1 FROM semiconductor_valuestream sv
                WHERE sv.stock_code = p.stock_code LIMIT 1) AS sector_category_lv1,
               (SELECT sv.lv2 FROM semiconductor_valuestream sv
                WHERE sv.stock_code = p.stock_code LIMIT 1) AS sector_category_lv2
        FROM price_history p
        LEFT JOIN price_jump_audit a
          ON a.stock_code = p.stock_code AND a.event_date = substr(p.date,1,10)
        WHERE p.stock_code IN ({codes})
          AND (a.event_date IS NULL OR a.return_usable=1)
          AND p.close > 0
          AND p.volume >= 0
          AND p.open > 0 AND p.high > 0 AND p.low > 0
          AND p.high >= p.open AND p.high >= p.close AND p.high >= p.low
          AND p.low <= p.open AND p.low <= p.close AND p.low <= p.high
          AND NOT (p.volume=0 AND p.open=0 AND p.high=0 AND p.low=0)
          AND p.date >= ?
          AND p.date < ?
          AND p.close > 0
        ORDER BY p.stock_code, p.date
        """
    codes = list(latest_universe)
    for offset in range(0, len(codes), 200):
        code_chunk = codes[offset:offset + 200]
        placeholders = ",".join("?" for _ in code_chunk)
        rows.extend(conn.execute(
            price_sql.format(codes=placeholders),
            (*code_chunk, start, end + "~"),
        ).fetchall())
    rows.sort(key=lambda row: (str(row[0]), str(row[1])))
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        code = str(row[0])
        universe = latest_universe[code]
        item = grouped.setdefault(code, {
            "stock_code": code,
            "stock_name": universe[1] or code,
            "market": universe[2] or "",
            "market_cap": float(universe[3]) if universe[3] is not None else None,
            "sector_large": universe[4] or "미분류",
            "sector_group": "반도체" if row[4] else universe[4] or "미분류",
            "sector_category_lv1": row[5] or "",
            "sector_category_lv2": row[6] or "",
            "series": [],
        })
        item["series"].append({
            "date": str(row[1])[:10],
            "close": float(row[2]),
            "volume": float(row[3] or 0),
        })
    quality = {
        "usable_rows": len(rows),
        "usable_stocks": len(grouped),
    }
    return grouped, quality


@contextmanager
def _load_series_snapshot(conn):
    """Keep the universe read and all price chunks on one PostgreSQL snapshot."""
    if not isinstance(conn, PostgresCompatConnection):
        yield
        return

    started = False
    ended = False
    try:
        # PostgresCompatConnection runs connection setup SQL (including
        # statement_timeout and, for readonly connections,
        # default_transaction_read_only) before returning.  psycopg therefore
        # may already have an implicit transaction open even when the wrapper's
        # transaction state does not expose it.  End that setup transaction
        # unconditionally, then make SET TRANSACTION the first statement in a
        # fresh transaction; BEGIN ... ISOLATION is not safe here because it
        # can be sent while the setup transaction is still active.
        conn.commit()
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        started = True
        isolation = conn.execute("SHOW transaction_isolation").fetchone()
        if not isolation or str(isolation[0]).lower() != "repeatable read":
            raise RuntimeError(
                "surge-drop snapshot requires repeatable read; "
                f"database reported {isolation[0] if isolation else None!r}"
            )
        yield
        conn.commit()
        ended = True
    finally:
        if started and not ended:
            conn.rollback()


def _load_series(conn, start: str, end: str) -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
    with _load_series_snapshot(conn):
        return _load_series_snapshot_read(conn, start, end)


def _load_sector_series(conn, start: str, end: str) -> dict[tuple[str, str], list[tuple[str, float]]]:
    """Load persisted sector indices; only rows available on/before a signal can be used."""
    rows = conn.execute(
        """
        SELECT market, sector, substr(date,1,10), close
        FROM sector_index_daily
        WHERE date >= ? AND date < ?
          AND close > 0 AND sector IS NOT NULL AND sector <> ''
        ORDER BY market, sector, date
        """,
        (start, end + "~"),
    ).fetchall()
    # fetchall() materializes the result; do not keep PostgreSQL "idle in
    # transaction" while the Python grouping/backtest work runs.
    conn.commit()
    grouped: dict[tuple[str, str], list[tuple[str, float]]] = defaultdict(list)
    for row in rows:
        grouped[(str(row[0]), str(row[1]))].append((str(row[2]), float(row[3])))
    return grouped


def _load_flow_series(conn, start: str, end: str) -> dict[str, list[dict[str, float | str]]]:
    """Load current Kiwoom investor flow as turnover-normalized net flow.

    The Kiwoom table is the freshest source.  Raw net quantities are not
    comparable across stocks, so the signal uses foreign/institution net
    quantities divided by that day's accumulated traded quantity.
    """
    rows = conn.execute(
        """
        SELECT stock_code, substr(dt,1,10),
               COALESCE(acc_trde_qty,0), COALESCE(frgnr_invsr,0),
               COALESCE(orgn,0)
        FROM kiwoom_investor_daily
        WHERE dt >= ? AND dt < ?
        ORDER BY stock_code, dt
        """,
        (start, end + "~"),
    ).fetchall()
    # The rows are fully materialized before grouping, so the snapshot is no
    # longer needed and must be ended promptly on PostgreSQL.
    conn.commit()
    grouped: dict[str, list[dict[str, float | str]]] = defaultdict(list)
    for row in rows:
        volume = float(row[2] or 0)
        if volume <= 0:
            continue
        grouped[str(row[0])].append({
            "date": str(row[1]),
            "foreign_ratio": float(row[3] or 0) / volume,
            "institution_ratio": float(row[4] or 0) / volume,
        })
    return grouped


def _flow_snapshot(
    item: dict[str, Any],
    signal_date: str,
    flow_series: dict[str, list[dict[str, float | str]]],
    *,
    window: int = 20,
) -> dict[str, Any] | None:
    """Return point-in-time foreign/institution flow and its acceleration."""
    values = [row for row in flow_series.get(str(item["stock_code"]), []) if str(row["date"]) <= signal_date]
    if len(values) < window:
        return None
    recent = values[-window:]
    short = recent[-5:]
    prior = recent[:-5]
    foreign_5 = _avg([float(row["foreign_ratio"]) for row in short]) * 100
    institution_5 = _avg([float(row["institution_ratio"]) for row in short]) * 100
    foreign_20 = _avg([float(row["foreign_ratio"]) for row in recent]) * 100
    institution_20 = _avg([float(row["institution_ratio"]) for row in recent]) * 100
    prior_combined = _avg([
        float(row["foreign_ratio"]) + float(row["institution_ratio"])
        for row in prior
    ]) * 100 if prior else 0.0
    recent_combined = foreign_5 + institution_5
    acceleration = recent_combined - prior_combined
    return {
        "foreign_flow5_pct_turnover": round(foreign_5, 3),
        "institution_flow5_pct_turnover": round(institution_5, 3),
        "foreign_flow20_pct_turnover": round(foreign_20, 3),
        "institution_flow20_pct_turnover": round(institution_20, 3),
        "flow_acceleration_pct_turnover": round(acceleration, 3),
        "flow_ok": recent_combined > 0 and acceleration >= 0,
    }


def _market_key(market: str) -> str:
    return "KOSPI" if market in ("KOSPI", "유가증권") else "KOSDAQ" if market in ("KOSDAQ", "코스닥") else market


def _sector_group(item: dict[str, Any]) -> str:
    """Prefer a finer universe taxonomy for sector-shock detection."""
    if str(item.get("sector_group") or "") == "반도체":
        category = str(item.get("sector_category_lv2") or item.get("sector_category_lv1") or "").strip()
        if category and category not in {"미분류", "nan", "None"}:
            return f"반도체 / {category}"
    for key in ("sector_group", "sector_mid", "sector_small", "sector_large"):
        value = str(item.get(key) or "").strip()
        if value and value not in {"미분류", "nan", "None"}:
            return value
    return "미분류"


def _build_market_returns(groups: dict[str, dict[str, Any]]) -> dict[str, list[tuple[str, float]]]:
    """Build an equal-weight market return proxy from the same usable stock candles."""
    buckets: dict[tuple[str, str], list[float]] = defaultdict(list)
    for item in groups.values():
        market = _market_key(str(item.get("market") or ""))
        series = item["series"]
        for prev, cur in zip(series, series[1:]):
            if prev["close"] > 0 and cur["close"] > 0:
                buckets[(market, cur["date"])].append(cur["close"] / prev["close"] - 1.0)
    grouped: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for (market, trade_date), values in sorted(buckets.items()):
        grouped[market].append((trade_date, _avg(values)))
    return grouped


def _build_sector_returns(groups: dict[str, dict[str, Any]]) -> dict[tuple[str, str], list[tuple[str, float]]]:
    """Build equal-weight sector returns so a sector-wide shock is measurable."""
    buckets: dict[tuple[tuple[str, str], str], list[float]] = defaultdict(list)
    for item in groups.values():
        sector = _sector_group(item)
        if not sector or sector == "미분류":
            continue
        group = (_market_key(str(item.get("market") or "")), sector)
        series = item["series"]
        for prev, cur in zip(series, series[1:]):
            if prev["close"] > 0 and cur["close"] > 0:
                buckets[(group, cur["date"])].append(cur["close"] / prev["close"] - 1.0)
    grouped: dict[tuple[str, str], list[tuple[str, float]]] = defaultdict(list)
    for (group, trade_date), values in sorted(buckets.items()):
        grouped[group].append((trade_date, _avg(values)))
    return grouped


def _build_market_stress(market_returns: dict[Any, list[tuple[str, float]]]) -> dict[tuple[Any, str], dict[str, Any]]:
    """Identify stress days using only the preceding 252 two-session returns.

    This follows the video idea more closely than a fixed stock drop: a stock is
    evaluated only when its market is under an unusually broad two-session shock.
    The threshold is point-in-time; future observations never enter the cutoff.
    """
    stress: dict[tuple[Any, str], dict[str, Any]] = {}
    for market, values in market_returns.items():
        for idx in range(2, len(values)):
            current = (1 + values[idx - 1][1]) * (1 + values[idx][1]) - 1
            history = [
                (1 + values[prior - 1][1]) * (1 + values[prior][1]) - 1
                for prior in range(2, idx)
            ][-252:]
            threshold = _quantile(history, 0.10) if len(history) >= 20 else None
            stress[(market, values[idx][0])] = {
                "market_two_day_pct": round(current * 100, 2),
                "market_stress_threshold_pct": round((threshold or 0) * 100, 2),
                "market_stress": bool(threshold is not None and current <= threshold and current < 0),
            }
    return stress


def _build_market_regimes(
    groups: dict[str, dict[str, Any]],
    market_returns: dict[str, list[tuple[str, float]]],
    market_stress: dict[tuple[str, str], dict[str, Any]],
) -> dict[tuple[str, str], dict[str, Any]]:
    """Classify market state using point-in-time trend and breadth only."""
    breadth: dict[tuple[str, str], list[bool]] = defaultdict(list)
    for item in groups.values():
        market = _market_key(str(item.get("market") or ""))
        series = item["series"]
        for idx in range(19, len(series)):
            closes = [row["close"] for row in series[idx - 19:idx + 1]]
            breadth[(market, series[idx]["date"])].append(series[idx]["close"] > _avg(closes))
    regimes: dict[tuple[str, str], dict[str, Any]] = {}
    for market, values in market_returns.items():
        levels = [1.0]
        for _, daily_return in values:
            levels.append(levels[-1] * (1.0 + daily_return))
        dates = [day for day, _ in values]
        for idx, day in enumerate(dates):
            if idx < 60:
                continue
            level = levels[idx + 1]
            return20 = (level / levels[idx - 19] - 1.0) * 100
            return60 = (level / levels[idx - 59] - 1.0) * 100
            breadth_values = breadth.get((market, day), [])
            breadth20 = _avg([1.0 if value else 0.0 for value in breadth_values]) * 100 if breadth_values else None
            stress = market_stress.get((market, day), {})
            if return20 < 0 and return60 < 0 and (breadth20 is None or breadth20 < 40):
                regime, action = "방어", "신규 롱 중단·현금 우선"
            elif stress.get("market_stress") and return60 > 0:
                regime, action = "급락 후 반등", "강한 카테고리만 분할 진입"
            elif return20 > 0 and (breadth20 is None or breadth20 >= 50):
                regime, action = "회복", "선도 카테고리 재진입"
            else:
                regime, action = "중립", "선별 진입"
            regimes[(market, day)] = {
                "regime": regime,
                "action": action,
                "market_return20_pct": round(return20, 2),
                "market_return60_pct": round(return60, 2),
                "breadth20_pct": round(breadth20, 2) if breadth20 is not None else None,
                "market_stress": bool(stress.get("market_stress")),
            }
    return regimes


def _relative_strength_snapshot(
    item: dict[str, Any],
    signal_date: str,
    market_returns: dict[str, list[tuple[str, float]]],
    *,
    window: int = 60,
) -> dict[str, Any] | None:
    """Measure market-relative upside capture and downside resilience at a point in time."""
    return _relative_strength_snapshot_against(
        item, signal_date, market_returns.get(_market_key(str(item.get("market") or ""))), window=window
    )


def _relative_strength_snapshot_against(
    item: dict[str, Any],
    signal_date: str,
    benchmark: list[tuple[str, float]] | None,
    *,
    window: int = 60,
    prefix: str = "relative",
) -> dict[str, Any] | None:
    """Measure stock strength against one point-in-time benchmark series."""
    series = item["series"]
    eligible = [row for row in series if row["date"] <= signal_date]
    if len(eligible) <= window:
        return None
    stock_daily = {
        cur["date"]: cur["close"] / prev["close"] - 1.0
        for prev, cur in zip(eligible, eligible[1:])
        if prev["close"] > 0 and cur["close"] > 0
    }
    benchmark_rows = [(d, r) for d, r in (benchmark or []) if d <= signal_date][-window:]
    common = [(d, stock_daily[d], r) for d, r in benchmark_rows if d in stock_daily]
    if len(common) < max(20, window // 2):
        return None
    stock_cumulative = 1.0
    market_cumulative = 1.0
    for _, stock_return, market_return in common:
        stock_cumulative *= 1.0 + stock_return
        market_cumulative *= 1.0 + market_return
    market_values = sorted(row[2] for row in common)
    down_cut = market_values[max(0, int(len(market_values) * 0.2) - 1)]
    up_cut = market_values[min(len(market_values) - 1, int(len(market_values) * 0.8))]
    down_days = [row for row in common if row[2] <= down_cut]
    up_days = [row for row in common if row[2] >= up_cut]
    downside_resilience = _avg([stock_return - market_return for _, stock_return, market_return in down_days])
    upside_capture = _avg([stock_return - market_return for _, stock_return, market_return in up_days])
    relative_return = (stock_cumulative / market_cumulative - 1.0) * 100.0
    return {
        f"{prefix}_return60_pct": round(relative_return, 2),
        f"{prefix}_downside_resilience_pct": round(downside_resilience * 100, 2),
        f"{prefix}_upside_capture_pct": round(upside_capture * 100, 2),
        f"{prefix}_strength_ok": relative_return > 0 and downside_resilience >= 0 and upside_capture >= 0,
    }


def _benchmark_momentum(
    benchmark: list[tuple[str, float]] | None,
    signal_date: str,
    *,
    window: int = 20,
    exclude_recent: int = 2,
) -> dict[str, Any] | None:
    """Point-in-time category momentum used to distinguish leadership from a dead-cat bounce."""
    eligible = [(day, ret) for day, ret in (benchmark or []) if day <= signal_date]
    if exclude_recent:
        eligible = eligible[:-exclude_recent]
    rows = eligible[-window:]
    if len(rows) < max(10, window // 2):
        return None
    cumulative = 1.0
    for _, ret in rows:
        cumulative *= 1.0 + ret
    return {
        "category_return20_pct": round((cumulative - 1.0) * 100.0, 2),
        "category_momentum_ok": cumulative > 1.0,
        "category_observations": len(rows),
    }


def _sector_snapshot(
    item: dict[str, Any],
    signal_date: str,
    sector_series: dict[tuple[str, str], list[tuple[str, float]]],
    *,
    window: int = 20,
) -> dict[str, Any] | None:
    """Return a point-in-time sector trend/rank snapshot for one stock signal."""
    sector = str(item.get("sector_large") or "미분류")
    market = str(item.get("market") or "")
    own = sector_series.get((market, sector), [])
    own_pos = bisect_right(own, (signal_date, float("inf"))) - 1
    if own_pos < window:
        return None
    own_return = _pct(own[own_pos][1], own[own_pos - window][1])
    peers: list[float] = []
    for (peer_market, _), values in sector_series.items():
        if peer_market != market:
            continue
        peer_pos = bisect_right(values, (signal_date, float("inf"))) - 1
        if peer_pos >= window:
            peers.append(_pct(values[peer_pos][1], values[peer_pos - window][1]))
    if not peers:
        return None
    rank = 1 + sum(value > own_return for value in peers)
    rank_pct = rank / len(peers)
    return {
        "sector_large": sector,
        "sector_return20_pct": round(own_return, 2),
        "sector_rank": rank,
        "sector_count": len(peers),
        "sector_rank_pct": round(rank_pct * 100, 2),
        "sector_leader": own_return > 0 and rank_pct <= 0.30,
    }


def _avg(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _pct(a: float, b: float) -> float:
    return (a / b - 1.0) * 100.0 if b else 0.0


def _signal_at(
    item: dict[str, Any],
    idx: int,
    *,
    lookback: int,
    crash_days: int,
    min_runup: float,
    min_crash: float,
    sector_snapshot: dict[str, Any] | None = None,
    require_crash: bool = True,
) -> dict[str, Any] | None:
    series = item["series"]
    if idx < max(lookback, crash_days, 60) or idx + 1 > len(series):
        return None
    closes = [x["close"] for x in series]
    volumes = [x["volume"] for x in series]
    pre_end = idx - crash_days
    base = closes[idx - lookback]
    pre_crash = closes[idx - crash_days]
    crash_return = _pct(closes[idx], pre_crash)
    runup_window = closes[idx - lookback:pre_end + 1]
    peak = max(runup_window)
    peak_idx = idx - lookback + runup_window.index(peak)
    runup = _pct(peak, base)
    total_return = _pct(closes[idx], base)
    drawdown_from_peak = _pct(closes[idx], peak)
    if runup < min_runup or (require_crash and crash_return > -abs(min_crash)):
        return None

    ma20 = _avg(closes[idx - 19:idx + 1])
    ma60 = _avg(closes[idx - 59:idx + 1])
    slope_base = _avg(closes[idx - 39:idx - 19])
    slope_recent = _avg(closes[idx - 19:idx + 1])
    slope20 = _pct(slope_recent, slope_base)
    pre_vol = _avg(volumes[idx - 20:idx - crash_days])
    crash_vol = _avg(volumes[pre_end + 1:idx + 1])
    volume_ratio = crash_vol / pre_vol if pre_vol > 0 else None

    score = 0
    reasons: list[str] = []
    if closes[idx] > ma60:
        score += 25
        reasons.append("현재가가 60일선 위")
    if ma20 > ma60:
        score += 20
        reasons.append("20일선이 60일선 위")
    if slope20 > 0:
        score += 20
        reasons.append("중기 기울기 상승")
    if total_return > 0:
        score += 15
        reasons.append("전체 기간 수익률 양수")
    if drawdown_from_peak > -35:
        score += 10
        reasons.append("고점 대비 조정폭이 과도하지 않음")
    if volume_ratio is not None and volume_ratio <= 2.0:
        score += 10
        reasons.append("급락 거래량이 평균 대비 과열되지 않음")

    label = "상승 지속 후보" if score >= 70 else "반등 확인 필요" if score >= 50 else "추세 훼손 주의"
    return {
        "stock_code": item["stock_code"],
        "stock_name": item["stock_name"],
        "market": item["market"],
        "market_cap_억": item["market_cap"],
        "signal_date": series[idx]["date"],
        "peak_date": series[peak_idx]["date"],
        "peak_price": round(peak, 2),
        "current_price": round(closes[idx], 2),
        "lookback_runup_pct": round(runup, 2),
        "period_return_pct": round(total_return, 2),
        "two_day_crash_pct": round(crash_return, 2),
        "drawdown_from_peak_pct": round(drawdown_from_peak, 2),
        "ma20": round(ma20, 2),
        "ma60": round(ma60, 2),
        "slope20_pct": round(slope20, 2),
        "crash_volume_ratio": round(volume_ratio, 2) if volume_ratio is not None else None,
        "continuation_score": score,
        "continuation_label": label,
        "reasons": reasons,
    }


def _attach_sector(signal: dict[str, Any], snapshot: dict[str, Any] | None) -> dict[str, Any]:
    if snapshot:
        signal.update(snapshot)
        if snapshot.get("sector_leader"):
            signal["reasons"].append("주도섹터(20일 수익률 상위 30%)")
    return signal


def _attach_relative(signal: dict[str, Any], snapshot: dict[str, Any] | None) -> dict[str, Any]:
    if snapshot:
        signal.update(snapshot)
        if snapshot.get("relative_strength_ok"):
            signal["reasons"].append("시장 대비 상승·하락 반응이 강함")
    return signal


def _condition1(signal: dict[str, Any]) -> bool:
    """Sustained rise plus sector-shock resilience."""
    price_trend = (
        signal["current_price"] > signal["ma60"]
        and signal["ma20"] > signal["ma60"]
        and signal["slope20_pct"] > 0
        and signal["period_return_pct"] > 0
        and bool(signal.get("category_momentum_ok"))
    )
    return (
        signal["continuation_score"] >= 90
        and price_trend
        and signal["drawdown_from_peak_pct"] > -25
        and bool(signal.get("sector_relative_strength_ok"))
    )


def _condition2(signal: dict[str, Any]) -> bool:
    """Sustained rise, sharp stock drop, but trend structure remains intact."""
    price_trend = (
        signal["current_price"] > signal["ma60"]
        and signal["ma20"] > signal["ma60"]
        and signal["slope20_pct"] > 0
        and signal["period_return_pct"] > 0
    )
    return (
        signal["continuation_score"] >= 90
        and price_trend
        and signal["two_day_crash_pct"] <= -10
        and signal["drawdown_from_peak_pct"] > -30
        and (signal.get("crash_volume_ratio") is None or signal["crash_volume_ratio"] <= 3.0)
        and bool(signal.get("category_momentum_ok"))
    )


def _quality_gate(signal: dict[str, Any], variant: str) -> bool:
    """Avoid low-price/small-cap outliers dominating the proposed live screen."""
    if variant not in {"sector_resilient", "post_crash", "jackpot", "category_led"}:
        return True
    return float(signal.get("current_price") or 0) >= 5000 and float(signal.get("market_cap_억") or 0) >= 1000


def _variant_passes(signal: dict[str, Any], variant: str) -> bool:
    if not _quality_gate(signal, variant):
        return False
    if variant in {"base", "short_runup"}:
        return True
    trend_ok = signal["continuation_score"] >= 70
    sector_ok = bool(signal.get("sector_leader"))
    relative_ok = bool(signal.get("relative_strength_ok"))
    if variant == "trend":
        return trend_ok
    if variant == "sector":
        return sector_ok
    if variant == "sector_trend":
        return trend_ok and sector_ok
    if variant == "relative":
        return relative_ok
    if variant == "flow":
        return trend_ok and sector_ok and bool(signal.get("flow_ok"))
    if variant == "sector_resilient":
        return _condition1(signal) and sector_ok and bool(signal.get("flow_ok"))
    if variant == "post_crash":
        return _condition2(signal) and bool(signal.get("flow_ok"))
    if variant == "jackpot":
        return ((_condition1(signal) and sector_ok) or _condition2(signal)) and bool(signal.get("flow_ok"))
    if variant == "category_led":
        return ((_condition1(signal) and sector_ok) or _condition2(signal)) and bool(signal.get("flow_ok"))
    if variant == "full":
        return trend_ok and sector_ok and relative_ok
    raise ValueError(f"unknown surge-drop variant: {variant}")


def _trade_exit(
    series: list[dict[str, Any]],
    entry_idx: int,
    exit_idx: int,
    *,
    stop_loss_pct: float | None,
    trailing_stop_pct: float | None,
    trailing_arm_pct: float = 5.0,
) -> tuple[float, str, str]:
    """Apply close-based risk exits without using any candle after the exit decision."""
    entry = series[entry_idx]["close"]
    peak = entry
    for idx in range(entry_idx + 1, exit_idx + 1):
        close = series[idx]["close"]
        peak = max(peak, close)
        if stop_loss_pct is not None and close <= entry * (1 - stop_loss_pct / 100):
            return entry * (1 - stop_loss_pct / 100), series[idx]["date"], "stop_loss"
        if trailing_stop_pct is not None and peak >= entry * (1 + trailing_arm_pct / 100):
            line = peak * (1 - trailing_stop_pct / 100)
            if close <= line:
                return line, series[idx]["date"], "trailing_stop"
    return series[exit_idx]["close"], series[exit_idx]["date"], "time_exit"


def _portfolio_stats(trades: list[dict[str, Any]], max_positions: int) -> dict[str, Any]:
    """Slot-based portfolio simulation: equal slots, capacity limits, realized exits."""
    if max_positions <= 0:
        return {"portfolio_return_pct": None, "portfolio_max_drawdown_pct": None, "portfolio_executed_trades": 0, "portfolio_skipped_capacity": 0}
    slots = [1.0 / max_positions for _ in range(max_positions)]
    active: list[dict[str, Any]] = []
    equity = sum(slots)
    peak_equity = equity
    max_drawdown = 0.0
    skipped = 0
    executed = 0
    ordered = sorted(trades, key=lambda row: (row["entry_date"], -row["score"]))
    for trade in ordered:
        for position in list(active):
            if position["exit_date"] <= trade["entry_date"]:
                slots[position["slot"]] *= 1.0 + position["return_pct"] / 100.0
                active.remove(position)
                equity = sum(slots)
                peak_equity = max(peak_equity, equity)
                max_drawdown = min(max_drawdown, (equity / peak_equity - 1.0) * 100.0)
        available = next((idx for idx, value in enumerate(slots) if not any(p["slot"] == idx for p in active)), None)
        if available is None:
            skipped += 1
            continue
        active.append({"slot": available, "exit_date": trade["exit_date"], "return_pct": trade["return_pct"]})
        executed += 1
    for position in active:
        slots[position["slot"]] *= 1.0 + position["return_pct"] / 100.0
    equity = sum(slots)
    return {
        "portfolio_return_pct": round((equity - 1.0) * 100.0, 2),
        "portfolio_max_drawdown_pct": round(max_drawdown, 2),
        "portfolio_executed_trades": executed,
        "portfolio_skipped_capacity": skipped,
    }


def _concentration_stats(trades: list[dict[str, Any]], max_positions: int) -> dict[str, Any]:
    """Show whether headline performance depends on a tiny number of wins."""
    ranked = sorted(enumerate(trades), key=lambda pair: float(pair[1]["return_pct"]), reverse=True)
    returns = [float(row["return_pct"]) for _, row in ranked]
    positive = [value for value in returns if value > 0]
    total_positive = sum(positive)
    without_top1 = [row for idx, row in enumerate(trades) if idx not in {ranked[0][0]}] if ranked else []
    without_top5 = [row for idx, row in enumerate(trades) if idx not in {item[0] for item in ranked[:5]}]
    return {
        "top_trade_return_pct": round(returns[0], 2) if returns else None,
        "top5_positive_share_pct": round(sum(positive[:5]) / total_positive * 100, 2) if total_positive else None,
        "portfolio_return_ex_top1_pct": _portfolio_stats(without_top1, max_positions)["portfolio_return_pct"] if ranked else None,
        "portfolio_return_ex_top5_pct": _portfolio_stats(without_top5, max_positions)["portfolio_return_pct"] if len(returns) >= 5 else None,
    }


def _parameters(
    lookback_sessions: int,
    min_runup_pct: float,
    min_crash_pct: float,
) -> dict[str, Any]:
    return {
        "lookback_sessions": lookback_sessions,
        "crash_days": 2,
        "min_runup_pct": min_runup_pct,
        "min_crash_pct": min_crash_pct,
        "price_basis": "price_history + canonical OHLCV gates + price_jump_audit.return_usable",
    }


def _new_backtest_context(
    groups: dict[str, dict[str, Any]],
    quality: dict[str, int] | None,
    sector_series: dict[tuple[str, str], list[tuple[str, float]]],
    market_returns: dict[str, list[tuple[str, float]]],
    sector_returns: dict[tuple[str, str], list[tuple[str, float]]],
    flow_series: dict[str, list[dict[str, float | str]]],
) -> dict[str, Any]:
    """Shared, request-scoped derived data for one or more backtests.

    The value-producing helpers remain the source of truth.  This only moves
    their existing results into a shared context; it deliberately does not
    replace their arithmetic or change their iteration order.
    """
    market_stress = _build_market_stress(market_returns)
    sector_stress = _build_market_stress(sector_returns)
    return {
        "groups": groups,
        "quality": quality,
        "sector_series": sector_series,
        "market_returns": market_returns,
        "sector_returns": sector_returns,
        "flow_series": flow_series,
        "market_stress": market_stress,
        "sector_stress": sector_stress,
        "market_regimes": _build_market_regimes(groups, market_returns, market_stress),
        "sector_cache": {},
        "relative_cache": {},
        "sector_relative_cache": {},
        "category_momentum_cache": {},
        "flow_cache": {},
        "signal_cache": {},
    }


def _run_candidates(
    conn,
    *,
    as_of: str,
    lookback_sessions: int,
    min_runup_pct: float,
    min_crash_pct: float,
    limit: int,
) -> dict[str, Any]:
    # Calendar padding covers the requested number of trading sessions around holidays.
    start = (date.fromisoformat(as_of) - timedelta(days=max(lookback_sessions * 3, 220))).isoformat()
    groups, quality = _load_series(conn, start, as_of)
    sector_series = _load_sector_series(conn, start, as_of)
    market_returns = _build_market_returns(groups)
    flow_series = _load_flow_series(conn, start, as_of)
    items = []
    for item in groups.values():
        if not item["series"] or item["series"][-1]["date"] != as_of:
            continue
        signal = _signal_at(
            item, len(item["series"]) - 1, lookback=lookback_sessions,
            crash_days=2, min_runup=min_runup_pct, min_crash=min_crash_pct,
        )
        if signal:
            _attach_sector(signal, _sector_snapshot(item, as_of, sector_series))
            _attach_relative(signal, _relative_strength_snapshot(item, as_of, market_returns))
            flow = _flow_snapshot(item, as_of, flow_series)
            if flow:
                signal.update(flow)
            items.append(signal)
    items.sort(key=lambda x: (x["continuation_score"], x["lookback_runup_pct"]), reverse=True)
    return {
        "as_of": as_of,
        "parameters": _parameters(lookback_sessions, min_runup_pct, min_crash_pct),
        "quality": quality,
        "count": len(items),
        "items": items[:limit],
    }


def _run_strategy_candidates(conn, *, as_of: str, limit: int) -> dict[str, Any]:
    """Apply the video-style sector-shock and within-sector strength strategy."""
    start = (date.fromisoformat(as_of) - timedelta(days=300)).isoformat()
    groups, quality = _load_series(conn, start, as_of)
    sector_series = _load_sector_series(conn, start, as_of)
    market_returns = _build_market_returns(groups)
    sector_returns = _build_sector_returns(groups)
    market_stress = _build_market_stress(market_returns)
    sector_stress = _build_market_stress(sector_returns)
    market_regimes = _build_market_regimes(groups, market_returns, market_stress)
    flow_series = _load_flow_series(conn, start, as_of)
    items = []
    for item in groups.values():
        if not item["series"] or item["series"][-1]["date"] != as_of:
            continue
        market = _market_key(str(item.get("market") or ""))
        market_regime = market_regimes.get((market, as_of))
        sector = _sector_group(item)
        sector_event = sector_stress.get(((market, sector), as_of)) if sector and sector != "미분류" else None
        market_event = market_stress.get((market, as_of))
        stress = sector_event or market_event
        if not stress or not stress["market_stress"]:
            continue
        idx = len(item["series"]) - 1
        signal = _signal_at(
            item, idx, lookback=120, crash_days=2,
            min_runup=60, min_crash=10, require_crash=False,
        )
        if not signal:
            continue
        signal.update(stress)
        if market_regime:
            signal.update({f"market_{key}": value for key, value in market_regime.items()})
        signal["stress_scope"] = "sector" if sector_event else "market"
        signal["stress_group"] = f"{market} / {sector}" if sector_event else market
        signal["sector_group"] = sector
        _attach_sector(signal, _sector_snapshot(item, as_of, sector_series))
        _attach_relative(signal, _relative_strength_snapshot(item, as_of, market_returns))
        sector_relative = _relative_strength_snapshot_against(
            item, as_of, sector_returns.get((market, sector)), prefix="sector_relative"
        )
        if sector_relative:
            signal.update(sector_relative)
            if sector_relative.get("sector_relative_strength_ok"):
                signal["reasons"].append("급락 섹터 안에서 상대적으로 강함")
        category_momentum = _benchmark_momentum(sector_returns.get((market, sector)), as_of)
        if category_momentum:
            signal.update(category_momentum)
        flow = _flow_snapshot(item, as_of, flow_series)
        if flow:
            signal.update(flow)
        if _variant_passes(signal, "category_led"):
            signal["strategy_branch"] = "조건1_선방" if _condition1(signal) else "조건2_급락후지속"
            items.append(signal)
    items.sort(key=lambda row: (
        row.get("relative_return60_pct", -999),
        row.get("flow_acceleration_pct_turnover", -999),
        row.get("continuation_score", 0),
    ), reverse=True)
    stress_state = {}
    for market in ("KOSPI", "KOSDAQ"):
        if (market, as_of) in market_stress:
            stress_state[market] = market_stress[(market, as_of)]
    return {
        "as_of": as_of,
        "parameters": {
            "runup_window_sessions": 120,
            "min_runup_pct": 60,
            "branches": {
                "조건1_선방": "상승 지속 + 급락 섹터 내부 상대강도·추세 모두 통과",
                "조건2_급락후지속": "상승 지속 + 종목 2일 -10% 이하 + 추세 구조 유지",
            },
            "stress_definition": "시장 또는 섹터별 2일 equal-weight 수익률이 과거 10퍼센타일 이하인 날",
            "sector_relative_strength_required": True,
            "stock_crash_required": False,
            "quality_gate": "현재가 5,000원 이상·시가총액 1,000억원 이상",
        },
        "quality": quality,
        "market_stress": stress_state,
        "market_regime": {market: market_regimes.get((market, as_of)) for market in ("KOSPI", "KOSDAQ") if (market, as_of) in market_regimes},
        "sector_stress_count": sum(1 for (group, day), value in sector_stress.items() if day == as_of and value["market_stress"]),
        "count": len(items),
        "items": items[:limit],
    }


def _strategy_data_status(conn, as_of: str) -> dict[str, Any]:
    flow_row = conn.execute(
        "SELECT MAX(substr(dt,1,10)), COUNT(DISTINCT stock_code) FROM kiwoom_investor_daily "
        "WHERE substr(dt,1,10) <= ?", (as_of,),
    ).fetchone()
    short_row = conn.execute(
        "SELECT MAX(CASE WHEN length(bas_dt)=8 THEN substr(bas_dt,1,4)||'-'||substr(bas_dt,5,2)||'-'||substr(bas_dt,7,2) "
        "ELSE substr(bas_dt,1,10) END), COUNT(DISTINCT stock_code) FROM short_sell_daily "
        "WHERE (CASE WHEN length(bas_dt)=8 THEN substr(bas_dt,1,4)||'-'||substr(bas_dt,5,2)||'-'||substr(bas_dt,7,2) "
        "ELSE substr(bas_dt,1,10) END) <= ?", (as_of,),
    ).fetchone()
    flow_latest = str(flow_row[0]) if flow_row and flow_row[0] else None
    short_latest = str(short_row[0]) if short_row and short_row[0] else None
    return {
        "price_latest": _latest_date(conn),
        "investor_flow_latest": flow_latest,
        "investor_flow_stocks": int(flow_row[1] or 0) if flow_row else 0,
        "short_sell_latest": short_latest,
        "short_sell_stocks": int(short_row[1] or 0) if short_row else 0,
        "strategy_inputs_ready": bool(_latest_date(conn) and flow_latest),
        "short_sell_is_context_only": True,
    }


def _quantile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    values = sorted(values)
    pos = (len(values) - 1) * q
    lo, hi = int(pos), min(int(pos) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (pos - lo)


def _backtest(
    conn,
    *,
    start: str,
    end: str,
    lookback_sessions: int,
    min_runup_pct: float,
    min_crash_pct: float,
    hold_days: int,
    variant: str = "base",
    groups: dict[str, dict[str, Any]] | None = None,
    quality: dict[str, int] | None = None,
    sector_series: dict[tuple[str, str], list[tuple[str, float]]] | None = None,
    round_trip_cost_bps: float = 0.0,
    risk_managed: bool = False,
    max_positions: int = 10,
    stop_loss_pct: float = 8.0,
    trailing_stop_pct: float = 15.0,
    market_returns: dict[str, list[tuple[str, float]]] | None = None,
    sector_returns: dict[tuple[str, str], list[tuple[str, float]]] | None = None,
    flow_series: dict[str, list[dict[str, float | str]]] | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    load_start = (date.fromisoformat(start) - timedelta(days=max(lookback_sessions * 3, 220))).isoformat()
    load_end = (date.fromisoformat(end) + timedelta(days=hold_days * 3 + 20)).isoformat()
    if groups is None:
        groups, quality = _load_series(conn, load_start, load_end)
    if sector_series is None:
        sector_series = _load_sector_series(conn, load_start, load_end)
    if market_returns is None:
        market_returns = _build_market_returns(groups)
    if sector_returns is None:
        sector_returns = _build_sector_returns(groups)
    if flow_series is None:
        flow_series = _load_flow_series(conn, load_start, load_end)
    if context is None:
        context = _new_backtest_context(
            groups, quality, sector_series, market_returns, sector_returns, flow_series
        )
    market_stress = context["market_stress"]
    sector_stress = context["sector_stress"]
    market_regimes = context["market_regimes"]
    trades = []
    sector_cache = context["sector_cache"]
    relative_cache = context["relative_cache"]
    sector_relative_cache = context["sector_relative_cache"]
    category_momentum_cache = context["category_momentum_cache"]
    flow_cache = context["flow_cache"]
    signal_cache = context["signal_cache"]
    for item in groups.values():
        series = item["series"]
        last_signal_idx = -10_000
        for idx, candle in enumerate(series):
            if candle["date"] < start or candle["date"] > end:
                continue
            require_crash = variant in {"base", "short_runup", "trend", "sector", "sector_trend", "relative", "flow", "full", "post_crash"}
            signal_key = (item["stock_code"], idx, lookback_sessions, min_runup_pct, min_crash_pct, require_crash)
            if signal_key not in signal_cache:
                signal_cache[signal_key] = _signal_at(
                    item, idx, lookback=lookback_sessions, crash_days=2,
                    min_runup=min_runup_pct, min_crash=min_crash_pct,
                    require_crash=require_crash,
                )
            cached_signal = signal_cache[signal_key]
            if not cached_signal:
                continue
            # Per-run enrichment mutates the signal (including reasons).  Keep
            # the cached base immutable so configs cannot affect one another.
            signal = {**cached_signal, "reasons": list(cached_signal["reasons"])}
            market_key = _market_key(str(item.get("market") or ""))
            regime = market_regimes.get((market_key, candle["date"]))
            if regime:
                signal.update({f"market_{key}": value for key, value in regime.items()})
            if variant in {"jackpot", "sector_resilient", "post_crash", "category_led"}:
                sector_key = _sector_group(item)
                stress = sector_stress.get(((market_key, sector_key), candle["date"])) or market_stress.get((market_key, candle["date"]))
                if not stress or not stress["market_stress"]:
                    continue
                signal.update(stress)
            sector_key = (str(item.get("market") or ""), str(item.get("sector_large") or ""), candle["date"])
            if sector_key not in sector_cache:
                sector_cache[sector_key] = _sector_snapshot(item, candle["date"], sector_series)
            _attach_sector(signal, sector_cache[sector_key])
            relative_key = (str(item.get("market") or ""), item["stock_code"], candle["date"])
            if relative_key not in relative_cache:
                relative_cache[relative_key] = _relative_strength_snapshot(item, candle["date"], market_returns)
            _attach_relative(signal, relative_cache[relative_key])
            sector_group_key = (_market_key(str(item.get("market") or "")), _sector_group(item))
            sector_relative_key = (item["stock_code"], candle["date"], sector_group_key)
            if sector_relative_key not in sector_relative_cache:
                sector_relative_cache[sector_relative_key] = _relative_strength_snapshot_against(
                    item, candle["date"], sector_returns.get(sector_group_key), prefix="sector_relative"
                )
            sector_relative = sector_relative_cache[sector_relative_key]
            if sector_relative:
                signal.update(sector_relative)
                if sector_relative.get("sector_relative_strength_ok"):
                    signal["reasons"].append("급락 섹터 안에서 상대적으로 강함")
            category_key = (sector_group_key, candle["date"])
            if category_key not in category_momentum_cache:
                category_momentum_cache[category_key] = _benchmark_momentum(
                    sector_returns.get(sector_group_key), candle["date"]
                )
            category_momentum = category_momentum_cache[category_key]
            if category_momentum:
                signal.update(category_momentum)
            flow_key = (item["stock_code"], candle["date"])
            if flow_key not in flow_cache:
                flow_cache[flow_key] = _flow_snapshot(item, candle["date"], flow_series)
            if flow_cache[flow_key]:
                signal.update(flow_cache[flow_key])
                if flow_cache[flow_key].get("flow_ok"):
                    signal["reasons"].append("최근 5일 외국인·기관 수급 개선")
            if not _variant_passes(signal, variant) or idx - last_signal_idx < hold_days:
                continue
            entry_idx = idx + 1
            exit_idx = entry_idx + hold_days
            if exit_idx >= len(series):
                continue
            entry = series[entry_idx]["close"]
            exit_price, actual_exit_date, exit_reason = _trade_exit(
                series, entry_idx, exit_idx,
                stop_loss_pct=stop_loss_pct if risk_managed else None,
                trailing_stop_pct=trailing_stop_pct if risk_managed else None,
            )
            if entry <= 0 or exit_price <= 0:
                continue
            last_signal_idx = idx
            trades.append({
                "stock_code": item["stock_code"],
                "signal_date": candle["date"],
                "entry_date": series[entry_idx]["date"],
                "exit_date": actual_exit_date,
                "exit_reason": exit_reason,
                "score": signal["continuation_score"],
                "return_pct": round((exit_price / entry - 1) * 100 - round_trip_cost_bps / 100, 2),
            })
    returns = [t["return_pct"] for t in trades]
    wins = [x for x in returns if x > 0]
    qualified_returns = [t["return_pct"] for t in trades if t["score"] >= 70]
    qualified_wins = [x for x in qualified_returns if x > 0]
    return {
        "period": {"start": start, "end": end},
        "parameters": {
            **_parameters(lookback_sessions, min_runup_pct, min_crash_pct),
            "hold_days": hold_days,
            "variant": variant,
            "risk_managed": risk_managed,
            "round_trip_cost_bps": round_trip_cost_bps,
            "max_positions": max_positions,
            "stop_loss_pct": stop_loss_pct if risk_managed else None,
            "trailing_stop_pct": trailing_stop_pct if risk_managed else None,
        },
        "quality": quality,
        "trades": len(trades),
        "win_rate_pct": round(len(wins) / len(returns) * 100, 2) if returns else None,
        "average_return_pct": round(mean(returns), 2) if returns else None,
        "median_return_pct": round(median(returns), 2) if returns else None,
        "p25_return_pct": round(_quantile(returns, 0.25), 2) if returns else None,
        "p75_return_pct": round(_quantile(returns, 0.75), 2) if returns else None,
        "best_return_pct": round(max(returns), 2) if returns else None,
        "worst_return_pct": round(min(returns), 2) if returns else None,
        "continuation_candidates": len(qualified_returns),
        "continuation_win_rate_pct": round(len(qualified_wins) / len(qualified_returns) * 100, 2) if qualified_returns else None,
        "continuation_average_return_pct": round(mean(qualified_returns), 2) if qualified_returns else None,
        "continuation_median_return_pct": round(median(qualified_returns), 2) if qualified_returns else None,
        "stop_loss_exits": sum(t["exit_reason"] == "stop_loss" for t in trades),
        "trailing_stop_exits": sum(t["exit_reason"] == "trailing_stop" for t in trades),
        **_portfolio_stats(trades, max_positions),
        **_concentration_stats(trades, max_positions),
        "note": "신호일 종가 확정 후 다음 거래일 종가 진입, 보유기간 종료일 종가 청산. 현재 유니버스 기준이라 생존자 편향이 있습니다.",
    }


_SWR_TTL = 600
_EXPENSIVE_SWR_TTL = 1800
# A cold, implicit two-year run walks every listed stock synchronously and can
# outlive the reverse-proxy request window (reported as HTTP 502).  Explicit
# start/end requests retain their requested period; the screen's initial run
# uses a bounded research window while still loading the full warm-up history
# required by the 120-session signal.
_DEFAULT_BACKTEST_DAYS = 90


def _compute_candidates(
    requested: str | None,
    lookback_sessions: int,
    min_runup_pct: float,
    min_crash_pct: float,
    limit: int,
) -> dict[str, Any]:
    conn = connect_primary_db(timeout=60, readonly=True)
    try:
        target = requested or _latest_date(conn)
        if not target:
            return {"as_of": None, "items": [], "count": 0, "quality": {"usable_rows": 0, "usable_stocks": 0}}
        return _run_candidates(
            conn, as_of=target, lookback_sessions=lookback_sessions,
            min_runup_pct=min_runup_pct, min_crash_pct=min_crash_pct, limit=limit,
        )
    finally:
        conn.close()


def _compute_strategy_candidates(requested: str | None, limit: int) -> dict[str, Any]:
    conn = connect_primary_db(timeout=120, readonly=True)
    try:
        target = requested or _latest_date(conn)
        if not target:
            return {"strategy_id": "category_led_120", "as_of": None, "items": [], "data_status": {}}
        result = _run_strategy_candidates(conn, as_of=target, limit=limit)
        selected = result["items"]
        return {
            "strategy_id": "category_led_120",
            "strategy_label": "카테고리 주도 + 120일 구조형",
            "as_of": target,
            "parameters": result["parameters"],
            "count": len(selected), "items": selected[:limit],
            "market_stress": result["market_stress"],
            "market_regime": result.get("market_regime", {}),
            "data_status": _strategy_data_status(conn, target),
            "virtual_trading_ready": bool(selected) and _strategy_data_status(conn, target)["strategy_inputs_ready"],
            "note": "화면에는 조건1·조건2 연구 후보를 모두 표시합니다. 현재 백테스트 게이트상 가상매매는 조건1_선방형만 다음 거래일 시가에 등록합니다.",
        }
    finally:
        conn.close()


@router.get("/candidates")
def get_candidates(
    as_of: str | None = Query(None),
    lookback_sessions: int = Query(120, ge=20, le=504),
    min_runup_pct: float = Query(40, ge=5, le=500),
    min_crash_pct: float = Query(10, ge=3, le=50),
    limit: int = Query(100, ge=1, le=500),
):
    requested = _iso(as_of, "as_of")
    key = (requested, lookback_sessions, min_runup_pct, min_crash_pct, limit)
    return endpoint_swr_cache.get(
        ("surge-drop-candidates", *key),
        lambda: _compute_candidates(requested, lookback_sessions, min_runup_pct, min_crash_pct, limit),
        ttl=_SWR_TTL,
    )


def _compute_get_backtest(
    start: str | None = Query(None),
    end: str | None = Query(None),
    lookback_sessions: int = Query(120, ge=20, le=504),
    min_runup_pct: float = Query(40, ge=5, le=500),
    min_crash_pct: float = Query(10, ge=3, le=50),
    hold_days: int = Query(10, ge=5, le=60),
    round_trip_cost_bps: float = Query(0, ge=0, le=300),
    risk_managed: bool = Query(False),
):
    requested_start = _iso(start, "start")
    requested_end = _iso(end, "end")
    conn = connect_primary_db(timeout=120, readonly=True)
    try:
        latest = _latest_date(conn)
        if not latest:
            return {"trades": 0, "period": {"start": requested_start, "end": requested_end}}
        end_date = requested_end or latest
        start_date = requested_start or (
            date.fromisoformat(end_date) - timedelta(days=_DEFAULT_BACKTEST_DAYS)
        ).isoformat()
        if start_date >= end_date:
            raise HTTPException(status_code=400, detail="start는 end보다 이전이어야 합니다.")
        return _backtest(
            conn, start=start_date, end=end_date, lookback_sessions=lookback_sessions,
            min_runup_pct=min_runup_pct, min_crash_pct=min_crash_pct, hold_days=hold_days,
            round_trip_cost_bps=round_trip_cost_bps, risk_managed=risk_managed,
        )
    finally:
        conn.close()


@router.get("/backtest")
def get_backtest(
    start: str | None = Query(None),
    end: str | None = Query(None),
    lookback_sessions: int = Query(120, ge=20, le=504),
    min_runup_pct: float = Query(40, ge=5, le=500),
    min_crash_pct: float = Query(10, ge=3, le=50),
    hold_days: int = Query(10, ge=5, le=60),
    round_trip_cost_bps: float = Query(0, ge=0, le=300),
    risk_managed: bool = Query(False),
):
    requested_start = _iso(start, "start")
    requested_end = _iso(end, "end")
    key = (
        "surge-drop-backtest", requested_start, requested_end, lookback_sessions,
        min_runup_pct, min_crash_pct, hold_days, round_trip_cost_bps, risk_managed,
    )
    return endpoint_swr_cache.get(
        key,
        lambda: _compute_get_backtest(
            start=requested_start, end=requested_end,
            lookback_sessions=lookback_sessions, min_runup_pct=min_runup_pct,
            min_crash_pct=min_crash_pct, hold_days=hold_days,
            round_trip_cost_bps=round_trip_cost_bps, risk_managed=risk_managed,
        ),
        ttl=_EXPENSIVE_SWR_TTL,
    )


@router.get("/strategy-candidates")
def strategy_candidates(as_of: str | None = Query(None), limit: int = Query(20, ge=1, le=100)):
    """현재 제안 전략(추세·섹터·상대강도·수급)만 적용한 후보 화면."""
    requested = _iso(as_of, "as_of")
    return endpoint_swr_cache.get(
        ("surge-drop-strategy-candidates", requested, limit),
        lambda: _compute_strategy_candidates(requested, limit),
        ttl=_SWR_TTL,
    )


@router.get("/virtual/summary")
def surge_drop_virtual_summary():
    import surge_drop_paper as paper
    conn = connect_primary_db(timeout=60, readonly=False)
    try:
        return paper.summary(conn)
    finally:
        conn.close()


@router.post("/virtual/intake")
def surge_drop_virtual_intake(signal_date: str | None = None):
    import surge_drop_paper as paper
    target = _iso(signal_date, "signal_date") or date.today().isoformat()
    conn = connect_primary_db(timeout=180, readonly=False)
    try:
        return paper.intake(conn, target)
    except Exception as exc:
        conn.rollback()
        raise HTTPException(status_code=500, detail=f"전략 가상매매 신호 등록 실패: {exc}") from exc
    finally:
        conn.close()


@router.post("/virtual/fill")
def surge_drop_virtual_fill(fill_date: str | None = None):
    import surge_drop_paper as paper
    target = _iso(fill_date, "fill_date") or date.today().isoformat()
    conn = connect_primary_db(timeout=120, readonly=False)
    try:
        return paper.fill(conn, target)
    except Exception as exc:
        conn.rollback()
        raise HTTPException(status_code=500, detail=f"전략 가상매매 체결 실패: {exc}") from exc
    finally:
        conn.close()


def _compute_operational_backtest(
    start: str | None = Query(None),
    end: str | None = Query(None),
    hold_days: int = Query(10, ge=5, le=60),
    round_trip_cost_bps: float = Query(50, ge=0, le=300),
    max_positions: int = Query(10, ge=3, le=30),
):
    """Risk-managed validation for the current balanced candidate profile."""
    requested_start = _iso(start, "start")
    requested_end = _iso(end, "end")
    conn = connect_primary_db(timeout=180, readonly=True)
    try:
        latest = _latest_date(conn)
        if not latest:
            return {"trades": 0, "status": "insufficient_data"}
        end_date = requested_end or latest
        start_date = requested_start or (date.fromisoformat(end_date) - timedelta(days=730)).isoformat()
        if start_date >= end_date:
            raise HTTPException(status_code=400, detail="start는 end보다 이전이어야 합니다.")
        result = _backtest(
            conn, start=start_date, end=end_date, lookback_sessions=60,
            min_runup_pct=25, min_crash_pct=10, hold_days=hold_days,
            variant="sector_trend", round_trip_cost_bps=round_trip_cost_bps,
            risk_managed=True, max_positions=max_positions,
        )
        result["strategy_id"] = "surge_drop_continuation_v1_operational"
        result["status"] = "research_candidate"
        result["note"] = "카테고리 주도 120일 구조형 + 손절 -8% + 이익 5% 후 고점 대비 -15% 추적손절 + 왕복 비용을 적용한 연구용 결과입니다. 동시보유·자금배분을 포함한 포트폴리오 검증 전에는 실전 승격하지 않습니다."
        return result
    finally:
        conn.close()


@router.get("/operational")
def operational_backtest(
    start: str | None = Query(None),
    end: str | None = Query(None),
    hold_days: int = Query(10, ge=5, le=60),
    round_trip_cost_bps: float = Query(50, ge=0, le=300),
    max_positions: int = Query(10, ge=3, le=30),
):
    requested_start = _iso(start, "start")
    requested_end = _iso(end, "end")
    key = (
        "surge-drop-operational", requested_start, requested_end, hold_days,
        round_trip_cost_bps, max_positions,
    )
    return endpoint_swr_cache.get(
        key,
        lambda: _compute_operational_backtest(
            start=requested_start, end=requested_end, hold_days=hold_days,
            round_trip_cost_bps=round_trip_cost_bps, max_positions=max_positions,
        ),
        ttl=_EXPENSIVE_SWR_TTL,
    )


def _compute_compare_strategies(
    start: str | None = Query(None),
    end: str | None = Query(None),
    min_crash_pct: float = Query(10, ge=3, le=50),
    hold_days: int = Query(10, ge=5, le=60),
):
    """Compare price-only, trend-confirmed, and leader-sector variants on one data slice."""
    requested_start = _iso(start, "start")
    requested_end = _iso(end, "end")
    conn = connect_primary_db(timeout=180, readonly=True)
    try:
        latest = _latest_date(conn)
        if not latest:
            return {"results": []}
        end_date = requested_end or latest
        start_date = requested_start or (date.fromisoformat(end_date) - timedelta(days=730)).isoformat()
        if start_date >= end_date:
            raise HTTPException(status_code=400, detail="start는 end보다 이전이어야 합니다.")

        configs = list(_STRATEGY_CONFIGS)
        max_lookback = max(cfg["lookback"] for cfg in configs)
        load_start = (date.fromisoformat(start_date) - timedelta(days=max(max_lookback * 3, 220))).isoformat()
        load_end = (date.fromisoformat(end_date) + timedelta(days=hold_days * 3 + 20)).isoformat()
        groups, quality = _load_series(conn, load_start, load_end)
        sector_series = _load_sector_series(conn, load_start, load_end)
        market_returns = _build_market_returns(groups)
        sector_returns = _build_sector_returns(groups)
        flow_series = _load_flow_series(conn, load_start, load_end)
        context = _new_backtest_context(
            groups, quality, sector_series, market_returns, sector_returns, flow_series
        )
        results = []
        for cfg in configs:
            result = _backtest(
                conn, start=start_date, end=end_date,
                lookback_sessions=cfg["lookback"], min_runup_pct=cfg["runup"],
                min_crash_pct=min_crash_pct, hold_days=hold_days, variant=cfg["variant"],
                groups=groups, quality=quality, sector_series=sector_series, market_returns=market_returns,
                sector_returns=sector_returns, flow_series=flow_series, context=context,
                round_trip_cost_bps=50, risk_managed=True, max_positions=10,
            )
            results.append({
                "id": cfg["id"],
                "label": cfg["label"],
                "lookback_sessions": cfg["lookback"],
                "min_runup_pct": cfg["runup"],
                "variant": cfg["variant"],
                **{key: result.get(key) for key in (
                    "trades", "win_rate_pct", "average_return_pct", "median_return_pct",
                    "p25_return_pct", "p75_return_pct", "best_return_pct", "worst_return_pct",
                    "portfolio_return_pct", "portfolio_max_drawdown_pct", "portfolio_return_ex_top1_pct",
                    "top5_positive_share_pct",
                )},
            })
        return {
            "period": {"start": start_date, "end": end_date},
            "hold_days": hold_days,
            "min_crash_pct": min_crash_pct,
            "quality": quality,
            "results": results,
            "method_note": "모든 변형은 신호일 종가 확정 후 다음 거래일 진입이며, 왕복비용 50bp·손절 -8%·이익 5% 후 고점 대비 -15% 추적손절·동시보유 10종목을 적용했습니다. 섹터·상대강도·수급은 신호일 이전 자료만 사용합니다.",
        }
    finally:
        conn.close()


@router.get("/compare")
def compare_strategies(
    start: str | None = Query(None),
    end: str | None = Query(None),
    min_crash_pct: float = Query(10, ge=3, le=50),
    hold_days: int = Query(10, ge=5, le=60),
):
    requested_start = _iso(start, "start")
    requested_end = _iso(end, "end")
    key = ("surge-drop-compare", requested_start, requested_end, min_crash_pct, hold_days)
    return endpoint_swr_cache.get(
        key,
        lambda: _compute_compare_strategies(
            start=requested_start, end=requested_end,
            min_crash_pct=min_crash_pct, hold_days=hold_days,
        ),
        ttl=_EXPENSIVE_SWR_TTL,
    )


@router.get("/strategy")
def get_strategy_definition():
    return {
        "strategy_id": "surge_drop_continuation_v1",
        "status": "research_candidate",
        "entry": {
            "event": "시장 또는 섹터의 2거래일 equal-weight 수익률이 과거 하위 10%인 스트레스",
            "runup": "120거래일 구조적 상승 구간에서 고점 기준 시작가 대비 최소 +60% 상승",
            "timing": "신호일 종가 확인 후 다음 거래일 시가 진입",
            "branches": {
                "condition_1": "상승 지속 + 급락 섹터 내부 상대강도·추세 선방",
                "condition_2": "상승 지속 + 종목 2일 -10% 이하 급락 + 추세 구조 유지",
                "combination": "condition_1 OR condition_2. 카테고리 신호등은 발굴용이며 매수 승인은 개별 종목 게이트로 제한",
            },
        },
        "ranking": {
            "trend": "20일선·60일선·20일 기울기·고점 대비 조정폭·급락 거래량",
            "leader_sector": "신호일 이전 섹터 지수 20일 수익률이 양수이고 시장 내 상위 30%",
            "relative_strength": "시장 및 퀀트지표 반도체 바스켓 등 섹터 대비 60일 상대수익률, 하락 스트레스 구간 방어력, 상승 구간 포착력을 함께 확인",
            "investor_flow": "최신 키움 일별자료의 외국인·기관 순매수량을 거래량으로 정규화해 최근 5일 수준과 직전 15일 대비 개선 여부를 확인",
            "market_stress": "종목 자체의 -10% 급락을 요구하지 않고, 해당 시장의 2일 equal-weight 수익률이 과거 10퍼센타일 이하인 스트레스 구간에서만 후보를 생성",
        },
        "exit": "기본 백테스트는 고정 보유기간 종가 청산이며, 실전 승격 전 손절·추적손절·거래비용을 포함한 별도 검증이 필요",
        "promotion_gate": "워크포워드에서 중앙값 양수, MDD 한도, 상위 종목 제외 수익, 거래 수를 모두 통과해야 함",
        "video_idea_adapted": "시장 급락 스트레스 구간에서 시장보다 덜 하락하고 상승장에서 더 잘 오르는 종목만 남기는 상대강도 원칙을 수치화",
        "configs": list(_STRATEGY_CONFIGS),
    }


def _compute_walk_forward(
    start: str | None = Query(None),
    end: str | None = Query(None),
    min_crash_pct: float = Query(10, ge=3, le=50),
    hold_days: int = Query(10, ge=5, le=60),
):
    """Select on the first half, then evaluate the untouched second half."""
    requested_start = _iso(start, "start")
    requested_end = _iso(end, "end")
    conn = connect_primary_db(timeout=240, readonly=True)
    try:
        latest = _latest_date(conn)
        if not latest:
            return {"status": "insufficient_data", "results": []}
        end_date = requested_end or latest
        start_date = requested_start or (date.fromisoformat(end_date) - timedelta(days=730)).isoformat()
        start_obj, end_obj = date.fromisoformat(start_date), date.fromisoformat(end_date)
        if start_obj >= end_obj:
            raise HTTPException(status_code=400, detail="start는 end보다 이전이어야 합니다.")
        split = start_obj + (end_obj - start_obj) / 2
        train_end = split.isoformat()
        test_start = (split + timedelta(days=1)).isoformat()
        max_lookback = max(cfg["lookback"] for cfg in _STRATEGY_CONFIGS)
        load_start = (start_obj - timedelta(days=max(max_lookback * 3, 220))).isoformat()
        load_end = (end_obj + timedelta(days=hold_days * 3 + 20)).isoformat()
        groups, quality = _load_series(conn, load_start, load_end)
        sector_series = _load_sector_series(conn, load_start, load_end)
        market_returns = _build_market_returns(groups)
        sector_returns = _build_sector_returns(groups)
        flow_series = _load_flow_series(conn, load_start, load_end)
        context = _new_backtest_context(
            groups, quality, sector_series, market_returns, sector_returns, flow_series
        )
        evaluations = []
        for cfg in _STRATEGY_CONFIGS:
            train = _backtest(
                conn, start=start_date, end=train_end, lookback_sessions=cfg["lookback"],
                min_runup_pct=cfg["runup"], min_crash_pct=min_crash_pct, hold_days=hold_days,
                variant=cfg["variant"], groups=groups, quality=quality, sector_series=sector_series,
                market_returns=market_returns, sector_returns=sector_returns, flow_series=flow_series,
                context=context,
                round_trip_cost_bps=50, risk_managed=True, max_positions=10,
            )
            test = _backtest(
                conn, start=test_start, end=end_date, lookback_sessions=cfg["lookback"],
                min_runup_pct=cfg["runup"], min_crash_pct=min_crash_pct, hold_days=hold_days,
                variant=cfg["variant"], groups=groups, quality=quality, sector_series=sector_series,
                market_returns=market_returns, sector_returns=sector_returns, flow_series=flow_series,
                context=context,
                round_trip_cost_bps=50, risk_managed=True, max_positions=10,
            )
            train_avg = float(train["average_return_pct"]) if train["average_return_pct"] is not None else -999.0
            train_median = float(train["median_return_pct"]) if train["median_return_pct"] is not None else -999.0
            train_portfolio = float(train["portfolio_return_pct"]) if train["portfolio_return_pct"] is not None else -999.0
            train_mdd = abs(float(train["portfolio_max_drawdown_pct"])) if train["portfolio_max_drawdown_pct"] is not None else 999.0
            evaluations.append({
                "id": cfg["id"],
                "label": cfg["label"],
                "train": train,
                "test": test,
                "selection_score": round(train_portfolio - train_mdd * 0.5 + train_median * 0.2, 2),
            })
        selected = max(evaluations, key=lambda row: row["selection_score"])
        out = selected["test"]
        promoted = (
            (out["trades"] or 0) >= 20
            and out["portfolio_return_pct"] is not None and out["portfolio_return_pct"] > 0
            and out["median_return_pct"] is not None and out["median_return_pct"] >= 0
            and (out["win_rate_pct"] or 0) >= 45
            and (out["portfolio_max_drawdown_pct"] or -999) >= -20
            and (out["portfolio_return_ex_top1_pct"] or -999) > 0
        )
        return {
            "status": "promotion_candidate" if promoted else "research_candidate",
            "split": {"train_start": start_date, "train_end": train_end, "test_start": test_start, "test_end": end_date},
            "selected": {
                "id": selected["id"],
                "label": selected["label"],
                "selection_score": selected["selection_score"],
                "test_metrics": {key: out.get(key) for key in (
                    "trades", "win_rate_pct", "average_return_pct", "median_return_pct",
                    "p25_return_pct", "p75_return_pct", "worst_return_pct", "best_return_pct",
                    "portfolio_return_pct", "portfolio_max_drawdown_pct", "portfolio_return_ex_top1_pct",
                )},
            },
            "evaluations": [
                {
                    "id": row["id"],
                    "label": row["label"],
                    "selection_score": row["selection_score"],
                    "train": {key: row["train"].get(key) for key in ("trades", "win_rate_pct", "average_return_pct", "median_return_pct")},
                    "test": {key: row["test"].get(key) for key in ("trades", "win_rate_pct", "average_return_pct", "median_return_pct", "worst_return_pct", "portfolio_return_pct", "portfolio_max_drawdown_pct", "portfolio_return_ex_top1_pct")},
                }
                for row in evaluations
            ],
            "note": "왕복비용 50bp·손절·추적손절·동시보유 10종목을 포함한 워크포워드입니다. 세금·호가 스프레드·장중 체결은 별도 보수 검증이 필요하며, 상위 1건 제거 후에도 수익이 남아야 승격 후보가 됩니다.",
        }
    finally:
        conn.close()


@router.get("/walk-forward")
def walk_forward(
    start: str | None = Query(None),
    end: str | None = Query(None),
    min_crash_pct: float = Query(10, ge=3, le=50),
    hold_days: int = Query(10, ge=5, le=60),
):
    requested_start = _iso(start, "start")
    requested_end = _iso(end, "end")
    key = ("surge-drop-walk-forward", requested_start, requested_end, min_crash_pct, hold_days)
    return endpoint_swr_cache.get(
        key,
        lambda: _compute_walk_forward(
            start=requested_start, end=requested_end,
            min_crash_pct=min_crash_pct, hold_days=hold_days,
        ),
        ttl=_EXPENSIVE_SWR_TTL,
    )
