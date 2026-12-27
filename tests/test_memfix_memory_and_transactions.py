import logging

import endpoint_swr_cache as cache


def test_bounded_map_ttl_is_consistent_for_get_contains_and_getitem(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(cache.time, "monotonic", lambda: now[0])
    values = cache.BoundedTTLMap(4, 1024, 1024, ttl_seconds=10)
    values["x"] = {"value": 1}
    assert values.get("x")["value"] == 1
    assert "x" in values
    assert values["x"]["value"] == 1
    now[0] = 111.0
    assert values.get("x") is None
    assert "x" not in values
    try:
        values["x"]
    except KeyError:
        pass
    else:
        raise AssertionError("expired __getitem__ entry was still visible")


def test_signal_precompute_keys_survive_ttl_and_stock_churn(monkeypatch, caplog):
    now = [100.0]
    monkeypatch.setattr(cache.time, "monotonic", lambda: now[0])
    precompute_keys = {
        "market", "trend_candidates", "value_candidates", "top20_candidates",
        "fin_screener", "combo_candidates", "combo_meta", "combo_v2",
        "kiwoom_cond_all", "_computing_fin_screener", "_computing_combo_v2",
    }
    values = cache.BoundedTTLMap(
        32, 1024, 32, ttl_seconds=1800,
        persistent_keys=lambda key: key in precompute_keys,
        logger=logging.getLogger("memfix-test"),
    )
    for key in precompute_keys:
        values[key] = {"data": [key]}
    for index in range(40):
        values[f"stock_{index:06d}"] = {"data": [index]}
    now[0] += 1801
    assert all(key in values for key in precompute_keys)
    assert all(values[key]["data"] for key in precompute_keys)
    assert len(values) <= 32


def test_oversized_precompute_is_stored_and_warned(monkeypatch, caplog):
    values = cache.BoundedTTLMap(
        4, 128, 8, persistent_keys=lambda key: key == "market",
        logger=logging.getLogger("memfix-test"),
    )
    with caplog.at_level(logging.WARNING, logger="memfix-test"):
        values["market"] = {"data": list(range(200))}
    assert "market" in values
    assert "exceeds max_entry_bytes" in caplog.text


def test_nonpersistent_lru_eviction_does_not_crash():
    values = cache.BoundedTTLMap(2, 10_000, 10_000)
    values["a"] = {"value": "a"}
    values["b"] = {"value": "b"}
    values["c"] = {"value": "c"}
    assert len(values) == 2
    assert "c" in values


def test_real_screener_precompute_writes_persistent_keys(monkeypatch):
    try:
        import main
    except ModuleNotFoundError as exc:
        if exc.name == "backtest_strategies.rank_accumulation":
            import pytest
            pytest.skip("clean clone lacks pre-existing rank_accumulation module")
        raise

    class FakeConn:
        def execute(self, *_args, **_kwargs):
            class Rows:
                def fetchall(self):
                    return []
            return Rows()

        def close(self):
            pass

    monkeypatch.setattr(main, "connect_primary_db", lambda: FakeConn())
    monkeypatch.setattr(main, "_process_ai_combo_autotrade", lambda _combo: None)
    monkeypatch.setattr(main, "_signal_cache", main.BoundedTTLMap(
        32, 1024 * 1024, 64 * 1024,
        persistent_keys=lambda key: key in main._SIGNAL_PRECOMPUTE_KEYS,
        logger=main.logger,
    ))
    import signal_engine
    import screener
    monkeypatch.setattr(signal_engine, "calc_market_signals", lambda _conn: [])
    monkeypatch.setattr(signal_engine, "calc_trend_candidates", lambda _conn: [])
    monkeypatch.setattr(signal_engine, "calc_value_candidates", lambda _conn: [])
    monkeypatch.setattr(signal_engine, "calc_top20_candidates", lambda _conn: [])
    monkeypatch.setattr(signal_engine, "calc_combo_v2", lambda _conn: [])
    monkeypatch.setattr(signal_engine, "calc_kiwoom_conditions", lambda _conn, _scope: {})
    monkeypatch.setattr(screener, "advanced_screening", lambda: [])
    monkeypatch.setattr(main.time, "time", lambda: 1.0)
    main._run_screener_precompute()
    assert all(key in main._signal_cache for key in (
        "market", "trend_candidates", "value_candidates", "top20_candidates",
        "fin_screener", "combo_candidates", "combo_meta", "combo_v2",
        "kiwoom_cond_all",
    ))
    for index in range(40):
        main._signal_cache[f"stock_{index:06d}"] = {"data": [index]}
    monkeypatch.setattr(cache.time, "monotonic", lambda: 1901.0)
    assert all(key in main._signal_cache for key in main._SIGNAL_PRECOMPUTE_KEYS
               if not key.startswith("_computing_"))
