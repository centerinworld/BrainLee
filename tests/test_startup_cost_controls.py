"""Offline contract tests for bounded, lazy backend startup work."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _source(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def test_main_warmups_are_delayed_staggered_and_memory_gated():
    source = _source("main.py")
    assert "_STARTUP_WARMUP_DELAY_SECONDS = 15" in source
    assert "_STARTUP_WARMUP_GAP_SECONDS = 3" in source
    assert "_startup_memory_guard()" in source
    assert "_tm.sleep(_STARTUP_WARMUP_GAP_SECONDS)" in source
    assert "remaining warmups deferred to lazy request paths" in source


def test_scheduler_precomputes_share_a_nonblocking_memory_safe_slot():
    source = _source("scheduler.py")
    assert "_PRECOMPUTE_SERIAL_LOCK = threading.Lock()" in source
    assert "acquire(blocking=False)" in source
    assert "def _precompute_memory_guard()" in source
    assert source.count("_run_serial_precompute(") >= 4  # helper + 3 callers
    assert "_run_serial_precompute(\"스크리너\"" in source
    assert "_run_serial_precompute(\"턴어라운드워치사전계산\"" in source
    assert "_run_serial_precompute(\"체리형부스크리너사전계산\"" in source


def test_postgres_pool_keeps_measured_size_and_recycles():
    # 20+20 is deliberate: one stock detail page fires ~28 concurrent API calls.
    source = _source("database.py")
    assert '"pool_size": 20' in source
    assert '"max_overflow": 20' in source
    assert '"pool_recycle": 1800' in source


def test_db_compat_uses_the_central_engine_pool():
    source = _source("db_compat.py")
    assert "engine.raw_connection()" in source
    assert "no second psycopg pool" in source
