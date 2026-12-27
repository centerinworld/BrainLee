from __future__ import annotations

from unittest.mock import patch

import scheduler


class _Rows:
    def __init__(self, rows):
        self.rows = rows
        self.sql = []

    def execute(self, query):
        self.sql.append(query)
        if "stock_universe" in query:
            return self
        return self

    def fetchall(self):
        if self.sql and "stock_universe" in self.sql[-1]:
            return [("005930",), ("ABC123",), ("bad-code",)]
        return []

    def close(self):
        pass


def test_all_market_target_query_is_postgres_portable_and_filters_codes_in_python():
    conn = _Rows([])

    codes = scheduler.CollectionScheduler._get_all_market_codes(conn)

    assert codes == ["005930", "ABC123"]
    assert all("GLOB" not in query for query in conn.sql)


def test_empty_realtime_target_is_a_failure_during_collection():
    sched = scheduler.CollectionScheduler()
    fake_conn = _Rows([])

    with patch.object(scheduler, "connect_stock_db", return_value=fake_conn), \
         patch.object(scheduler.CollectionScheduler, "_get_all_market_codes", staticmethod(lambda conn: [])):
        try:
            sched._job_kiwoom_realtime()
        except RuntimeError as exc:
            assert "장중 대상 종목 없음" in str(exc)
        else:
            raise AssertionError("empty realtime target must fail the collection job")
