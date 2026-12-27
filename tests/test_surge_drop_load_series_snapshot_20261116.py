from routes import surge_drop


class _FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return self._rows


class _FakeRawConnection:
    """Model db_compat's wrapper hiding the DBAPI transaction state."""

    def __init__(self, events):
        self.events = events
        self._dbapi_in_transaction = True
        self.dbapi_connection = self

    def in_transaction(self):
        return False

    def commit(self):
        self.events.append("commit")
        self._dbapi_in_transaction = False

    def rollback(self):
        self.events.append("rollback")
        self._dbapi_in_transaction = False


class _FakePostgresConnection(surge_drop.PostgresCompatConnection):
    def __init__(self, universe_rows, *, fail_on_price_query=False, active_transaction=False):
        self.events = []
        # PostgresCompatConnection's constructor has already executed setup
        # queries.  Those queries start a DBAPI transaction, while the outer
        # SQLAlchemy wrapper may report no active transaction.
        self.events.extend(["setup-readonly", "setup-timeout"])
        self._universe_rows = universe_rows
        self._price_queries = 0
        self._fail_on_price_query = fail_on_price_query
        self._connection = _FakeRawConnection(self.events)
        self._connection._dbapi_in_transaction = True

    def execute(self, sql, params=None):
        statement = " ".join(sql.split())
        if statement.startswith("BEGIN") and self._connection._dbapi_in_transaction:
            raise RuntimeError("psycopg.errors.ActiveSqlTransaction: SET TRANSACTION ISOLATION LEVEL must be called before any query")
        if statement.startswith("SET TRANSACTION"):
            if self._connection._dbapi_in_transaction:
                raise RuntimeError("psycopg.errors.ActiveSqlTransaction: SET TRANSACTION ISOLATION LEVEL must be called before any query")
            self.events.append("set-transaction")
            self._connection._dbapi_in_transaction = True
            return _FakeCursor([])
        if statement == "SHOW transaction_isolation":
            self.events.append("verify")
            return _FakeCursor([("repeatable read",)])
        if "SELECT DISTINCT ON (stock_code)" in sql:
            self.events.append("universe")
            return _FakeCursor(self._universe_rows)
        self._price_queries += 1
        self.events.append(f"price-{self._price_queries}")
        if self._fail_on_price_query:
            raise RuntimeError("offline price query failure")
        return _FakeCursor([])

    def commit(self):
        self._connection.commit()

    def rollback(self):
        self._connection.rollback()


def _universe_rows(count):
    return [
        (f"{index:06d}", f"Stock {index}", "KOSPI", 1000, "테스트")
        for index in range(count)
    ]


def test_load_series_keeps_universe_and_all_price_chunks_in_one_snapshot():
    conn = _FakePostgresConnection(_universe_rows(401), active_transaction=True)

    groups, quality = surge_drop._load_series(conn, "2026-01-01", "2026-02-01")

    assert groups == {}
    assert quality == {"usable_rows": 0, "usable_stocks": 0}
    assert conn.events == [
        "setup-readonly", "setup-timeout", "commit", "set-transaction", "verify",
        "universe", "price-1", "price-2", "price-3", "commit"
    ]
    assert conn._connection._dbapi_in_transaction is False


def test_load_series_rolls_back_snapshot_on_chunk_exception():
    conn = _FakePostgresConnection(
        _universe_rows(1), fail_on_price_query=True, active_transaction=True
    )

    try:
        surge_drop._load_series(conn, "2026-01-01", "2026-02-01")
    except RuntimeError as exc:
        assert str(exc) == "offline price query failure"
    else:
        raise AssertionError("expected the fake price query to fail")

    assert conn.events == [
        "setup-readonly", "setup-timeout", "commit", "set-transaction", "verify",
        "universe", "price-1", "rollback"
    ]
    assert conn._connection._dbapi_in_transaction is False
