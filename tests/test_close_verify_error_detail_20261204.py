import subprocess

import pytest

import scheduler


def test_close_verify_failure_keeps_stderr(monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "RuntimeError: token timeout"))
    with pytest.raises(RuntimeError, match="token timeout"):
        scheduler.CollectionScheduler._job_close_verify(object())
