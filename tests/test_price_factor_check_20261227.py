"""확정 계수는 KRX 기준가 배율((종가−전일대비)/전일종가)과 맞을 때만 적용·확정한다 (2026-12-27)."""
import sqlite3, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stockeasy_rules as R  # noqa: E402
import trend_rules as T  # noqa: E402
from backtest_common import _load_corp_action_factors  # noqa: E402
from price_factor_check import krx_check, verified  # noqa: E402
from scripts import build_corporate_action_adjustment_engine as E  # noqa: E402
from scripts.corporate_action_confirmation_followup import krx_confirms  # noqa: E402

DAYS = ["20260105", "20260106", "20260107", "20260108", "20260109"]


def _db(prices, events=()):
    """prices: {code: [(day, open, close, vs, shares)]}"""
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE stock_price_daily (stock_code TEXT, bas_dt TEXT, open_price REAL, close_price REAL, vs REAL, shares REAL)")
    c.executemany("INSERT INTO stock_price_daily VALUES (?,?,?,?,?,?)", [(s, *r) for s, x in prices.items() for r in x])
    c.execute("CREATE TABLE corporate_action_events (id INTEGER PRIMARY KEY, stock_code TEXT, event_date TEXT, event_type TEXT, old_shares REAL, "
              "new_shares REAL, backward_price_factor REAL, source TEXT, confidence REAL, adjustment_status TEXT, updated_at TEXT)")
    c.executemany("INSERT INTO corporate_action_events (stock_code,event_date,event_type,old_shares,new_shares,backward_price_factor,source,confidence,"
                  "adjustment_status,updated_at) VALUES (?,?,?,?,?,?,'x',0.9,'factor_confirmed','2026-01-01')", events)
    return c


def flat(shares=100, price=1000):
    return [(d, price, price, 0, shares) for d in DAYS]


# 1:3 무상증자: 01-07 권리락(기준가 250, 상한가 근처 325), 01-09 신주상장
BONUS = [("20260105", 1000, 1000, 0, 100), ("20260106", 1000, 1000, 0, 100), ("20260107", 325, 325, 75, 100),
         ("20260108", 325, 325, 0, 100), ("20260109", 325, 325, 0, 400)]


def test_ratio_uses_base_price_not_open():
    c = _db({"A": BONUS})
    assert krx_check(c, [("A", "2026-01-07", 0.25), ("A", "2026-01-09", 0.25), ("A", "2026-01-12", 0.25)]) == [True, False, None]


def test_cancellation_is_rejected_and_unverifiable_kept():
    c = _db({"A": flat()})
    ev = [("A", "2026-01-07", 1.088), ("A", "2026-01-08", 1.008), ("A", "2026-01-12", 0.5)]
    assert verified(c, ev) == [ev[2]]  # 1.008처럼 작아도 기준가가 그대로면 불일치


def test_same_day_duplicate_applied_once():
    c = _db({"A": BONUS})
    assert verified(c, [("A", "2026-01-07", 0.25), ("A", "2026-01-07", 0.2501)]) == [("A", "2026-01-07", 0.25)]


def test_reopening_auction_after_capital_reduction_is_accepted():
    # 감자 재개일은 시초가가 기준가다: 2:1 감자, 시초가 2,720 = 기준가
    x = flat()[:2] + [("20260107", 2720, 3000, 280, 50)]
    c = _db({"A": x, "B": flat()})
    assert krx_check(c, [("A", "2026-01-07", 2.0), ("A", "2026-01-07", 0.5)]) == [True, False]


def test_missing_previous_trading_day_is_unverifiable():
    c = _db({"A": [r for r in BONUS if r[0] != "20260106"], "B": flat()})
    assert krx_check(c, [("A", "2026-01-07", 0.25)]) == [None]


def test_consumers_drop_unmatched_factor():
    ev = [("A", "2026-01-07", "bonus_issue", 100, 400, .25), ("A", "2026-01-09", "bonus_issue", 100, 400, .25), ("B", "2026-01-07", "reduction_or_cancellation", 109, 100, 1.09)]
    c = _db({"A": BONUS, "B": flat()}, ev)
    assert R.load_price_factors(c, ["A", "B"], True) == {"A": [("2026-01-07", .25)]}
    assert R.load_price_factors(c, ["B"]) == {"B": [("2026-01-07", 1.09)]}
    assert _load_corp_action_factors(c, ["A", "B"]) == {"A": [("2026-01-07", .25)]}
    ds = [f"{d[:4]}-{d[4:6]}-{d[6:]}" for d in DAYS]
    assert T.action_factors("B", ds, [1000.0] * 5, c) == []
    assert T.action_factors("A", ds, [r[2] for r in BONUS], c) == [("2026-01-07", .25)]


def test_engine_ignores_share_change_across_a_gap():
    gap = [("20260105", 1000, 1000, 0, 100), ("20260108", 1000, 1000, 0, 90), ("20260109", 1000, 1000, 0, 45)]
    rows = [tuple(r) for r in E.share_changes(_db({"A": gap, "B": flat()}))]
    assert rows == [("A", "20260109", 90, 45)]


def test_engine_catches_change_on_first_trading_day_of_year():
    x = [("20251230", 1000, 1000, 0, 100), ("20260105", 1000, 1000, 0, 50)]
    assert [tuple(r) for r in E.share_changes(_db({"A": x}))] == [("A", "20260105", 100, 50)]


def test_engine_dates_bonus_issue_at_ex_rights_day():
    c = _db({"A": BONUS, "B": flat()})
    assert E.ex_rights_date(c, "A", "2026-01-09", 0.25) == "2026-01-07"
    assert E.ex_rights_date(c, "B", "2026-01-09", 0.25) is None


def test_followup_confirms_only_on_krx_match():
    c = _db({"A": BONUS})
    assert krx_confirms(c, "A", "2026-01-07", 0.25)
    assert not krx_confirms(c, "A", "2026-01-09", 0.25)
    assert not krx_confirms(c, "A", "2027-01-05", 0.25)  # 아직 오지 않은 날은 확정하지 않는다
