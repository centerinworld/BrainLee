import types

import pytest

import scheduler
from collectors import dram_spot_collector


def test_memory_price_job_is_registered_as_a_writer_and_runs(monkeypatch):
    assert "메모리가격수집" in scheduler._DB_WRITE_JOBS
    assert hasattr(scheduler.CollectionScheduler, "_loop_memory_price")
    seen = {}

    def fake_collect_memory_prices():
        seen["called"] = True
        return 29

    monkeypatch.setattr(dram_spot_collector, "collect_memory_prices", fake_collect_memory_prices)
    scheduler.CollectionScheduler._job_memory_price(types.SimpleNamespace())
    assert seen["called"] is True


def test_memory_price_job_raises_when_collector_has_no_rows(monkeypatch):
    monkeypatch.setattr(dram_spot_collector, "collect_memory_prices", lambda: 0)
    with pytest.raises(RuntimeError):
        scheduler.CollectionScheduler._job_memory_price(types.SimpleNamespace())
