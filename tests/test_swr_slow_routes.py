"""SWR behavior for the slow company-intelligence and energy-outlook GETs."""

import threading
import time


def _wait_for(predicate):
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    assert predicate()


def test_portfolio_compare_returns_stale_while_refreshing(monkeypatch):
    import routes.company_intelligence as route

    route._PORTFOLIO_COMPARE_CACHE.clear()
    route._PORTFOLIO_COMPARE_REFRESHING.clear()
    stale = {"summary": {"holdings_count": 1}, "items": [{"stock_code": "OLD"}]}
    fresh = {"summary": {"holdings_count": 2}, "items": [{"stock_code": "NEW"}]}
    started = threading.Event()
    release = threading.Event()

    def rebuild(limit):
        assert limit == 30
        started.set()
        assert release.wait(2)
        return fresh

    monkeypatch.setattr(route, "_build_portfolio_compare", rebuild)
    route._PORTFOLIO_COMPARE_CACHE[30] = (
        time.monotonic() - route._PORTFOLIO_COMPARE_CACHE_TTL_SEC - 1,
        stale,
    )

    assert route.compare_portfolio_holdings(30) == stale
    assert started.wait(1)
    release.set()
    _wait_for(lambda: route._PORTFOLIO_COMPARE_CACHE[30][1] == fresh)


def test_energy_summary_returns_stale_while_refreshing(monkeypatch):
    import routes.energy_outlook as route

    route._CACHE.clear()
    route._REFRESHING.clear()
    stale = {"generated_at": "old", "commodities": []}
    fresh = {"generated_at": "new", "commodities": [{"code": "X"}]}
    started = threading.Event()
    release = threading.Event()

    def rebuild():
        started.set()
        assert release.wait(2)
        return fresh

    monkeypatch.setattr(route, "_build_summary", rebuild)
    route._CACHE["summary"] = {"at": time.time() - route.TTL - 1, "data": stale}

    assert route.energy_summary() == stale
    assert started.wait(1)
    release.set()
    _wait_for(lambda: route._CACHE["summary"]["data"] == fresh)


def test_energy_topics_returns_stale_while_refreshing(monkeypatch):
    import routes.energy_outlook as route

    route._CACHE.clear()
    route._REFRESHING.clear()
    stale = {"channel": "Trillion_labs", "posts": [{"id": 1}]}
    fresh = {"channel": "Trillion_labs", "posts": [{"id": 2}]}
    started = threading.Event()
    release = threading.Event()

    def rebuild(limit):
        assert limit == 160
        started.set()
        assert release.wait(2)
        return fresh

    monkeypatch.setattr(route, "_build_topics", rebuild)
    route._CACHE["topics:160"] = {"at": time.time() - route.TTL - 1, "data": stale}

    assert route.trillion_topics(160) == stale
    assert started.wait(1)
    release.set()
    _wait_for(lambda: route._CACHE["topics:160"]["data"] == fresh)
