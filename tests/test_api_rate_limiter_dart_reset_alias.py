import json
from datetime import date

import api_rate_limiter as mod


def test_new_day_resets_persisted_dart_state(tmp_path, monkeypatch):
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"DART": {"today": "2026-11-06", "count_today": 20000,
                                         "key_counts": {"KEY1": 20000}, "callers": {"old": 1}}}))
    monkeypatch.setattr(mod, "_STATE_FILE", state)
    monkeypatch.setattr(mod, "_STATE_LOCK_FILE", tmp_path / "state.lock")
    limiter = mod.ApiRateLimiter()
    saved = json.loads(state.read_text())["DART"]
    assert saved["today"] == date.today().isoformat()
    assert saved["count_today"] == 0
    assert saved["key_counts"] == {}
    assert saved["callers"] == {}


def test_dart_aliases_share_one_bucket(tmp_path, monkeypatch):
    state = tmp_path / "state.json"
    monkeypatch.setattr(mod, "_STATE_FILE", state)
    monkeypatch.setattr(mod, "_STATE_LOCK_FILE", tmp_path / "state.lock")
    monkeypatch.setitem(mod._API_CONFIG["DART"], "min_interval", 0)
    monkeypatch.setitem(mod._API_CONFIG["DART"], "jitter", 0)
    limiter = mod.ApiRateLimiter()
    assert limiter.wait("DART", quota_key="KEY1", caller="a")
    assert limiter.wait("DART", quota_key="DART_API_KEY", caller="b")
    saved = json.loads(state.read_text())["DART"]
    assert saved["key_counts"] == {"KEY1": 2}
    assert saved["count_today"] == 2
