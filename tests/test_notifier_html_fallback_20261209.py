import notifier


class _Resp:
    def __init__(self, ok, status, payload, text=""):
        self.ok = ok
        self.status_code = status
        self._payload = payload
        self.text = text

    def json(self):
        return self._payload


def test_html_parse_400_retries_as_plain_text(monkeypatch, tmp_path):
    monkeypatch.setattr(notifier, "_SENT_FILE", str(tmp_path / "s.json"))
    monkeypatch.setattr(notifier, "_sent", set())
    monkeypatch.setattr(notifier.config, "TELEGRAM_BOT_TOKEN", "t", raising=False)
    monkeypatch.setattr(notifier.config, "TELEGRAM_CHAT_ID", "c", raising=False)
    calls = []

    def post(url, json=None, timeout=None):
        calls.append(dict(json))
        if json.get("parse_mode") == "HTML":
            bad = {"ok": False, "description": "Bad Request: can't parse entities: Unsupported start tag \"module\""}
            return _Resp(False, 400, bad, text=bad["description"])
        return _Resp(True, 200, {"ok": True, "result": {"message_id": 7, "text": json["text"]}})

    monkeypatch.setattr(notifier.requests, "post", post)
    out = notifier.send_with_receipt("File x, in <module>\nboom")
    assert out["ok"] and out["sent"] and out["message_ids"] == [7]
    assert calls[0].get("parse_mode") == "HTML"
    assert "parse_mode" not in calls[1]


def test_other_400_does_not_retry(monkeypatch, tmp_path):
    monkeypatch.setattr(notifier, "_SENT_FILE", str(tmp_path / "s.json"))
    monkeypatch.setattr(notifier, "_sent", set())
    monkeypatch.setattr(notifier.config, "TELEGRAM_BOT_TOKEN", "t", raising=False)
    monkeypatch.setattr(notifier.config, "TELEGRAM_CHAT_ID", "c", raising=False)
    calls = []

    def post(url, json=None, timeout=None):
        calls.append(1)
        bad = {"ok": False, "description": "Bad Request: chat not found"}
        return _Resp(False, 400, bad, text=bad["description"])

    monkeypatch.setattr(notifier.requests, "post", post)
    out = notifier.send_with_receipt("hello")
    assert not out["ok"] and len(calls) == 1
