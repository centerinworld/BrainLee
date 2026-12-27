"""US 일별 동기화 rc=2(종목별 무결성 차단만)에서도 리밸런싱은 진행, 그 외 실패는 중단."""
import types
from datetime import date

import pytest

import scheduler


def _run(monkeypatch, rc):
    calls = []
    monkeypatch.setattr(scheduler, "is_trading_day", lambda d, m: True)
    monkeypatch.setattr(scheduler.subprocess, "run",
                        lambda *a, **k: types.SimpleNamespace(returncode=rc, stderr="boom", stdout=""))
    fake = types.SimpleNamespace(_job_us_virtual_rebalance=lambda d: calls.append(d))
    scheduler.CollectionScheduler._job_us_daily_quotes_and_factors(fake)
    return calls


@pytest.mark.parametrize("rc,expected", [(0, 1), (2, 1), (1, 0), (-9, 0)])
def test_rebalance_gate_by_returncode(monkeypatch, rc, expected):
    assert len(_run(monkeypatch, rc)) == expected
