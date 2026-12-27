"""검증에서 근거가 약했던 전략은 선정에서 빼되, 보유분은 계속 관리한다 (2026-12-27 사용자 결정)."""
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import routes.backtest as backtest_routes  # noqa: E402
import routes.trend as trend  # noqa: E402


def _row(strategy, average):
    return {"strategy": strategy, "label": strategy,
            "governance": {"tier": "offensive_satellite", "metrics": {"average_return_pct": average}}}


def test_held_strategies_are_not_selected_even_when_they_rank_first():
    matrix = {"strategies": [_row("golden_cross", 36.0), _row("sector_focus", 35.0), _row("contract_momentum", 30.0),
                             _row("earnings_conviction", 25.0), _row("v8", 21.0)]}
    with mock.patch.object(backtest_routes, "get_backtest_matrix", return_value=matrix):
        selected = trend._select_strategy_center_top_five(strict=False)

    assert [item["source_strategy"] for item in selected] == ["earnings_conviction", "v8"]
    assert [item["rank"] for item in selected] == [1, 2]


def test_sector_focus_is_held_because_its_backtest_relies_on_a_hindsight_stock_list():
    matrix = {"strategies": [_row("sector_focus", 36.0), _row("v8", 21.0), _row("earnings_conviction", 20.0)]}
    with mock.patch.object(backtest_routes, "get_backtest_matrix", return_value=matrix):
        selected = trend._select_strategy_center_top_five(strict=False)

    assert [item["source_strategy"] for item in selected] == ["v8", "earnings_conviction"]


def test_held_strategies_keep_their_engine_so_open_positions_are_still_managed():
    assert {"golden_cross", "contract_momentum", "sector_focus"} <= set(trend.STRATEGY_CENTER_PAPER_ENGINES)
