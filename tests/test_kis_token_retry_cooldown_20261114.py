"""KIS 토큰 발급 실패 후 60초 쿨다운: 실패 직후 호출마다 tokenP를 다시 POST하지 않는다."""
import time

import kis_client


def _client(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)   # kis_token.json 캐시 파일 격리
    # 장중 시간대에 실제 텔레그램 알림이 나가지 않도록 차단
    monkeypatch.setattr(kis_client.KISClient, "_alert_token_failure", lambda self: None)
    return kis_client.KISClient()


class _Resp:
    def __init__(self, data):
        self._d = data

    def json(self):
        return self._d


def test_failed_issue_enters_cooldown_and_skips_network(monkeypatch, tmp_path):
    c = _client(monkeypatch, tmp_path)
    calls = []

    def fake_post(url, data=None, timeout=None, **kw):
        calls.append(timeout)
        return _Resp({"error_code": "EGW00133", "error_description": "1분당 1회"})

    monkeypatch.setattr(kis_client.requests, "post", fake_post)
    assert c.get_token() is None
    assert c.get_token() is None
    assert c.get_token() is None
    assert len(calls) == 1 and calls[0] == 10          # 첫 실패만 네트워크 호출, 타임아웃 지정


def test_retry_allowed_after_cooldown_and_success_clears(monkeypatch, tmp_path):
    c = _client(monkeypatch, tmp_path)
    seq = [{"error_code": "X"}, {"access_token": "tok", "expires_in": 86400}]
    calls = []

    def fake_post(url, data=None, timeout=None, **kw):
        calls.append(1)
        return _Resp(seq.pop(0))

    monkeypatch.setattr(kis_client.requests, "post", fake_post)
    assert c.get_token() is None
    c._token_retry_after = time.time() - 1             # 쿨다운 경과
    assert c.get_token() == "tok"
    assert len(calls) == 2
