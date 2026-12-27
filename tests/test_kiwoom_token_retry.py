import requests

import collectors.kiwoom_collector as kiwoom_module


class _Response:
    def __init__(self, status_code, data=None):
        self.status_code = status_code
        self._data = data or {}
        self.content = b"{}"
        self.text = "{}"

    def json(self):
        return self._data


def _collector(monkeypatch):
    collector = kiwoom_module.KiwoomCollector.__new__(kiwoom_module.KiwoomCollector)
    collector._token = ""
    collector._token_expiry_epoch = 0
    collector.base_url = "https://example.test"
    collector.enabled = True
    collector.app_key = "app"
    collector.secret_key = "secret"
    monkeypatch.setattr(kiwoom_module.api_limiter, "wait", lambda *args, **kwargs: True)
    monkeypatch.setattr(kiwoom_module.time, "sleep", lambda seconds: sleeps.append(seconds))
    return collector


def test_http_502_retries_with_longer_backoff_then_succeeds(monkeypatch):
    global sleeps
    sleeps = []
    collector = _collector(monkeypatch)
    responses = [_Response(502), _Response(502), _Response(200, {"token": "ok"})]
    posts = []
    monkeypatch.setattr(kiwoom_module.requests, "post", lambda *args, **kwargs: posts.append(1) or responses.pop(0))
    assert collector._ensure_token_with_retry() is True
    assert len(posts) == 3
    assert sleeps == [2.0, 5.0]


def test_persistent_502_stops_after_four_attempts(monkeypatch):
    global sleeps
    sleeps = []
    collector = _collector(monkeypatch)
    posts = []
    monkeypatch.setattr(kiwoom_module.requests, "post", lambda *args, **kwargs: posts.append(1) or _Response(502))
    assert collector._ensure_token_with_retry() is False
    assert len(posts) == 4
    assert sleeps == [2.0, 5.0, 10.0]


def test_http_8050_does_not_retry(monkeypatch):
    global sleeps
    sleeps = []
    collector = _collector(monkeypatch)
    posts = []
    monkeypatch.setattr(kiwoom_module.requests, "post", lambda *args, **kwargs: posts.append(1) or _Response(400, {"error_code": "8050"}))
    assert collector._ensure_token_with_retry() is False
    assert len(posts) == 1
    assert sleeps == []


def test_rate_limiter_transient_failure_keeps_one_retry(monkeypatch):
    global sleeps
    sleeps = []
    collector = _collector(monkeypatch)
    waits = iter([False, True])
    monkeypatch.setattr(kiwoom_module.api_limiter, "wait", lambda *args, **kwargs: next(waits))
    posts = []
    monkeypatch.setattr(kiwoom_module.requests, "post", lambda *args, **kwargs: posts.append(1) or _Response(200, {"token": "ok"}))
    assert collector._ensure_token_with_retry() is True
    assert len(posts) == 1
    assert sleeps == [1.0]


def test_connection_error_keeps_one_retry(monkeypatch):
    global sleeps
    sleeps = []
    collector = _collector(monkeypatch)
    posts = []

    def post(*args, **kwargs):
        posts.append(1)
        raise requests.ConnectionError("offline")

    monkeypatch.setattr(kiwoom_module.requests, "post", post)
    assert collector._ensure_token_with_retry() is False
    assert len(posts) == 2
    assert sleeps == [1.0]
