import json
from datetime import date

import api_rate_limiter as limiter_mod


def test_dart_key_pool_cannot_exceed_sum_of_key_limits(tmp_path, monkeypatch):
    state_file = tmp_path / "quota.json"
    lock_file = tmp_path / "quota.json.lock"
    monkeypatch.setattr(limiter_mod, "_STATE_FILE", state_file)
    monkeypatch.setattr(limiter_mod, "_STATE_LOCK_FILE", lock_file)
    monkeypatch.setitem(limiter_mod._API_CONFIG, "DART", {
        "min_interval": 0.0, "jitter": 0.0, "daily_limit": 2,
        "per_key": True, "key_count": 2, "warn_at": 0.8,
        "cooldown": 1, "max_retries": 0,
    })
    limiter = limiter_mod.ApiRateLimiter()
    assert limiter.wait("DART", quota_key="KEY3")
    assert limiter.wait("DART", quota_key="KEY3")
    assert not limiter.wait("DART", quota_key="KEY3")
    assert limiter.wait("DART", quota_key="KEY4")
    assert limiter.wait("DART", quota_key="KEY4")
    assert not limiter.wait("DART", quota_key="KEY4")
    state = json.loads(state_file.read_text())["DART"]
    assert sum(state["key_counts"].values()) == 4
    assert state["key_counts"] == {"KEY3": 2, "KEY4": 2}
