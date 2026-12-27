import time
import types
import pytest
if not __import__("os").access("/Volumes/Realtek_NVME/stock_dashboard/runtime/peak_monitor.log", __import__("os").W_OK):
    pytest.skip("hard-coded peak_monitor.log path is not writable", allow_module_level=True)

import peak_monitor as peak


def _reset_update_state():
    with peak._UPDATE_STATE_LOCK:
        for future in list(peak._PENDING_UPDATE_META):
            future.cancel()
        peak._PENDING_UPDATE_META.clear()
        peak._PENDING_UPDATE_POSTS.clear()
        peak._UPDATE_OUTCOMES.clear()


def test_slow_server_is_bounded_and_every_submission_is_terminal(monkeypatch):
    _reset_update_state()
    monkeypatch.setattr(peak, "API_UPDATE_STALE_AFTER", 0.01)
    monkeypatch.setattr(peak, "API_UPDATE_REAPER_INTERVAL", 0.002)

    def slow_post(path, data):
        time.sleep(0.06)
        return {"status": "ok"}

    monkeypatch.setattr(peak, "api_post", slow_post)
    attempted = 20
    for i in range(attempted):
        peak.api_post_background(
            "/api/trend/update",
            {"strategy": f"s{i % 3}", "stock_name": f"n{i}", "current_price": 1},
        )

    deadline = time.monotonic() + 1.0
    while len(peak._UPDATE_OUTCOMES) < attempted and time.monotonic() < deadline:
        time.sleep(0.005)

    assert len(peak._UPDATE_OUTCOMES) == attempted
    assert any(row["outcome"] == "timed_out" for row in peak._UPDATE_OUTCOMES)
    assert len(peak._PENDING_UPDATE_POSTS) <= peak.API_UPDATE_MAX_PENDING
    assert len(peak._PENDING_UPDATE_META) <= peak.API_UPDATE_MAX_WORKERS
    assert all(row["outcome"] in {
        "delivered", "failed", "timed_out", "coalesced",
        "skipped_global_cap", "skipped_strategy_cap", "skipped_worker_cap",
    } for row in peak._UPDATE_OUTCOMES)


def test_same_key_is_coalesced_while_first_update_is_pending(monkeypatch):
    _reset_update_state()
    monkeypatch.setattr(peak, "API_UPDATE_STALE_AFTER", 1.0)
    monkeypatch.setattr(peak, "api_post", lambda path, data: {"status": "ok"})
    data = {"strategy": "momentum", "stock_name": "루닛", "current_price": 100}
    peak.api_post_background("/api/trend/update", data)
    peak.api_post_background("/api/trend/update", data)
    deadline = time.monotonic() + 1.0
    while len(peak._UPDATE_OUTCOMES) < 2 and time.monotonic() < deadline:
        time.sleep(0.005)
    outcomes = list(peak._UPDATE_OUTCOMES)
    assert len(outcomes) == 2
    assert sum(row["outcome"] == "coalesced" for row in outcomes) == 1
    assert sum(row["outcome"] == "delivered" for row in outcomes) == 1


def test_recovery_buy_failure_is_terminal_for_site_entry(monkeypatch):
    peak._RECOVERY_BUY_OUTCOMES.clear()
    calls = []
    fake = types.SimpleNamespace(
        fetch_strategy_api=lambda strategy: {
            "holdings": [{
                "name": "루닛", "entry_date": "2026-10-23", "hold_days": 16,
                "buy_price": 100, "current_price": 100,
            }],
            "exits": [],
        }
    )
    monkeypatch.setitem(__import__("sys").modules, "stockeasy_analyzer", fake)
    monkeypatch.setattr(peak, "sync_mirror", lambda *args, **kwargs: {})
    monkeypatch.setattr(peak, "api_get", lambda path: [] if "holdings" in path else None)

    def failed_buy(path, data):
        if path == "/api/trend/buy":
            calls.append(data)
        return None

    monkeypatch.setattr(peak, "api_post", failed_buy)
    peak.run_once(None, "momentum")
    peak.run_once(None, "momentum")

    assert len(calls) == 1
    assert peak._RECOVERY_BUY_OUTCOMES[("momentum", "루닛", "2026-10-23")] == "failed"


def test_successful_buy_and_sell_are_not_resent(monkeypatch):
    peak._RECOVERY_BUY_OUTCOMES.clear()
    buy_calls = []
    sell_calls = []
    state = {"active": False}
    fake = types.SimpleNamespace(
        fetch_strategy_api=lambda strategy: {
            "holdings": [{"name": "루닛", "entry_date": "2026-10-23", "hold_days": 16,
                          "buy_price": 100, "current_price": 100}] if not state["active"] else [],
            "exits": [{"name": "루닛", "sell_price": 110, "hold_days": 17}]
            if state.get("exiting") else [],
        }
    )
    monkeypatch.setitem(__import__("sys").modules, "stockeasy_analyzer", fake)
    monkeypatch.setattr(peak, "sync_mirror", lambda *args, **kwargs: {})

    def api_get(path):
        if "holdings" not in path:
            return None
        if state["active"]:
            return [{"stock_name": "루닛", "is_active": True, "strategy": "momentum",
                     "buy_price": 100, "current_price": 100, "quantity": 1}]
        return []

    monkeypatch.setattr(peak, "api_get", api_get)

    def successful_buy(path, data):
        if path == "/api/trend/buy":
            buy_calls.append(data)
            state["active"] = True
            return {"status": "ok"}
        if path == "/api/trend/sell":
            sell_calls.append(data)
            state["active"] = False
            return {"status": "ok"}
        return {"status": "ok"}

    monkeypatch.setattr(peak, "api_post", successful_buy)
    peak.run_once(None, "momentum")
    peak.run_once(None, "momentum")
    assert len(buy_calls) == 1

    state["exiting"] = True
    peak.run_once(None, "momentum")
    peak.run_once(None, "momentum")
    assert len(sell_calls) == 1
