import threading
import pytest
pytest.importorskip("backtest_strategies.rank_accumulation", reason="missing tracked backtest strategy module")

from routes.trend import _lock_trend_buy_identity


class _Result:
    def __init__(self, row=None):
        self._row = row

    def fetchone(self):
        return self._row


class _FakePostgresConnection:
    """Minimal two-connection fake for the transaction-scoped lock contract."""

    def __init__(self, state, locks, barrier):
        self.state = state
        self.locks = locks
        self.barrier = barrier
        self.held = None

    def execute(self, sql, params=()):
        if "pg_advisory_xact_lock" in sql:
            key = int(params[0])
            self.barrier.wait()
            lock = self.locks.setdefault(key, threading.Lock())
            lock.acquire()
            self.held = lock
            return _Result()
        if "SELECT id FROM peak_holding" in sql:
            return _Result((1,) if self.state["active"] else None)
        if sql.startswith("INSERT INTO peak_holding"):
            assert not self.state["active"]
            self.state["active"] = True
            self.state["inserts"] += 1
            return _Result()
        raise AssertionError(f"unexpected SQL: {sql}")

    def commit(self):
        if self.held is not None:
            self.held.release()
            self.held = None


def test_two_buy_transactions_serialize_check_then_insert():
    state = {"active": False, "inserts": 0}
    locks = {}
    barrier = threading.Barrier(2)
    outcomes = []

    def worker():
        conn = _FakePostgresConnection(state, locks, barrier)
        _lock_trend_buy_identity(
            conn, strategy="peak_mirror", stock_code="005930", stock_name="삼성전자"
        )
        active = conn.execute(
            "SELECT id FROM peak_holding WHERE strategy=? AND is_active=1", ()
        ).fetchone()
        if active:
            outcomes.append("blocked")
        else:
            conn.execute("INSERT INTO peak_holding (strategy, stock_code) VALUES (?, ?)")
            outcomes.append("inserted")
        conn.commit()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(outcomes) == ["blocked", "inserted"]
    assert state["inserts"] == 1
