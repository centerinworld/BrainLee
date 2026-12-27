"""Offline connection-refresh tests for the daily post-network batches."""

from importlib import import_module


class _Conn:
    def __init__(self, events):
        self.events = events

    def commit(self):
        self.events.append("commit")

    def close(self):
        self.events.append("close")


class _Sync:
    @staticmethod
    def upsert_series(conn, key, rows):
        conn.events.append(("upsert", key, rows))
        return len(rows)


def test_dart_batch_opens_after_collection(monkeypatch):
    mod = import_module("scripts.ops.quant_indicators_cron")
    events = ["dart_collected"]

    def open_db():
        assert events == ["dart_collected"]
        events.append("open")
        return _Conn(events)

    monkeypatch.setattr(mod, "_open_db", open_db)
    counts = {}
    mod._upsert_fresh_batch(_Sync, {"epic:9:18": [{"value": 1}]}, counts)

    assert events == [
        "dart_collected",
        "open",
        ("upsert", "epic:9:18", [{"value": 1}]),
        "commit",
        "close",
    ]
    assert counts == {"epic:9:18": 1}


def test_paradise_batch_opens_after_collection(monkeypatch):
    mod = import_module("scripts.ops.quant_indicators_cron")
    events = ["paradise_collected"]

    def open_db():
        assert events == ["paradise_collected"]
        events.append("open")
        return _Conn(events)

    monkeypatch.setattr(mod, "_open_db", open_db)
    counts = {}
    mod._upsert_fresh_series(_Sync, "epic:9:24", [{"value": 2}], counts)

    assert events == [
        "paradise_collected",
        "open",
        ("upsert", "epic:9:24", [{"value": 2}]),
        "commit",
        "close",
    ]
    assert counts == {"epic:9:24": 1}


def test_daily_closes_original_connection_when_fresh_batch_raises(monkeypatch):
    mod = import_module("scripts.ops.quant_indicators_cron")
    events = []
    conn = _Conn(events)

    monkeypatch.setattr(mod, "_open_db", lambda: conn)

    def run_body(original_conn):
        assert original_conn is conn
        raise RuntimeError("fresh batch failed")

    monkeypatch.setattr(mod, "_run_daily_body", run_body)

    try:
        mod.run_daily()
    except RuntimeError as exc:
        assert str(exc) == "fresh batch failed"
    else:
        raise AssertionError("run_daily should propagate the fresh-batch failure")

    assert events == ["close"]


def test_daily_body_never_commits_original_connection_after_closing_it(monkeypatch):
    """11-20 19:35 회귀: global_macro 결과 유무와 관계없이 원 연결은 네트워크 수집 전에 commit+close 하고, 이후 commit 하지 않는다."""
    mod = import_module("scripts.ops.quant_indicators_cron")
    for macro in ({}, {"k": [{"v": 1}]}):
        events = []

        class Conn(_Conn):
            closed = False

            def commit(self):
                if self.closed:
                    raise AssertionError("commit after close on the same connection")
                events.append("commit")

            def close(self):
                self.closed = True
                events.append("close")

        class S:
            init_tables = staticmethod(lambda c: None)
            seed_catalog = staticmethod(lambda c: None)
            derive_market_breadth_from_price_history = staticmethod(lambda c: None)
            derive_52w_breadth_from_price_history = staticmethod(lambda c: None)
            collect_monthly_short_balance = staticmethod(lambda c: [])
            collect_bok_base_rate = staticmethod(lambda: [])
            collect_global_macro_quant_bridge = staticmethod(lambda c, m=macro: m)
            collect_dart_casino_monthly = staticmethod(lambda c: None)
            collect_paradise_segment_drop_from_ir_excel = staticmethod(lambda: [])
            upsert_series = staticmethod(lambda c, k, rows: len(rows or []))

        opened = []
        monkeypatch.setattr(mod, "_import_sync", lambda: S)
        monkeypatch.setattr(mod, "_open_db", lambda: (opened.append(1), Conn(events))[1])
        orig = Conn(events)
        mod._run_daily_body(orig)                       # 원 연결: commit 후 close, 그 뒤 commit 없음
        assert events[:2] == ["commit", "close"]
        assert events.count("close") >= 1 and len(opened) >= 1     # 카지노·파라다이스는 새 연결 사용


def test_casino_collector_ends_its_transaction_before_network_fetches(monkeypatch):
    from scripts.ops import sync_quant_major_indicators as S
    events = []

    class Cur:
        def fetchall(self):
            return [{"stock_code": "034230", "corp_name": "파라다이스", "rcept_no": "1", "rcept_dt": "20261101", "report_nm": "영업(잠정)실적(공정공시)"}]

    class Conn:
        def execute(self, sql, params=()):
            events.append("query")
            return Cur()

        def rollback(self):
            events.append("rollback")

    monkeypatch.setattr(S, "_fetch_dart_document_text", lambda rcept_no: (events.append("network"), "")[1])
    S.collect_dart_casino_monthly(Conn())
    assert events[:5] == ["query", "query", "query", "rollback", "network"]


def test_casino_collector_bounds_each_company_query(monkeypatch):
    """Daily DART freshness must not replay an unbounded disclosure history."""
    from scripts.ops import sync_quant_major_indicators as S

    calls = []

    class Cur:
        def fetchall(self):
            return []

    class Conn:
        def execute(self, sql, params=()):
            calls.append((sql, params))
            return Cur()

        def rollback(self):
            pass

    S.collect_dart_casino_monthly(Conn())

    assert len(calls) == 3
    assert all("LIMIT ?" in sql for sql, _ in calls)
    assert {params[0] for _, params in calls} == {"034230", "114090", "032350"}
    assert all(params[2] == S.DART_CASINO_MAX_DISCLOSURES_PER_COMPANY for _, params in calls)
