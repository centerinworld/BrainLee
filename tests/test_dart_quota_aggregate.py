import json
from datetime import date
import api_rate_limiter
from api_rate_limiter import ApiRateLimiter


def test_dart_aggregate_restores_from_key_buckets(tmp_path, monkeypatch):
    state = tmp_path / "quota.json"
    lock = tmp_path / "quota.lock"
    state.write_text(json.dumps({"DART": {
        "today": date.today().isoformat(), "count_today": 18,
        "key_counts": {"KEY1": 7, "KEY2": 5, "KEY3": 3, "KEY4": 2,
                        "UNASSIGNED": 1}, "callers": {}
    }}))
    monkeypatch.setattr(api_rate_limiter, "_STATE_FILE", state)
    monkeypatch.setattr(api_rate_limiter, "_STATE_LOCK_FILE", lock)
    limiter = ApiRateLimiter()
    assert limiter._states["DART"].count_today == 18
    assert limiter._states["DART"].count_today == sum((7, 5, 3, 2, 1))


def test_dart_wait_keeps_aggregate_consistent(tmp_path, monkeypatch):
    state = tmp_path / "quota.json"
    lock = tmp_path / "quota.lock"
    state.write_text(json.dumps({"DART": {
        "today": date.today().isoformat(), "count_today": 18,
        "key_counts": {"KEY1": 7}, "callers": {}
    }}))
    monkeypatch.setattr(api_rate_limiter, "_STATE_FILE", state)
    monkeypatch.setattr(api_rate_limiter, "_STATE_LOCK_FILE", lock)
    limiter = ApiRateLimiter()
    assert limiter.wait("DART", quota_key="KEY1", caller="test", extra_sleep=0)
    saved = json.loads(state.read_text())["DART"]
    assert saved["count_today"] == sum(saved["key_counts"].values())
