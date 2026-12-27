"""strategy-center/top-five 상태 조회: 실행가능 전략이 부족해도 500이 아니라 부족 여부를 응답한다."""
import pytest
pytest.importorskip("backtest_strategies.rank_accumulation", reason="missing tracked backtest strategy module")
from routes import trend


def _patch(monkeypatch, n):
    sel = [{"strategy": f"sc_{i}", "rank": i + 1, "label": f"L{i}", "average_return_pct": 1.0} for i in range(n)]
    monkeypatch.setattr(trend, "_select_strategy_center_top_five", lambda strict=True: sel)
    monkeypatch.setattr(trend, "get_virtual_performance", lambda: {"strategies": {}})


def test_shortfall_returns_partial_selection_not_500(monkeypatch):
    _patch(monkeypatch, 3)
    r = trend.get_strategy_center_top_five_status()
    assert r["ok"] is False and r["shortfall"] == trend.STRATEGY_CENTER_PAPER_COUNT - 3
    assert len(r["strategies"]) == 3 and r["strategies"][0]["performance"]["last_run_status"] == "pending"


def test_full_selection_is_ok(monkeypatch):
    _patch(monkeypatch, trend.STRATEGY_CENTER_PAPER_COUNT)
    r = trend.get_strategy_center_top_five_status()
    assert r["ok"] is True and r["shortfall"] == 0
