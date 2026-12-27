import asyncio

from routes import hub


def _reset(monkeypatch, now):
    monkeypatch.setattr(hub, "_CACHE", {"at": 0.0, "data": None})
    monkeypatch.setattr(hub, "_LAST_SUCCESS", {})
    monkeypatch.setattr(hub.time, "time", lambda: now)
    monkeypatch.setattr(hub, "_PROBES", {"key": "key-url", "llm": "llm-url"})


def _run_status(monkeypatch, result):
    async def fake_probe(_client, url):
        return result[url]

    monkeypatch.setattr(hub, "_probe", fake_probe)
    return asyncio.run(hub.hub_status())


def test_hub_status_reports_normal_up(monkeypatch):
    _reset(monkeypatch, 100.0)
    data = _run_status(monkeypatch, {
        "key-url": {"up": True, "ms": 20},
        "llm-url": {"up": True, "ms": 30},
    })

    assert data["modules"]["key"]["up"] is True
    assert data["modules"]["llm"]["up"] is True
    assert "stale" not in data["modules"]["key"]


def test_hub_status_failure_within_grace_keeps_up_and_marks_stale(monkeypatch):
    _reset(monkeypatch, 100.0)
    _run_status(monkeypatch, {"key-url": {"up": True, "ms": 20}, "llm-url": {"up": True, "ms": 30}})
    monkeypatch.setattr(hub.time, "time", lambda: 219.0)
    data = _run_status(monkeypatch, {"key-url": {"up": False, "ms": None}, "llm-url": {"up": False, "ms": None}})

    assert data["modules"]["key"] == {"up": True, "ms": None, "stale": True}
    assert data["modules"]["llm"] == {"up": True, "ms": None, "stale": True}


def test_hub_status_failure_after_grace_goes_down(monkeypatch):
    _reset(monkeypatch, 100.0)
    _run_status(monkeypatch, {"key-url": {"up": True, "ms": 20}, "llm-url": {"up": True, "ms": 30}})
    monkeypatch.setattr(hub.time, "time", lambda: 221.0)
    data = _run_status(monkeypatch, {"key-url": {"up": False, "ms": None}, "llm-url": {"up": False, "ms": None}})

    assert data["modules"]["key"] == {"up": False, "ms": None}
    assert data["modules"]["llm"] == {"up": False, "ms": None}
