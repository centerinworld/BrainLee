import logging

from collectors.price_freshness import log_price_freshness


class _Result:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


class _Conn:
    def __init__(self, latest="2026-11-18", coverage=12, fail=False):
        self.latest = latest
        self.coverage = coverage
        self.fail = fail
        self.closed = False

    def execute(self, sql, params=()):
        if self.fail:
            raise RuntimeError("offline")
        if "MAX(date)" in sql:
            return _Result((self.latest,))
        return _Result((self.coverage,))

    def close(self):
        self.closed = True


def test_logs_fresh_snapshot(caplog):
    conn = _Conn()
    with caplog.at_level(logging.INFO):
        result = log_price_freshness("KIS", "2026-11-18", lambda: conn)
    assert result["coverage"] == 12
    assert result["stale"] is False
    assert "source=KIS" in caplog.text
    assert conn.closed


def test_logs_stale_snapshot_as_warning(caplog):
    with caplog.at_level(logging.WARNING):
        result = log_price_freshness("KRX", "2026-11-18", lambda: _Conn("2026-11-17", 0))
    assert result["stale"] is True
    assert "stale=True" in caplog.text


def test_never_raises_when_database_unavailable(caplog):
    with caplog.at_level(logging.WARNING):
        result = log_price_freshness("Naver", "2026-11-18", lambda: _Conn(fail=True))
    assert result["coverage"] == 0
    assert result["stale"] is True
    assert "last_success_date=None" in caplog.text
