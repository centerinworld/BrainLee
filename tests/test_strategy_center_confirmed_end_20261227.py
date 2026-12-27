"""전략센터 가상매매 신호가 확정가격 end 컷(2026-10-07, with_confirmed_end) 뒤에도 잡혀야 한다.

당일 가격은 잠정이라 run의 end_date가 최신 거래일보다 1~2일 앞선다. 신호를 "오늘 날짜"로만 찾으면
영원히 0건이 된다(2026-10-07~12-26 실제 발생). 지난 신호는 과거 가격이 아니라 현재가로 체결한다."""
import sqlite3
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import routes.trend as trend  # noqa: E402
from scripts import capture_strategy_center_forward_signals as capture_mod  # noqa: E402


class _Conn:
    def __init__(self, real):
        self._real = real

    def close(self):
        pass

    def __getattr__(self, name):
        return getattr(self._real, name)


def _runs_conn(run_end: str, prev_end: str | None):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE backtest_runs(run_id TEXT, name TEXT, status TEXT, end_date TEXT, trades_json TEXT)")
    if prev_end:
        conn.execute("INSERT INTO backtest_runs VALUES ('prev','LIVE_STRATEGY_CENTER_v2_x','done',?, '[]')", (prev_end,))
    conn.execute("INSERT INTO backtest_runs VALUES ('cur','LIVE_STRATEGY_CENTER_v2_y','done',?, '[]')", (run_end,))
    return conn


def _refresh(run_end, prev_end, latest, trades):
    trend._strategy_center_paper_cache.clear()
    with mock.patch.object(trend, "STRATEGY_CENTER_PAPER_ENGINES", {"v2": (lambda *a, **k: "cur", {})}), \
         mock.patch.object(trend, "_combo_parse_trades", return_value=trades):
        return trend._strategy_center_refresh_signal(_runs_conn(run_end, prev_end), "v2", latest)


def _t(side, date, code, price=100.0):
    return {"side": side, "date": date, "code": code, "price": price, "reason": "r"}


def test_signal_on_confirmed_end_is_found_when_latest_day_is_provisional():
    res = _refresh("2024-01-04", "2024-01-03", "2024-01-05",
                   [_t("buy", "2024-01-04", "AAAAAA"), _t("sell", "2024-01-04", "BBBBBB")])
    assert [t["code"] for t in res["buys"]] == ["AAAAAA"]
    assert [t["code"] for t in res["sells"]] == ["BBBBBB"]


def test_signals_already_covered_by_previous_run_are_not_repeated():
    res = _refresh("2024-01-04", "2024-01-03", "2024-01-05",
                   [_t("buy", "2024-01-03", "OLDOLD"), _t("buy", "2024-01-04", "AAAAAA")])
    assert [t["code"] for t in res["buys"]] == ["AAAAAA"]


def test_stale_run_end_emits_no_signal():
    res = _refresh("2024-01-04", "2024-01-03", "2024-01-20", [_t("buy", "2024-01-04", "AAAAAA")])
    assert res["buys"] == []


def test_fill_price_is_not_backdated():
    assert trend._strategy_center_fill_price(_t("buy", "2024-01-04", "A", 100.0), "2024-01-05") == 0.0
    assert trend._strategy_center_fill_price(_t("buy", "2024-01-05", "A", 100.0), "2024-01-05") == 100.0


def test_past_signal_buy_is_filled_at_current_price():
    conn = sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE peak_holding(id INTEGER PRIMARY KEY, stock_code TEXT, stock_name TEXT, sector TEXT,
        buy_price REAL, current_price REAL, quantity INTEGER, entry_date TEXT, hold_days INTEGER, profit_pct REAL,
        is_active INTEGER, strategy TEXT, detected_at TEXT, updated_at TEXT, entry_reason_text TEXT,
        entry_reason_json TEXT, entry_reason_updated_at TEXT, sell_price REAL, sold_at TEXT)""")
    conn.execute("""CREATE TABLE peak_trade(id INTEGER PRIMARY KEY, stock_name TEXT, tx_type TEXT, price REAL,
        quantity INTEGER, total_amount REAL, profit REAL, profit_pct REAL, tx_at TEXT, strategy TEXT)""")
    selected = {"source_strategy": "v2", "strategy": "sc_v2", "rank": 1}
    signals = {"buys": [_t("buy", "2024-01-04", "AAAAAA", 1000.0)], "sells": []}
    with mock.patch.object(trend, "_db", return_value=_Conn(conn)), \
         mock.patch.object(trend, "_ensure_peak_holding_reason_columns"), \
         mock.patch.object(trend, "_strategy_center_refresh_signal", return_value=signals), \
         mock.patch.object(trend, "_investable_cash", return_value=80_000_000.0), \
         mock.patch.object(trend, "_paper_buy_gate", return_value={"decision": "BUY_ALLOWED"}), \
         mock.patch.object(trend, "_combo_current_price", return_value=1500.0), \
         mock.patch.object(trend, "_combo_stock_name", return_value="T"), \
         mock.patch.object(trend, "_record_paper_trade"):
        result = trend._execute_strategy_center_paper(selected, "2024-01-05")
    assert result["bought"] == 1
    price, reason_json = conn.execute("SELECT buy_price, entry_reason_json FROM peak_holding").fetchone()
    assert price == 1500.0
    assert '"signal_date": "2024-01-04"' in reason_json


def test_forward_capture_covers_every_strategy_center_account():
    keys = {trend._strategy_center_paper_key(k) for k in trend.STRATEGY_CENTER_PAPER_ENGINES}
    assert keys - capture_mod.ALLOWED_STRATEGIES == set()
    assert keys - set(capture_mod._STRATEGY_FAMILY) == set()


def test_strategy_center_version_is_not_an_empty_hash():
    empty = "e3b0c44298fc"
    versions = {k: capture_mod.strategy_version(f"sc_{k}") for k in trend.STRATEGY_CENTER_PAPER_ENGINES}
    assert empty not in versions.values()
    assert versions["v8"] != versions["sector_focus"]


def test_window_keeps_only_the_latest_state_per_stock():
    res = _refresh("2024-01-04", "2024-01-02", "2024-01-05", [
        _t("sell", "2024-01-03", "REBUY"), _t("buy", "2024-01-04", "REBUY"),    # 팔고 다시 삼 → 엔진은 보유
        _t("buy", "2024-01-03", "ROUND"), _t("sell", "2024-01-04", "ROUND"),    # 사고 이미 팜 → 엔진은 미보유
    ])
    assert [t["code"] for t in res["buys"]] == ["REBUY"]
    assert [t["code"] for t in res["sells"]] == ["ROUND"]


def test_version_survives_a_server_still_running_the_old_trend_module(monkeypatch):
    monkeypatch.delattr(trend, "_strategy_center_fill_price")  # 재시작 전 서버: 새 함수가 아직 없다
    assert capture_mod.strategy_version("sc_v8") != "e3b0c44298fc"


def test_combo_components_use_the_same_signal_window():
    trend._combo_component_cache.clear()
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE backtest_runs(run_id TEXT, name TEXT, status TEXT, end_date TEXT, trades_json TEXT)")
    conn.execute("INSERT INTO backtest_runs VALUES ('cur','LIVE_COMBO_SRC_v2_y','done','2024-01-04','[]')")
    with mock.patch.object(trend, "COMBO_COMPONENTS", {"v2": (lambda *a, **k: "cur", {}, 0)}), \
         mock.patch.object(trend, "_combo_parse_trades",
                           return_value=[_t("buy", "2024-01-04", "AAAAAA"), _t("sell", "2024-01-04", "BBBBBB")]):
        res = trend._combo_refresh_component(conn, "v2", "2024-01-05")
    assert [t["code"] for t in res["buys"]] == ["AAAAAA"]
    assert [t["code"] for t in res["sells"]] == ["BBBBBB"]
