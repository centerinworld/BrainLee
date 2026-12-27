import asyncio
from pathlib import Path

import pytest
if not __import__("os").access("/Volumes/Realtek_NVME/stock_dashboard/runtime/telegram_collector.log", __import__("os").W_OK):
    pytest.skip("hard-coded telegram_collector.log path is not writable", allow_module_level=True)

import telegram_collector as collector


def test_scheduled_collection_refuses_missing_session_without_start(monkeypatch, tmp_path):
    started = False

    class NeverStartClient:
        def __init__(self, *args):
            pass

        async def start(self, **kwargs):
            nonlocal started
            started = True

    monkeypatch.setitem(__import__("sys").modules, "telethon", type("M", (), {"TelegramClient": NeverStartClient}))
    monkeypatch.setattr(
        collector,
        "get_config",
        lambda: {"api_id": "123", "api_hash": "hash", "phone": "", "session": str(tmp_path / "missing")},
    )

    with pytest.raises(RuntimeError, match="세션 파일 없음"):
        asyncio.run(collector.run_collect([], fail_on_channel_error=True))
    assert started is False


def test_scheduled_collection_uses_existing_session_and_never_calls_start(monkeypatch, tmp_path):
    session = tmp_path / "telegram_session.session"
    session.write_bytes(b"offline fixture")
    events = []

    class FakeClient:
        def __init__(self, path, api_id, api_hash):
            events.append(("init", path, api_id, api_hash))

        async def connect(self):
            events.append("connect")

        async def is_user_authorized(self):
            return True

        async def get_dialogs(self):
            events.append("dialogs")

        async def disconnect(self):
            events.append("disconnect")

        async def start(self, **kwargs):
            raise AssertionError("scheduled collection must not call start()")

    monkeypatch.setitem(__import__("sys").modules, "telethon", type("M", (), {"TelegramClient": FakeClient}))
    monkeypatch.setattr(
        collector,
        "get_config",
        lambda: {"api_id": "123", "api_hash": "hash", "phone": "", "session": str(session.with_suffix(""))},
    )
    monkeypatch.setattr(collector, "connect_primary_db", lambda timeout: FakeConn())

    class FakeConn:
        def execute(self, *args):
            return None

        def close(self):
            events.append("db_close")

    async def fake_collect(*args, **kwargs):
        return 0

    monkeypatch.setattr(collector, "collect_channel", fake_collect)
    asyncio.run(collector.run_collect([{"channel_id": "Valuefs1", "entity_hint": "@Valuefs1"}], fail_on_channel_error=True))
    assert "connect" in events
    assert "dialogs" in events
    assert "disconnect" in events
    assert "start" not in events


def test_private_channel_is_disabled_and_degrades_to_closed_ok(monkeypatch):
    class Client:
        async def get_entity(self, lookup):
            raise RuntimeError("The channel specified is private and you lack permission")

    class Conn:
        def __init__(self):
            self.statements = []

        def execute(self, *args):
            self.statements.append(args)
            return None

        def rollback(self):
            pass

        def commit(self):
            pass

    monkeypatch.setattr(collector, "_load_stock_name_candidates", lambda conn: [])
    conn = Conn()
    assert asyncio.run(
        collector.collect_channel(
            Client(), conn, "체리형부 채널 26.06.01~08.31",
            entity_hint="-1003907826971", flags={"collect_text": False, "collect_photo": False, "collect_pdf": True},
            raise_on_error=True,
        )
    ) == 0
    assert conn.statements[-1][0].startswith("UPDATE telegram_channels SET is_active=0")
    assert "closed_ok" in conn.statements[-1][1][0]
