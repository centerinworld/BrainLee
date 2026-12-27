from datetime import date, timedelta

from routes.surge_drop import (
    _benchmark_momentum,
    _build_market_stress,
    _build_market_regimes,
    _concentration_stats,
    _flow_snapshot,
    _relative_strength_snapshot,
    _sector_snapshot,
    _sector_group,
    _signal_at,
)


def _item(last_drop=True):
    series = []
    for i in range(140):
        # Smooth 120-session run-up from 100 to 200, then a two-session selloff.
        close = 100 + i * (100 / 137)
        if last_drop and i == 138:
            close = 180
        if last_drop and i == 139:
            close = 150
        series.append({
            "date": (date(2026, 1, 1) + timedelta(days=i)).isoformat(),
            "close": close,
            "volume": 100000,
        })
    return {"stock_code": "000001", "stock_name": "테스트", "market": "KOSPI", "market_cap": 1000, "series": series}


def test_signal_requires_large_runup_and_two_day_drop():
    signal = _signal_at(_item(), 139, lookback=120, crash_days=2, min_runup=40, min_crash=10)
    assert signal is not None
    assert signal["two_day_crash_pct"] < -10
    assert signal["lookback_runup_pct"] > 40
    assert signal["continuation_score"] >= 70


def test_signal_rejects_small_crash():
    item = _item(last_drop=False)
    signal = _signal_at(item, 139, lookback=120, crash_days=2, min_runup=40, min_crash=10)
    assert signal is None


def test_video_style_signal_does_not_require_stock_crash():
    item = _item(last_drop=False)
    signal = _signal_at(
        item,
        139,
        lookback=120,
        crash_days=2,
        min_runup=40,
        min_crash=10,
        require_crash=False,
    )
    assert signal is not None
    assert signal["two_day_crash_pct"] > 0


def test_market_stress_uses_broad_two_day_tail_not_stock_drop():
    values = [(f"2026-01-{day:02d}", 0.0) for day in range(1, 30)]
    values.extend([("2026-01-30", -0.04), ("2026-01-31", -0.04)])
    stress = _build_market_stress({"KOSDAQ": values})
    assert stress[("KOSDAQ", "2026-01-31")]["market_two_day_pct"] < 0
    assert stress[("KOSDAQ", "2026-01-31")]["market_stress"] is True


def test_market_stress_does_not_use_future_observations():
    values = [(f"2026-02-{day:02d}", 0.0) for day in range(1, 30)]
    values.extend([("2026-02-30", -0.04), ("2026-02-31", -0.04)])
    baseline = _build_market_stress({"KOSPI": values})
    extended = _build_market_stress({"KOSPI": values + [("2026-03-01", 0.20), ("2026-03-02", 0.20)]})
    assert baseline[("KOSPI", "2026-02-31")] == extended[("KOSPI", "2026-02-31")]


def test_market_regime_marks_broad_trend_break_as_defensive():
    values = [(f"2026-01-{day:02d}", -0.01) for day in range(1, 71)]
    groups = {
        "a": {"market": "KOSPI", "series": [{"date": day, "close": 100 - i, "volume": 1} for i, (day, _) in enumerate(values)]},
    }
    regimes = _build_market_regimes(groups, {"KOSPI": values}, _build_market_stress({"KOSPI": values}))
    assert regimes[("KOSPI", values[-1][0])]["regime"] == "방어"


def test_category_momentum_is_point_in_time():
    values = [(f"2026-01-{day:02d}", 0.01) for day in range(1, 21)]
    snapshot = _benchmark_momentum(values, "2026-01-20")
    assert snapshot is not None
    assert snapshot["category_return20_pct"] > 0
    assert snapshot["category_momentum_ok"] is True


def test_semiconductor_category_uses_finer_valuestream_bucket():
    item = {
        "sector_group": "반도체",
        "sector_category_lv1": "EDS Test 부품",
        "sector_category_lv2": "",
    }
    assert _sector_group(item) == "반도체 / EDS Test 부품"


def test_sector_snapshot_is_point_in_time_and_marks_leader():
    values = [(f"2026-01-{day:02d}", 100 + day) for day in range(1, 32)]
    sector_series = {
        ("KOSDAQ", "정보기술"): values,
        ("KOSDAQ", "의료"): [(d, 100.0) for d, _ in values],
        ("KOSDAQ", "금융"): [(d, 100.0) for d, _ in values],
        ("KOSDAQ", "산업재"): [(d, 100.0) for d, _ in values],
        ("KOSDAQ", "소재"): [(d, 100.0) for d, _ in values],
    }
    item = {"market": "KOSDAQ", "sector_large": "정보기술"}
    snapshot = _sector_snapshot(item, "2026-01-31", sector_series)
    assert snapshot is not None
    assert snapshot["sector_return20_pct"] > 0
    assert snapshot["sector_leader"] is True
    assert snapshot["sector_count"] == 5


def test_sector_snapshot_does_not_use_future_rows():
    values = [(f"2026-01-{day:02d}", 100 + day) for day in range(1, 32)]
    sector_series = {("KOSDAQ", "정보기술"): values}
    item = {"market": "KOSDAQ", "sector_large": "정보기술"}
    snapshot = _sector_snapshot(item, "2026-01-20", sector_series)
    assert snapshot is None


def test_relative_strength_requires_market_outperformance():
    series = []
    market = []
    close = 100.0
    for day in range(1, 72):
        previous = close
        close *= 1.002
        trade_date = (date(2026, 1, 1) + timedelta(days=day - 1)).isoformat()
        series.append({"date": trade_date, "close": close, "volume": 100})
        market.append((trade_date, 0.0))
    snapshot = _relative_strength_snapshot(
        {"market": "KOSDAQ", "series": series},
        "2026-03-12",
        {"KOSDAQ": market},
    )
    assert snapshot is not None
    assert snapshot["relative_return60_pct"] > 0
    assert snapshot["relative_strength_ok"] is True


def test_flow_snapshot_uses_only_signal_date_and_detects_improvement():
    values = []
    for day in range(1, 21):
        values.append({
            "date": f"2026-01-{day:02d}",
            "foreign_ratio": 0.001 if day <= 15 else 0.003,
            "institution_ratio": 0.001 if day <= 15 else 0.002,
        })
    snapshot = _flow_snapshot({"stock_code": "000001"}, "2026-01-20", {"000001": values})
    assert snapshot is not None
    assert snapshot["foreign_flow5_pct_turnover"] > snapshot["foreign_flow20_pct_turnover"]
    assert snapshot["flow_acceleration_pct_turnover"] > 0
    assert snapshot["flow_ok"] is True


def test_concentration_stats_exposes_top_trade_dependence():
    trades = [
        {"return_pct": 100.0, "entry_date": "2026-01-01", "exit_date": "2026-01-10", "score": 90},
        {"return_pct": 5.0, "entry_date": "2026-01-11", "exit_date": "2026-01-20", "score": 80},
        {"return_pct": -3.0, "entry_date": "2026-01-21", "exit_date": "2026-01-30", "score": 70},
    ]
    stats = _concentration_stats(trades, 1)
    assert stats["top_trade_return_pct"] == 100.0
    assert stats["top5_positive_share_pct"] == 100.0
    assert stats["portfolio_return_ex_top1_pct"] == 1.85
