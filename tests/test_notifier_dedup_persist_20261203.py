import json

import notifier


class _Resp:
    ok = True
    status_code = 200

    def __init__(self, text):
        self._text = text

    def json(self):
        return {"ok": True, "result": {"message_id": 1, "text": self._text}}


def _setup(monkeypatch, tmp_path, sent):
    path = tmp_path / "telegram_sent.json"
    monkeypatch.setattr(notifier, "_SENT_FILE", str(path))
    monkeypatch.setattr(notifier, "_sent", set())  # fresh process: history never loaded
    monkeypatch.setattr(notifier.config, "TELEGRAM_BOT_TOKEN", "t", raising=False)
    monkeypatch.setattr(notifier.config, "TELEGRAM_CHAT_ID", "c", raising=False)

    def post(url, json=None, timeout=None):
        sent.append(json["text"])
        return _Resp(json["text"])

    monkeypatch.setattr(notifier.requests, "post", post)
    return path


def test_fresh_process_respects_and_preserves_existing_keys(monkeypatch, tmp_path):
    sent = []
    path = _setup(monkeypatch, tmp_path, sent)
    path.write_text(json.dumps(["alert_a", "alert_b"]))
    assert notifier.send("again", key="alert_a") is False
    assert notifier.send("new", key="alert_c") is True
    assert set(json.loads(path.read_text())) == {"alert_a", "alert_b", "alert_c"}
    assert sent == ["new"]


def test_purge_removes_old_keys_despite_merge(monkeypatch, tmp_path):
    path = _setup(monkeypatch, tmp_path, [])
    path.write_text(json.dumps(["x_2020-01-01", "keep"]))
    notifier.purge_old_keys()
    assert set(json.loads(path.read_text())) == {"keep"}
