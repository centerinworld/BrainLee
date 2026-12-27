"""스탁이지 조회 일정·차단 대기·신 모멘텀 미러 연결 (2026-12-26). 네트워크·운영 DB를 쓰지 않는다."""
import importlib.util
import json
import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

import stockeasy_browser as sb

ROOT = Path(__file__).resolve().parents[1]
THU = datetime(2026, 12, 24, 15, 40)


OK = {"status": 200, "body": {"success": True}}


@pytest.fixture
def site(tmp_path, monkeypatch):
    from contextlib import contextmanager
    import stockeasy_visit_extras as extras
    clock = {"now": THU.timestamp(), "calls": 0, "extras": [], "result": lambda paths: {p: OK for p in paths}}
    monkeypatch.setattr(sb, "CACHE", tmp_path / "cache.json")
    monkeypatch.setattr(sb, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(sb, "LOCK", tmp_path / "run" / "lock")
    monkeypatch.setattr(sb, "_now", lambda: clock["now"])

    class Session:
        def fetch(self, paths):
            return clock["result"](paths)

    @contextmanager
    def opened(headless=True):
        clock["calls"] += 1
        yield Session()

    def run(session, slot):  # 방문 중 부가 수집기는 새로 열지 않고 같은 세션을 쓴다
        with sb._lock(0):
            sb._fetch(["/ledger"])
        clock["extras"].append(slot.hour)

    monkeypatch.setattr(sb, "_open", opened)
    monkeypatch.setattr(extras, "run", run)
    return clock


def at(clock, *args):
    clock["now"] = datetime(*args).timestamp()


def test_three_visits_a_day_after_1530_and_none_elsewhere(site):
    at(site, 2026, 12, 24, 0, 0)
    visits = []
    for minute in range(4 * 1440):  # 12-24(목)~12-27(일), 매분 요청
        before = site["calls"]
        try:
            sb.current_snapshot()
        except sb.SourceBackoff:
            pass
        if site["calls"] > before:
            visits.append(datetime.fromtimestamp(site["now"]).strftime("%m-%d %H:%M"))
        site["now"] += 60
    assert visits == ["12-24 15:30", "12-24 16:30", "12-24 17:30"]  # 성탄절·주말은 0회
    assert site["extras"] == [15, 16, 17]


def test_readers_and_other_jobs_never_add_a_visit(site):
    with pytest.raises(sb.SourceBackoff):
        sb.fetch_portfolios()
    assert site["calls"] == 0
    sb.current_snapshot()
    assert set(sb.fetch_portfolios()) == {"1", "2", "3", "5"}
    for call in (lambda: sb._lock(0), lambda: sb._fetch(["/x"])):
        with pytest.raises(sb.SourceBackoff):
            call()
    assert site["calls"] == 1 and sb._session is None


def test_refused_connection_is_not_retried_in_the_same_hour(site):
    def refuse(paths):
        raise RuntimeError("Page.goto: net::ERR_CONNECTION_REFUSED")
    site["result"] = refuse
    with pytest.raises(RuntimeError):
        sb.current_snapshot()
    with pytest.raises(sb.SourceBackoff, match="ERR_CONNECTION_REFUSED"):
        sb.current_snapshot()
    assert site["calls"] == 1 and sb.read_state()["reason"] == "connection_refused"
    at(site, 2026, 12, 24, 16, 31)
    site["result"] = lambda paths: {p: OK for p in paths}
    sb.current_snapshot()
    assert site["calls"] == 2 and sb.read_state()["reason"] is None


@pytest.mark.parametrize("status", [401, 0])
def test_expired_login_is_reported_as_login_not_generic_failure(site, status):
    site["result"] = lambda paths: {p: {"status": status, "body": None} for p in paths}
    with pytest.raises(sb.NotLoggedIn):
        sb.current_snapshot()
    assert sb.read_state()["reason"] == "login_required" and site["calls"] == 1


def test_later_failure_keeps_todays_values_but_records_the_problem(site):
    sb.current_snapshot()
    at(site, 2026, 12, 24, 16, 31)
    site["result"] = lambda paths: {p: {"status": 200 if "/2/" in p else 500, "body": {"success": True}} for p in paths}
    assert set(sb.current_snapshot()["portfolios"]) == {"1", "2", "3", "5"}
    assert sb.read_state()["reason"] == "incomplete_response"


def test_yesterdays_values_are_not_served_after_todays_update(site):
    at(site, 2026, 12, 23, 17, 40)
    sb.current_snapshot()
    at(site, 2026, 12, 24, 15, 29)
    sb.fetch_portfolios()
    at(site, 2026, 12, 24, 15, 31)
    with pytest.raises(sb.SourceBackoff):
        sb.fetch_portfolios()


def test_metrics_pages_reuse_the_open_session(tmp_path, monkeypatch):
    import stockeasy_visit_extras as extras
    opened = []

    class Daily:
        OUT, PAGES = tmp_path, {"etf_sector": "/etf/sector"}

        @classmethod
        def main(cls):
            assert cls.PAGES == {}  # 비어 있어야 브라우저를 또 열지 않는다
            return {"status": "saved"}

    class Session:
        def open(self, path):
            opened.append(path)
            return "화면"

    monkeypatch.setattr(extras, "_script", lambda name: Daily)
    assert extras.save_site_metrics(Session()) == "saved" and opened == ["/etf/sector"]


# ── 미러 ──────────────────────────────────────────────────────
def test_new_momentum_is_connected_as_paper_only_mirror():
    import peak_monitor as peak
    import stockeasy_analyzer as an
    from routes import trend
    assert an.STRATEGY_PORTFOLIO_IDS == {"momentum": 1, "peak": 2, "value": 3, "momentum_v2": 5}
    assert "momentum_v2_mirror" in trend.MIRROR_STRATEGIES
    assert "momentum_v2" in peak.MIRROR_ONLY and "momentum_v2" not in peak.STRATEGY_NAMES


class Server:
    def __init__(self, key, cash, active=()):
        self.key, self.cash, self.active, self.calls = key, cash, list(active), []

    def get(self, path):
        if "holdings" in path:
            return list(self.active)
        if path.startswith("/api/trend/ledger/"):
            return {"summary": {"balance_krw": self.cash}}

    def post(self, path, data):
        self.calls.append((path.rsplit("/", 1)[1], data))
        if path.endswith("buy"):
            self.cash -= data["quantity"] * data["buy_price"] * 1.002
        if path.endswith("sell"):
            self.cash += 10_000_000
        return {"status": "ok"}


@pytest.fixture
def peak(monkeypatch):
    import peak_monitor as p
    for d in (p._MIRROR_BUY_HOLDS, p._EXIT_MISS_COUNTS, p._EXIT_MISS_SNAPSHOT):
        d.clear()
    monkeypatch.setattr(p, "_SNAPSHOT_ID", None)
    return p


def install(monkeypatch, p, server):
    monkeypatch.setattr(p, "api_get", server.get)
    monkeypatch.setattr(p, "api_post", server.post)
    return server


def hold(name, price=50_000):
    return {"name": name, "stock_code": "123456", "current_price": price, "buy_price": price, "entry_date": "2026-12-24", "hold_days": 1}


def test_twenty_slots_are_all_filled_even_after_losses(monkeypatch, peak):
    s = install(monkeypatch, peak, Server("momentum_v2_mirror", 70_000_000))
    out = peak.sync_mirror("momentum_v2", [hold(f"S{i}") for i in range(20)], [], "2026-12-24 15:31")
    qty = [d["quantity"] for k, d in s.calls if k == "buy"]
    assert out["bought"] == 20 and min(qty) >= max(qty) * 0.9


def test_sells_come_first_and_use_todays_site_price(monkeypatch, peak):
    old = {"stock_name": "OLD", "is_active": 1, "current_price": 111, "buy_price": 100}
    s = install(monkeypatch, peak, Server("momentum_mirror", 0, [old]))
    out = peak.sync_mirror("momentum", [hold("NEW")], [{"name": "OLD", "sell_price": 95}], "2026-12-24 15:31")
    assert [k for k, _ in s.calls] == ["sell", "buy"] and out["bought"] == 1
    assert s.calls[0][1]["sell_price"] == 95


def test_mirror_price_updates_are_not_dropped(monkeypatch, peak):
    act = [{"stock_name": f"S{i}", "is_active": 1, "current_price": 1, "hold_days": 0} for i in range(20)]
    s = install(monkeypatch, peak, Server("momentum_mirror", 0, act))
    peak.sync_mirror("momentum", [hold(f"S{i}") for i in range(20)], [], "2026-12-24 15:31")
    assert sum(k == "update" for k, _ in s.calls) == 20


def test_rereading_the_same_snapshot_does_not_confirm_an_exit(monkeypatch, peak):
    act = [{"stock_name": "GONE", "is_active": 1, "current_price": 100, "buy_price": 100}]
    install(monkeypatch, peak, Server("momentum_mirror", 0, act))
    sold = []
    for sid in (1, 1, 1, 2):
        monkeypatch.setattr(peak, "_SNAPSHOT_ID", sid)
        sold.append(peak.sync_mirror("momentum", [hold("X", 0)], [], "2026-12-24 15:31")["sold"])
    assert sold == [0, 0, 0, 1]


# ── 매도 판정 입력 ────────────────────────────────────────────
def snapshot_module():
    spec = importlib.util.spec_from_file_location("snap_1226", ROOT / "scripts/ops/stockeasy_1520_snapshot.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_hidden_etf_is_restored_from_record_then_past_assignment():
    m = snapshot_module()
    hist = [{"transaction_id": 1, "stock_code": "A", "transaction_date": "2026-11-01", "etf_code": "E1"},
            {"transaction_id": 2, "stock_code": "A", "transaction_date": "2026-12-01", "etf_code": "E2"}]
    rows = [{"transaction_id": 1, "stock_code": "A", "etf_code": None}, {"transaction_id": 9, "stock_code": "A", "etf_code": None},
            {"transaction_id": 8, "stock_code": "B", "etf_code": None}, {"transaction_id": 7, "stock_code": "C", "etf_code": "E7"}]
    got = [(r["etf_code"], r["ref_source"]) for r in m.restore_etf_refs(rows, hist)]
    assert got == [("E1", "recorded"), ("E2", "past_assignment"), (None, "unassigned"), ("E7", "site")]


def test_etf_history_gap_is_filled_by_1520_prices_or_rejected(monkeypatch):
    m = snapshot_module()
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE price_history (stock_code TEXT, date TEXT, close REAL)")
    c.execute("CREATE TABLE stockeasy_price_1520 (trade_date TEXT, stock_code TEXT, price REAL)")
    c.executemany("INSERT INTO price_history VALUES ('E',?,10)", [(f"2026-11-{d:02d}",) for d in range(1, 31)])
    monkeypatch.setattr(m.R, "load_price_factors", lambda *_: {})
    b = {"stock_code": "S", "stock_name": "s", "transaction_date": "2026-12-01", "price": 100, "etf_code": "E", "ref_source": "recorded"}
    prices = {"S": {"price": 100, "low": 99}, "E": {"price": 9}}
    assert m.predict(c, "momentum_v2", b, "2026-12-24", prices)["status"] == "history_stale"
    c.executemany("INSERT INTO stockeasy_price_1520 VALUES (?,'E',10)", [(f"2026-12-{d:02d}",) for d in range(1, 24)])
    r = m.predict(c, "momentum_v2", b, "2026-12-24", prices)
    assert r["status"] == "ok" and r["ours"]


def test_retired_old_momentum_mirror_is_not_synced(monkeypatch, peak):
    import stockeasy_analyzer
    synced = []
    monkeypatch.setattr(stockeasy_analyzer, "fetch_strategy_api", lambda s: {"holdings": [], "exits": []})
    monkeypatch.setattr(peak, "sync_mirror", lambda s, *a, **k: synced.append(s) or {})
    monkeypatch.setattr(peak, "api_get", lambda path: [])
    for s in [*peak.STRATEGY_NAMES, *peak.MIRROR_ONLY]:
        peak.run_once(None, s)
    assert sorted(synced) == ["momentum_v2", "peak", "value"]
