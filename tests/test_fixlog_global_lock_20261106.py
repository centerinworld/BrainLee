from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.review.fixlog_concurrency import acquire_global_write_lock, release_global_write_lock


class _Result:
    def __init__(self, value): self.value = value
    def fetchone(self): return (self.value,)


class _Conn:
    def __init__(self, locked): self.locked = locked; self.calls = []
    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        if "pg_try_advisory_lock" in sql: return _Result(self.locked)
        return _Result(True)


def test_global_lock_acquire_and_release():
    c = _Conn(True)
    acquire_global_write_lock(c)
    release_global_write_lock(c)
    assert any("pg_try_advisory_lock" in sql for sql, _ in c.calls)
    assert any("pg_advisory_unlock" in sql for sql, _ in c.calls)


def test_global_lock_fails_closed():
    c = _Conn(False)
    try:
        acquire_global_write_lock(c)
    except RuntimeError as e:
        assert "global advisory lock busy" in str(e)
    else:
        raise AssertionError("lock contention must abort")


def test_writers_use_shared_lock_and_atomic_batch_check():
    for name in (
        "scripts/review/apply_fixlog_backfill_20261106_v3.py",
        "scripts/review/apply_total_shares_v16_20261104.py",
        "scripts/review/apply_sessionC_da_revert_v6_20261104.py",
    ):
        text = (ROOT / name).read_text()
        assert "acquire_global_write_lock" in text
    text = (ROOT / "scripts/review/apply_fixlog_backfill_20261106_v3.py").read_text()
    assert 'conn.execute("BEGIN")' in text
    assert "scope = ANY" in text
