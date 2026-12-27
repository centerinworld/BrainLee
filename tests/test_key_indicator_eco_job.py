import types

import pytest

import scheduler


def _self():
    return types.SimpleNamespace()


def test_eco_job_runs_fetch_only_script_with_ceo_venv(monkeypatch):
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"], seen["cwd"], seen["timeout"] = cmd, kw.get("cwd"), kw.get("timeout")
        return types.SimpleNamespace(returncode=0, stdout="수집 완료: 총 506건", stderr="")
    monkeypatch.setattr(scheduler.subprocess, "run", fake_run)
    scheduler.CollectionScheduler._job_key_indicator_eco(types.SimpleNamespace(KEY_INDICATOR_ROOT=scheduler.CollectionScheduler.KEY_INDICATOR_ROOT))
    assert seen["cmd"][0].endswith("backend/.venv/bin/python") and seen["cmd"][1].endswith("backend/eco_fetch_only.py")
    assert "eco_fetch_only" in seen["cmd"][1] and seen["timeout"] == 900


def test_eco_job_raises_on_failure_so_ledger_marks_failed(monkeypatch):
    monkeypatch.setattr(scheduler.subprocess, "run",
                        lambda *a, **k: types.SimpleNamespace(returncode=1, stdout="", stderr="boom"))
    with pytest.raises(RuntimeError):
        scheduler.CollectionScheduler._job_key_indicator_eco(types.SimpleNamespace(KEY_INDICATOR_ROOT="/x"))


def test_global_news_job_runs_fetch_only_script_with_ceo_venv(monkeypatch):
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"], seen["cwd"], seen["timeout"] = cmd, kw.get("cwd"), kw.get("timeout")
        return types.SimpleNamespace(returncode=0, stdout='{"inserted": 3, "successful_feeds": 4}', stderr="")

    monkeypatch.setattr(scheduler.subprocess, "run", fake_run)
    scheduler.CollectionScheduler._job_key_indicator_global_news(
        types.SimpleNamespace(KEY_INDICATOR_ROOT=scheduler.CollectionScheduler.KEY_INDICATOR_ROOT)
    )
    assert seen["cmd"][0].endswith("backend/.venv/bin/python")
    assert seen["cmd"][1].endswith("backend/ingest_global_only.py")
    assert seen["cwd"].endswith("ceo-briefing-platform/backend")
    assert seen["timeout"] == 900


def test_global_news_job_raises_on_failure_so_ledger_marks_failed(monkeypatch):
    monkeypatch.setattr(scheduler.subprocess, "run",
                        lambda *a, **k: types.SimpleNamespace(returncode=2, stdout="", stderr="no RSS feeds"))
    with pytest.raises(RuntimeError):
        scheduler.CollectionScheduler._job_key_indicator_global_news(types.SimpleNamespace(KEY_INDICATOR_ROOT="/x"))
