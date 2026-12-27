import api_rate_limiter
from api_rate_limiter import ApiRateLimiter, _API_CONFIG


def test_dart_is_four_key_buckets_without_exposing_values(tmp_path, monkeypatch):
    monkeypatch.setattr(api_rate_limiter, "_STATE_FILE", tmp_path / "quota.json")
    monkeypatch.setattr(api_rate_limiter, "_STATE_LOCK_FILE", tmp_path / "quota.lock")
    assert _API_CONFIG["DART"]["per_key"] is True
    assert _API_CONFIG["DART"]["key_count"] == 4
    limiter = ApiRateLimiter()
    assert limiter.wait("DART", quota_key="KEY3", caller="test", extra_sleep=0)
    assert limiter.status()["DART"]["per_key_limit"] == 20000


def test_unassigned_bucket_is_separate(tmp_path, monkeypatch):
    monkeypatch.setattr(api_rate_limiter, "_STATE_FILE", tmp_path / "quota.json")
    monkeypatch.setattr(api_rate_limiter, "_STATE_LOCK_FILE", tmp_path / "quota.lock")
    limiter = ApiRateLimiter()
    assert limiter.wait("DART", quota_key="KEY4", caller="test", extra_sleep=0)
    assert limiter.wait("DART", caller="legacy", extra_sleep=0)
