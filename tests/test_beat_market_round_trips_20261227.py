"""전략마다 다른 거래 기록을 같은 왕복 거래 형식으로 맞춘다 (KOSPI 비교 연구, 2026-12-27)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "research")]

from beat_market_trades_20261227 import round_trips  # noqa: E402


def test_event_log_is_paired_first_in_first_out():
    events = [
        {"date": "2020-06-09", "code": "196170", "action": "BUY", "price": 100.0, "qty": 10},
        {"date": "2020-06-16", "code": "196170", "action": "SELL", "price": 90.0, "qty": 10, "entry_price": 100.0,
         "pnl_pct": -10.3, "pnl_krw": -103},
        {"date": "2020-07-01", "code": "196170", "action": "BUY", "price": 200.0, "qty": 5},
        {"date": "2020-07-20", "code": "196170", "action": "SECTOR_EXIT", "price": 220.0, "qty": 5,
         "entry_price": 200.0, "pnl_pct": 9.7, "pnl_krw": 97},
    ]

    trips = round_trips(events)

    assert [(t["entry_date"], t["exit_date"], t["profit_pct"], t["qty"]) for t in trips] == [
        ("2020-06-09", "2020-06-16", -10.3, 10.0), ("2020-07-01", "2020-07-20", 9.7, 5.0)]
    assert trips[0]["stock_code"] == "196170" and trips[0]["pnl"] == -103


def test_buy_sell_date_format_derives_quantity_from_profit_amount():
    raw = [{"code": "019490", "buy_date": "2021-06-07", "sell_date": "2021-06-30", "entry": 10_000.0,
            "exit": 9_000.0, "pnl_pct": -10.0, "pnl": -1_000_000}]

    (trip,) = round_trips(raw)

    assert (trip["stock_code"], trip["entry_date"], trip["exit_date"]) == ("019490", "2021-06-07", "2021-06-30")
    assert trip["qty"] == 1000 and trip["entry_price"] == 10_000.0 and trip["profit_pct"] == -10.0


def test_open_buy_records_without_exit_are_dropped_and_standard_format_passes_through():
    raw = [
        {"code": "239610", "buy_date": "2020-03-03", "entry": 62900.0, "shares": 158, "action": "buy"},
        {"stock_code": "041960", "entry_date": "2020-03-03", "exit_date": "2020-03-04", "entry_price": 21250.0,
         "qty": 470, "profit_pct": -12.11, "profit_amt": -1209839},
    ]

    (trip,) = round_trips(raw)

    assert trip["stock_code"] == "041960" and trip["qty"] == 470.0 and trip["pnl"] == -1209839
