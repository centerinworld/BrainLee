import asyncio
import importlib.util
from pathlib import Path

import pytest


MODULE_PATH = Path(__file__).parents[1] / "scripts/ops/collect_cherry_latest_channel.py"
SPEC = importlib.util.spec_from_file_location("cherry_latest_channel", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def test_locked_error_predicate_is_narrow():
    assert MODULE._is_database_locked_error(RuntimeError("database is locked"))
    assert not MODULE._is_database_locked_error(RuntimeError("network timeout"))
    assert not MODULE._is_database_locked_error(RuntimeError("database is corrupted"))


def test_locked_error_retries_with_bounded_delays():
    calls = []
    sleeps = []

    async def operation():
        calls.append(len(calls))
        if len(calls) < 3:
            raise RuntimeError("sqlite3.OperationalError: database is locked")
        return "ok"

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    assert asyncio.run(
        MODULE._run_with_locked_retry(operation, sleep=fake_sleep, attempts=3, delay_seconds=60)
    ) == "ok"
    assert len(calls) == 3
    assert sleeps == [60, 60]


def test_non_locked_error_is_not_retried():
    calls = []

    async def operation():
        calls.append(1)
        raise RuntimeError("network timeout")

    with pytest.raises(RuntimeError, match="network timeout"):
        asyncio.run(MODULE._run_with_locked_retry(operation, sleep=lambda _: asyncio.sleep(0)))
    assert len(calls) == 1


def test_locked_error_is_raised_after_attempt_bound():
    calls = []

    async def operation():
        calls.append(1)
        raise RuntimeError("database is locked")

    with pytest.raises(RuntimeError, match="database is locked"):
        asyncio.run(MODULE._run_with_locked_retry(operation, sleep=lambda _: asyncio.sleep(0), attempts=3))
    assert len(calls) == 3


def test_scheduler_runs_cherry_after_observed_collector_window():
    source = (Path(__file__).parents[1] / "scheduler.py").read_text()
    assert "self._wait_until(9, 10, skip_weekend=False)" in source
