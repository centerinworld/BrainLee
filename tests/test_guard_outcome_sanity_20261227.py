"""가드 로그 채점: 기준가가 명백히 틀리면(다음 거래일 종가와 3배 이상 차이) 수익률을 만들지 않는다."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.fill_guard_log_outcomes_20260925 import forward_returns  # noqa: E402


def test_impossible_base_price_is_not_scored():
    assert forward_returns(152.79, [270000.0] * 5, horizons=(5,)) == {5: None}
    assert forward_returns(900000.0, [270000.0] * 5, horizons=(5,)) == {5: None}


def test_normal_move_is_scored():
    assert forward_returns(10000.0, [13000.0] * 5, horizons=(5,)) == {5: 30.0}
