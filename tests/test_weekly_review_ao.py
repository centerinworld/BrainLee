import sqlite3
import types

import scheduler
from routes import cherry_screener


def test_screener_falls_back_when_current_dilution_view_is_missing():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE dilution_events (stock_code TEXT, disclosed_at TEXT)")
    assert cherry_screener._dilution_relation(conn) == "dilution_events"


def test_sector_taxonomy_scheduler_never_calls_stockeasy_valuation_api(monkeypatch):
    seen = {}

    def fake_run(cmd, **kwargs):
        seen["cmd"] = cmd
        return types.SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(scheduler.subprocess, "run", fake_run)
    scheduler.CollectionScheduler._job_sector_taxonomy(types.SimpleNamespace())
    assert seen["cmd"][-1] == "--skip-stockeasy"


def test_cherry_latest_private_channel_is_recorded_as_closed_ok(monkeypatch):
    monkeypatch.setattr(
        scheduler.subprocess,
        "run",
        lambda *args, **kwargs: types.SimpleNamespace(
            returncode=0,
            stdout="",
            stderr="[channel] closed_ok: Telegram channel unavailable (private/banned); disabled",
        ),
    )
    outcome = scheduler.CollectionScheduler._job_cherry_latest_channel(types.SimpleNamespace())
    assert outcome.status == "closed_ok"
    assert "private/banned" in outcome.details["diagnostic"]
