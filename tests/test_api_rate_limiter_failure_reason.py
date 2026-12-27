import requests

import api_rate_limiter as mod


def test_connection_failure_preserves_reason_instead_of_silent_none(monkeypatch):
    limiter = mod.ApiRateLimiter()
    monkeypatch.setattr(limiter, "wait", lambda api, **kwargs: True)
    monkeypatch.setattr(mod.time, "sleep", lambda _seconds: None)

    def fail(*args, **kwargs):
        raise requests.exceptions.ConnectionError("DNS unavailable")

    monkeypatch.setattr(mod.requests, "get", fail)
    result = limiter.get("FNGUIDE", "https://example.invalid", timeout=1)

    assert result is None  # 기존 호출자 호환
    assert limiter.last_failure["kind"] == "connection_error"
    assert "DNS unavailable" in limiter.last_failure["message"]


def test_http_failure_preserves_status_code(monkeypatch):
    limiter = mod.ApiRateLimiter()
    monkeypatch.setattr(limiter, "wait", lambda api, **kwargs: True)
    monkeypatch.setattr(mod.time, "sleep", lambda _seconds: None)

    class Response:
        status_code = 403

    monkeypatch.setattr(mod.requests, "get", lambda *args, **kwargs: Response())
    assert limiter.get("FNGUIDE", "https://example.invalid") is None
    assert limiter.last_failure["kind"] == "http_error"
    assert limiter.last_failure["status_code"] == 403
