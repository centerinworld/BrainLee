from valuation_guards import guard_pbr, guard_per


def test_valuation_guards_follow_contract():
    assert guard_per(None) is None
    assert guard_per(0) is None
    assert guard_per(47.09, -15) is None
    assert guard_per(47.09) == 47.09
    assert guard_pbr(1.2, -1) is None
    assert guard_pbr(1.2) == 1.2


def test_market_route_guards_cached_rows(monkeypatch):
    from routes import signals
    monkeypatch.setattr(signals, "_cache", lambda: {"market": {"at": 10**20, "data": [
        {"stock_code": "019170", "per": 47.09, "eps": -15, "pbr": 1.2, "bps": 10},
        {"stock_code": "005930", "per": 12.0, "eps": 1000, "pbr": 1.4, "bps": 50000},
    ]}})
    monkeypatch.setattr(signals._t, "time", lambda: 10**20)
    rows = signals.get_market_signals()
    assert rows[0]["per"] is None and rows[0]["pbr"] == 1.2
    assert rows[1]["per"] == 12.0 and rows[1]["pbr"] == 1.4
