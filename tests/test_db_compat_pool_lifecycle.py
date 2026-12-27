"""Offline regressions for compat connections returned to SQLAlchemy's pool."""

from db_compat import PostgresCompatConnection


class _Raw:
    def __init__(self, *, rollback_error=None):
        self.rollback_error = rollback_error
        self.calls = []

    def rollback(self):
        self.calls.append("rollback")
        if self.rollback_error:
            raise self.rollback_error

    def invalidate(self):
        self.calls.append("invalidate")

    def close(self):
        self.calls.append("close")


def _connection(raw, *, readonly=False):
    conn = PostgresCompatConnection.__new__(PostgresCompatConnection)
    conn._connection = raw
    conn._readonly = readonly
    return conn


def test_close_rolls_back_before_returning_connection_to_pool():
    raw = _Raw()

    _connection(raw).close()

    assert raw.calls == ["rollback", "close"]


def test_close_invalidates_dead_connection_before_pool_return():
    raw = _Raw(rollback_error=RuntimeError("idle transaction was terminated"))

    _connection(raw).close()

    assert raw.calls == ["rollback", "invalidate", "close"]


def test_context_exit_closes_even_when_rollback_fails():
    raw = _Raw(rollback_error=RuntimeError("connection lost"))
    conn = _connection(raw)

    try:
        with conn:
            raise ValueError("request failed")
    except RuntimeError:
        pass

    assert raw.calls == ["rollback", "rollback", "invalidate", "close"]


class _Cur:
    def __init__(self, calls):
        self.calls = calls

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, *a):
        self.calls.append(("sql", sql))


class _RawRO(_Raw):
    def __init__(self):
        super().__init__()
        self.dbapi_connection = type("D", (), {"set_read_only": lambda self, v: None})()

    def cursor(self):
        return _Cur(self.calls)

    def commit(self):
        self.calls.append("commit")


def test_readonly_reset_is_committed_before_pool_return():
    raw = _RawRO()

    _connection(raw, readonly=True).close()

    i = raw.calls.index(("sql", "SET default_transaction_read_only = 'off'"))
    assert raw.calls[i + 1] == "commit"
    assert raw.calls[-1] == "close"
