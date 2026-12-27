"""v_gc·v_contract_momentum은 신규 매수를 멈추고 보유분 매도만 한다 (2026-12-27 사용자 결정)."""
import sys
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import routes.trend as trend  # noqa: E402

HALTED = ("v_gc", "v_contract_momentum")


@pytest.mark.parametrize("strategy", HALTED)
def test_paper_buy_gate_refuses_a_halted_account_before_touching_the_database(strategy):
    with mock.patch.object(trend.db_compat, "connect_primary_db", side_effect=AssertionError("DB까지 가면 안 된다")):
        gate, qty = trend._paper_buy_gate_sized("005930", strategy, 3, 70_000)

    assert (gate["decision"], gate["reasons"], qty) == ("BLOCKED_RISK", ["buy_halted"], 3)


@pytest.mark.parametrize("strategy", HALTED)
def test_manual_buy_endpoint_refuses_a_halted_account(strategy):
    from fastapi import HTTPException

    with mock.patch.object(trend, "_db", side_effect=AssertionError("DB까지 가면 안 된다")):
        with pytest.raises(HTTPException) as error:
            trend.trend_buy({"stock_name": "T", "stock_code": "005930", "buy_price": 70_000, "quantity": 1,
                             "strategy": strategy})

    assert error.value.status_code == 409
    assert error.value.detail["reasons"] == ["buy_halted"]


def test_halted_accounts_stay_listed_as_operating_so_holdings_are_still_managed():
    assert set(HALTED) == set(trend.BUY_HALTED_ACCOUNTS)
    assert not set(HALTED) & set(trend.CLOSED_ACCOUNTS)
