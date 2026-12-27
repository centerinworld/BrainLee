"""research/idle_cash_index_overlay_20261227.py 의 계산식 검증 (DB 불필요)."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from research.idle_cash_index_overlay_20261227 import metrics, overlay  # noqa: E402

INDEX = np.array([100.0, 110.0, 99.0, 108.9])


def test_no_positions_tracks_index_when_cost_free():
    out = overlay(np.full(4, 1000.0), np.zeros(4), INDEX, np.ones(4, bool), trade_cost=0, annual_fee=0)
    np.testing.assert_allclose(out, 1000.0 * INDEX / INDEX[0])


def test_fully_invested_equals_base():
    base = np.array([1000.0, 1200.0, 900.0, 950.0])
    out = overlay(base, base, INDEX, np.ones(4, bool), trade_cost=0, annual_fee=0)
    np.testing.assert_allclose(out, base)


def test_gate_uses_previous_day_only():
    gate = np.array([False, True, True, True])  # 첫날 신호 없음 → 둘째 날 수익은 현금
    out = overlay(np.full(4, 1000.0), np.zeros(4), INDEX, gate, trade_cost=0, annual_fee=0)
    assert out[1] == 1000.0
    assert out[2] == pytest.approx(900.0)


def test_entry_cost_is_charged():
    out = overlay(np.full(4, 1000.0), np.zeros(4), np.full(4, 100.0), np.ones(4, bool), trade_cost=0.001, annual_fee=0)
    assert out[1] == pytest.approx(999.0)
    assert out[-1] == pytest.approx(999.0, abs=0.01)  # 이후는 1원어치 재조정 비용뿐


def test_metrics_drawdown_and_cagr():
    m = metrics(np.array([100.0, 200.0, 100.0]), days=365)
    assert m["mdd"] == pytest.approx(-50.0)
    assert m["total"] == pytest.approx(0.0)
