"""한도 초과(SIZE_REDUCED)는 매수 포기가 아니라 수량 축소다(2026-12-27).

`_rp_ticket_krw`는 300만~1,500만원을 주문하는데 volatility_sizing 한도는 자본의 6%(600만원)라,
수량을 줄이지 않으면 v_recovery처럼 몇 달 동안 한 번도 사지 못한다(2026-07-30 이후 실제 발생)."""
import sqlite3
import sys
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import routes.trend as trend  # noqa: E402

PRICE = 10_000.0
CAP = 6_000_000.0


class _Conn:
    def __init__(self, real):
        self._real = real

    def close(self):
        pass

    def __getattr__(self, name):
        return getattr(self._real, name)


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE peak_holding(id INTEGER PRIMARY KEY, stock_code TEXT, stock_name TEXT, sector TEXT,
        buy_price REAL, current_price REAL, quantity INTEGER, entry_date TEXT, hold_days INTEGER, profit_pct REAL,
        is_active INTEGER, strategy TEXT, detected_at TEXT, updated_at TEXT, entry_reason_text TEXT,
        entry_reason_json TEXT, entry_reason_updated_at TEXT, sell_price REAL, sold_at TEXT)""")
    conn.execute("""CREATE TABLE peak_trade(id INTEGER PRIMARY KEY, stock_name TEXT, tx_type TEXT, price REAL,
        quantity INTEGER, total_amount REAL, profit REAL, profit_pct REAL, tx_at TEXT, strategy TEXT)""")
    return conn


def _gate(cap=CAP, over="SIZE_REDUCED", adv=None):
    """실제 게이트처럼 주문금액으로 판정한다."""
    def check(code, strategy, qty, price):
        krw = qty * price
        gates = {"volatility_sizing": {"ok": krw <= cap, "max_order_krw": cap}}
        if adv is not None:
            gates["liquidity"] = {"ok": krw <= adv * 0.03, "adv_20d": adv}
        ok = all(g["ok"] for g in gates.values())
        return {"decision": "BUY_ALLOWED" if ok else over, "reasons": [], "gates": gates}
    return check


CANDIDATE = {
    "stock_code": "AAAAAA", "stock_name": "T", "current_price": PRICE, "score": 1, "reason": "r",
    "source_strategy": "v2", "ma20": 1, "ma60": 1, "rs6m": 1, "ratio_pct": 1, "ai_score": 1, "pos52": 1,
    "disclosed_at": "2024-01-05", "depth_pct": -30, "pct_from_low": 10, "vol_x": 2,
}
COMBO = next(iter(trend.COMBO_DEFS))
PATHS = {
    "v_recovery": ("_get_rec_cached_or_build", lambda: trend.execute_rec_now()),
    "v_gc": ("_get_gc_cached_or_build", lambda: trend.execute_gc_now()),
    "v_contract_momentum": ("_get_cm_cached_or_build", lambda: trend.execute_cm_now()),
    COMBO: ("_get_combo_cached_or_build", lambda: trend.execute_combo_now(COMBO)),
}


def _bought(strategy, gate):
    builder, run = PATHS[strategy]
    data = {"sell_candidates": [], "buy_candidates": [dict(CANDIDATE)], "summary": {}}
    built = data if strategy == COMBO else ("t", data)
    conn = _conn()
    with mock.patch.object(trend, "_db", return_value=_Conn(conn)), \
         mock.patch.object(trend, builder, return_value=built), \
         mock.patch.object(trend, "_ensure_peak_holding_reason_columns"), \
         mock.patch.object(trend, "_investable_cash", return_value=80_000_000.0), \
         mock.patch.object(trend, "_rp_ticket_krw", return_value=10_000_000.0), \
         mock.patch.object(trend, "_record_paper_trade"), \
         mock.patch.object(trend, "_paper_buy_gate", side_effect=gate):
        run()
    return [r[0] for r in conn.execute("SELECT quantity FROM peak_holding WHERE strategy=?", (strategy,))]


@pytest.mark.parametrize("strategy", PATHS)
def test_oversized_order_is_bought_at_the_allowed_size(strategy):
    assert _bought(strategy, _gate()) == [600]


@pytest.mark.parametrize("strategy", PATHS)
def test_order_within_the_limit_keeps_its_size(strategy):
    assert _bought(strategy, _gate(cap=20_000_000.0)) == [1000]


@pytest.mark.parametrize("strategy", PATHS)
def test_risk_block_is_never_retried_smaller(strategy):
    assert _bought(strategy, _gate(over="BLOCKED_RISK")) == []


def test_tightest_limit_wins():
    assert _bought("v_recovery", _gate(adv=100_000_000.0)) == [300]


def test_no_buy_when_the_limit_is_below_one_share():
    assert _bought("v_recovery", _gate(cap=5_000.0)) == []


def test_reduced_order_must_pass_the_gate_again():
    def gate(code, strategy, qty, price):
        if qty * price > CAP:
            return _gate()(code, strategy, qty, price)
        return {"decision": "WAIT_CONFIRM", "reasons": [], "gates": {}}
    assert _bought("v_recovery", gate) == []


def test_strategy_center_still_buys_at_the_allowed_size():
    conn = _conn()
    signals = {"buys": [{"side": "buy", "date": "2024-01-05", "code": "AAAAAA", "price": PRICE, "reason": "r"}],
               "sells": []}
    with mock.patch.object(trend, "_db", return_value=_Conn(conn)), \
         mock.patch.object(trend, "_ensure_peak_holding_reason_columns"), \
         mock.patch.object(trend, "_strategy_center_refresh_signal", return_value=signals), \
         mock.patch.object(trend, "_investable_cash", return_value=80_000_000.0), \
         mock.patch.object(trend, "_combo_stock_name", return_value="T"), \
         mock.patch.object(trend, "_record_paper_trade"), \
         mock.patch.object(trend, "_paper_buy_gate", side_effect=_gate()):
        trend._execute_strategy_center_paper({"source_strategy": "v2", "strategy": "sc_v2", "rank": 1}, "2024-01-05")
    assert [r[0] for r in conn.execute("SELECT quantity FROM peak_holding")] == [600]
