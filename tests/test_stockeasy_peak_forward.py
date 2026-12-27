"""피크 매수 예측 기록·대조. 네트워크·운영 DB를 쓰지 않는다."""
import importlib.util
import json
import sqlite3
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def pf(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("stockeasy_peak_forward", ROOT / "scripts/ops/stockeasy_peak_forward.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "OUT", tmp_path / "out")
    monkeypatch.setattr(m, "SELLS", tmp_path / "sells")
    m.OUT.mkdir()
    m.SELLS.mkdir()
    return m


def bars(n=260, last=(101, 103, 100, 102, 1e8)):
    b = np.tile([100.0, 100.0, 99.0, 100.0, 1e6], (n, 1))
    b[-1] = last
    return b


def test_new_high_bull_candle_passes_and_each_broken_condition_fails(pf):
    ok = pf.features(bars())
    assert pf.price_ok({**ok, "RS12": 80})
    assert not pf.price_ok({**ok, "RS12": 77.9})
    assert not pf.price_ok({**pf.features(bars(last=(101, 103, 98, 99, 1e8))), "RS12": 80})   # 신고가 아님
    assert not pf.price_ok({**pf.features(bars(last=(103, 104, 100, 102, 1e8))), "RS12": 80})  # 음봉
    assert not pf.price_ok({**pf.features(bars(last=(101, 103, 100, 102, 1e6))), "RS12": 80})  # 거래대금 부족
    assert not pf.price_ok({**pf.features(bars(n=252)), "RS12": 80})                           # 상장 252거래일 미만


def test_high_of_previous_year_blocks_close_only_breakout(pf):
    b = bars()
    b[100, 1] = 105.0
    assert not pf.price_ok({**pf.features(b), "RS12": 80})


def test_etf_must_rank_stock_within_30_and_be_above_its_20day_line(pf):
    ranks = {"E1": {"A": 30, "B": 31}, "E2": {"C": 1}}
    gap = {"E1": 0.0, "E2": -0.01}
    assert pf.etf_ok("A", ranks, gap) == ["E1"]
    assert pf.etf_ok("B", ranks, gap) == []
    assert pf.etf_ok("C", ranks, gap) == []


def test_picks_fill_only_open_seats_by_20day_return(pf):
    cands = [{"code": "A", "r20": .1}, {"code": "B", "r20": .3}, {"code": "C", "r20": .3}, {"code": "H", "r20": .9}]
    pos = [{"code": f"P{i}", "ours": None} for i in range(18)] + [{"code": "H", "ours": "손절매"}]
    seats, picks = pf.pick(cands, pos)
    assert seats == 2 and [c["code"] for c in picks] == ["B", "C"]   # 오늘 팔 종목은 자리를 비우되 다시 사지 않는다


def test_positions_come_from_file_written_before_site_update(pf):
    f = pf.SELLS / "2026-12-28.json"
    body = {"predicted_at": "2026-12-28T15:21:00", "predictions": {"peak": [{"code": "A", "ours": None, "site": "매도"}]}}
    f.write_text(json.dumps(body))
    assert pf.positions("2026-12-28") == [{"code": "A", "ours": None}]
    f.write_text(json.dumps({**body, "predicted_at": "2026-12-28T15:40:00"}))
    with pytest.raises(pf.NotReady):
        pf.positions("2026-12-28")


def test_compare_waits_for_ledger_taken_after_that_days_close(pf):
    (pf.OUT / "2026-12-28.json").write_text(json.dumps({"date": "2026-12-28", "picks": [{"code": "A"}, {"code": "B"}], "candidates": [{"code": "A"}, {"code": "B"}, {"code": "C"}]}))
    rows = [{"stock_code": c, "stock_name": c, "transaction_date": d} for c, d in (("A", "2026-12-28"), ("C", "2026-12-28"), ("Z", "2026-12-24"))]
    assert pf.compare_pending({"rows": rows, "at": "2026-12-28T15:35:00"}, pf.OUT) == []
    r, = pf.compare_pending({"rows": rows, "at": "2026-12-28T16:31:00"}, pf.OUT)
    assert (r["hit"], r["extra"], r["missed"]) == (["A"], ["B"], ["C"])
    assert r["missed_but_candidate"] == ["C"] and not r["exact"]
    assert pf.compare_pending({"rows": [], "at": "2026-12-29T16:31:00"}, pf.OUT) == []   # 이미 대조한 날은 다시 쓰지 않는다


def test_first_prediction_is_never_overwritten(pf, monkeypatch):
    for r in pf.RULES:
        (pf.OUT / r).mkdir()
        (pf.OUT / r / "2026-12-28.json").write_text("{}")
    monkeypatch.setattr(pf, "connect_primary_db", lambda **k: pytest.fail("DB를 열면 안 된다"))
    assert pf.predict("2026-12-28")["status"] == "already_predicted"
    assert {(pf.OUT / r / "2026-12-28.json").read_text() for r in pf.RULES} == {"{}"}


def test_each_rule_adds_one_condition_to_the_previous(pf):
    cands = [{"code": "A", "etfs_aligned": ["E1"], "limit_up": False}, {"code": "B", "etfs_aligned": [], "limit_up": False},
             {"code": "C", "etfs_aligned": ["E1"], "limit_up": True}]
    assert {r: [c["code"] for c in cands if f(c)] for r, f in pf.RULES.items()} == {
        "peak-buy-20261227": ["A", "B", "C"], "peak-buy-20261227-etf60": ["A", "C"], "peak-buy-20261227-etf60-nolimit": ["A"],
        "peak-buy-20261227-etf60-nolimit-1520": ["A"]}


def test_1520_price_replaces_close_and_day_total_amount(pf):
    raw = np.sort(np.linspace(-1, 0.05, 100))
    b = bars(last=(101, 103, 100, 102, 1e8))
    assert pf.price_ok(pf.at_1520(b, 102, 60, raw))
    assert pf.at_1520(b, 102, 60, raw)["amount"] == 60
    assert not pf.price_ok(pf.at_1520(b, 99.9, 60, raw))   # 15:20에는 1년 고가를 못 넘었다(동시호가에 넘음)
    assert not pf.price_ok(pf.at_1520(b, 102, 49, raw))
    low = bars(last=(101, 103, 98, 99, 1e8))               # 종가는 밀렸지만 15:20에는 신고가였다
    assert pf.price_ok(pf.at_1520(low, 102, 60, raw)) and low[-1, 3] == 99


def test_near_miss_at_close_is_still_quoted_but_far_one_is_not(pf):
    assert pf.near_ok({**pf.features(bars(last=(101, 103, 96, 97, 1e8))), "RS12": 80})
    assert not pf.near_ok({**pf.features(bars(last=(101, 103, 90, 93, 1e8))), "RS12": 80})


def test_failed_1520_quote_delays_only_the_1520_rule(pf, monkeypatch):
    class Conn:
        def close(self): pass
    c = {"code": "A", "name": "A", "r20": .1, "etfs_aligned": ["E1"], "limit_up": False}
    monkeypatch.setattr(pf, "connect_primary_db", lambda **k: Conn())
    monkeypatch.setattr(pf, "positions", lambda day: [])
    monkeypatch.setattr(pf, "candidates", lambda conn, day: ([c], None, {}))
    rule = "peak-buy-20261227-etf60-nolimit-1520"
    r = pf.predict("2026-12-28")
    assert rule not in r["picks"] and len(r["picks"]) == 3 and r["waiting"] == [rule]
    monkeypatch.setattr(pf, "candidates", lambda conn, day: ([], [c], {}))
    assert pf.predict("2026-12-28")["picks"] == {rule: ["A"]}   # 21:40에 이 규칙만 다시 시도한다


def test_upper_limit_price_follows_krx_tick_size(pf):
    # 대주전자재료 2026-04-24, 현대차증권 2026-02-19, 필옵틱스 2026-05-06의 실제 전일 종가와 당일 상한가
    assert pf.upper_limit(141000) == 183300 and pf.upper_limit(10680) == 13880 and pf.upper_limit(48650) == 63200
    b = bars()
    b[-2, 3], b[-1] = 10680, (11000, 13880, 10900, 13880, 1e6)
    assert pf.features(b)["limit_up"] is True
    b[-1, 3] = 13800
    assert pf.features(b)["limit_up"] is False


def test_etf_trend_uses_todays_price_and_needs_full_60day_history(pf):
    up = list(range(100, 159))
    gap, align = pf.etf_trend(up, 159)
    assert gap == pytest.approx(159 / 149.5 - 1) and align == pytest.approx(149.5 / 129.5 - 1)
    assert pf.etf_trend(up[::-1], 99)[1] < 0
    assert pf.etf_trend(up[-30:], 159)[1] is None


def test_summary_lists_trading_days_without_prediction(pf):
    for d, c in (("2026-12-28", {"hit": ["A"], "extra": [], "extra_bought_recently": [], "missed": [], "exact": True}), ("2026-12-30", {"hit": [], "extra": ["B"], "extra_bought_recently": [], "missed": [], "exact": False})):
        (pf.OUT / f"{d}.json").write_text(json.dumps({"date": d, "comparison": c}))
    s = pf.summary("2026-12-30", pf.OUT)
    assert (s["days"], s["exact_days"], s["hit"], s["extra"], s["missed"]) == (2, 1, 1, 1, 0)
    assert s["missing_days"] == ["2026-12-29"]


def test_partial_composition_day_falls_back_per_etf_and_old_one_is_dropped(pf):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE etf_pdf_full_component(base_date,etf_ticker,component_code,weight,valuation_amount)")
    db.executemany("INSERT INTO etf_pdf_full_component VALUES(?,?,?,?,?)", [
        ("20261217", "E1", "000001", 5, 1), ("20261217", "E1", "000002", 9, 1), ("20261217", "E2", "000001", 5, 1),
        ("20261218", "E2", "000003", 5, 1),            # 이날은 일부 ETF만 저장됨
        ("20261224", "E1", "000003", 9, 1),            # 당일 자료는 쓰지 않는다
        ("20261101", "E3", "000001", 9, 1)])
    assert pf.compositions(db, ["E1", "E2", "E3"], "2026-12-24") == {"E1": {"000002": 1, "000001": 2}, "E2": {"000003": 1}}


def test_extra_pick_already_bought_by_site_is_marked_as_stale_position(pf):
    (pf.OUT / "2026-12-28.json").write_text(json.dumps({"date": "2026-12-28", "picks": [{"code": "A"}, {"code": "B"}], "candidates": []}))
    rows = [{"stock_code": "A", "stock_name": "A", "transaction_date": "2026-12-24"}]
    r, = pf.compare_pending({"rows": rows, "at": "2026-12-28T16:31:00"}, pf.OUT)
    assert r["extra"] == ["A", "B"] and r["extra_bought_recently"] == ["A"]


def test_etf_closes_fetch_only_missing_days_and_survive_failure(pf, tmp_path, monkeypatch):
    monkeypatch.setattr(pf, "ETF_CLOSE", tmp_path / "close.json")
    pf.ETF_CLOSE.write_text(json.dumps({"close": {"E1": {"2026-12-28": 10.0}, "E2": {"2026-12-24": 5.0}, "E3": {"2026-12-24": 7.0}}}))
    calls = []

    def fetch(code, start, end):
        calls.append((code, start, end))
        if code == "E3":
            raise OSError("연결 실패")
        return [("20261228", 1, 1, 1, 6.0, 9, 9)]

    got = pf.refresh_closes(["E1", "E2", "E3"], "2026-12-28", fetch)
    assert calls == [("E2", "20261225", "20261228"), ("E3", "20261225", "20261228")]
    assert got["E2"] == {"2026-12-24": 5.0, "2026-12-28": 6.0} and got["E3"] == {"2026-12-24": 7.0}
    assert json.loads(pf.ETF_CLOSE.read_text())["close"] == got
    before = pf.ETF_CLOSE.stat().st_ino
    pf.refresh_closes(["E1", "E2"], "2026-12-28", fetch)
    assert pf.ETF_CLOSE.stat().st_ino == before  # 새로 받은 값이 없으면 파일을 다시 쓰지 않는다


def test_factor_applies_only_where_open_price_really_gapped(pf):
    ds = [f"2026-02-{d:02d}" for d in range(1, 11)]
    flat = np.full(10, 100.0)
    # 자사주 소각: 주식 수만 줄고 주가는 이어진다 → 조정하지 않는다
    assert pf.gap_multiplier(ds, flat, flat, [("2026-02-06", 1.28), ("2026-02-06", 1.09)]).tolist() == [1.0] * 10
    # 5:1 분할: 표기일이 이틀 어긋나도 실제로 끊긴 날 앞만 조정한다
    split = np.array([100.0] * 5 + [20.0] * 5)
    assert pf.gap_multiplier(ds, split, split, [("2026-02-08", 0.2)]).tolist() == [0.2] * 5 + [1.0] * 5
    # 작은 계수는 표기일 당일의 단절만 인정한다
    small = np.array([100.0] * 5 + [90.0] * 5)
    assert pf.gap_multiplier(ds, small, small, [("2026-02-06", 0.9)]).tolist() == [0.9] * 5 + [1.0] * 5
    assert pf.gap_multiplier(ds, small, small, [("2026-02-08", 0.9)]).tolist() == [1.0] * 10
