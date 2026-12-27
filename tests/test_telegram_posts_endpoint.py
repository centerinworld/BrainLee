"""/api/telegram/posts 가 null 이 아니라 {total, items} 를 돌려준다 (관리자 텔레그램 화면 크래시 회귀)."""
import sqlite3

from routes import telegram as tg


def _mem():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE telegram_channels(channel_id TEXT, channel_name TEXT, entity_hint TEXT, is_active INT)")
    c.executemany("INSERT INTO telegram_channels VALUES(?,?,?,1)", [
        ("@alpha", "Alpha 공개 채널", "@alpha"),
        ("-100123456", "private account", "-100123456"),
    ])
    c.execute("CREATE TABLE telegram_channel_posts(channel_id TEXT, message_id INT, msg_date TEXT, text TEXT, "
              "has_photo INT, photo_path TEXT, has_document INT, file_name TEXT, views INT)")
    c.executemany("INSERT INTO telegram_channel_posts VALUES(?,?,?,?,?,?,?,?,?)", [
        ("@alpha", 1, "2026-11-20", "삼성전자 뉴스", 0, "", 0, None, 10),
        ("@alpha", 2, "2026-11-21", "SK하이닉스 메일 a.person@example.com 010-1234-5678 token=abcdefghijklmnopqrstuvwxyz123456", 1, "/p/2.jpg", 0, None, 5),
        ("-100123456", 3, "2026-11-21", "private message", 0, "", 1, "x.pdf", 1),
    ])
    return c


def test_posts_returns_total_and_items(monkeypatch):
    monkeypatch.setattr(tg, "_db", _mem)
    r = tg.get_posts()
    assert r["total"] == 2 and len(r["items"]) == 2
    assert all("channel_id" not in item and "message_id" not in item for item in r["items"])
    assert next(x for x in r["items"] if x["has_saved_photo"])["text"] == "SK하이닉스 메일 a***@e***.com [phone redacted] token=[redacted]"
    r = tg.get_posts(channel_name="Alpha 공개 채널", q="하이닉스")
    assert r["total"] == 1 and r["items"][0]["text"].startswith("SK하이닉스")
    assert tg.get_posts(q="없는말")["items"] == []


def test_public_text_redactor_covers_urls_keys_and_long_tokens():
    value = "email x@y.example.com phone +82 10-1234-5678 https://x.test/?access_token=secret-value key=abcdefghijklmnopqrstuvwxyz123456"
    redacted = tg.redact_public_text(value)
    assert "x***@y***.com" in redacted
    assert "[phone redacted]" in redacted
    assert "access_token=[redacted]" in redacted
    assert "abcdefghijklmnopqrstuvwxyz123456" not in redacted
    assert "[redacted]" in redacted
