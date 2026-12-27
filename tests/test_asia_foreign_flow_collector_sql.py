from pathlib import Path

import collectors.asia_foreign_flow_collector as collector


SOURCE = (Path(__file__).parents[1] / "collectors" / "asia_foreign_flow_collector.py").read_text()


def test_kr_foreign_flow_aggregates_stock_amounts_not_index_rows():
    assert "frn_net_buy_amt" in SOURCE
    assert "SUM(COALESCE(ph.frn_net_buy_amt, 0)) / 100.0" in SOURCE
    assert "SUM(COALESCE(frn_net_buy_amt, 0)) / 100.0" in SOURCE
    assert "^KS11" not in SOURCE
    assert "^KQ11" not in SOURCE
    assert "HAVING SUM(COALESCE(ph.frn_net_buy_amt, 0)) != 0" in SOURCE


class _FakeResult:
    def __init__(self, rows=()):
        self._rows = rows

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None


class _FakeConn:
    def __init__(self):
        self.rollback_calls = 0
        self.executed = []
        self._aggregate_attempts = 0

    def execute(self, sql, params=()):
        self.executed.append((sql, params))
        if "JOIN stock_universe" in sql:
            self._aggregate_attempts += 1
            raise RuntimeError("stock_universe unavailable")
        if "SUM(COALESCE(frn_net_buy_amt, 0)) / 100.0" in sql:
            return _FakeResult([("2026-11-19", 12.5)])
        return _FakeResult()

    def rollback(self):
        self.rollback_calls += 1

    def commit(self):
        pass

    def close(self):
        pass


def test_kr_foreign_flow_rolls_back_before_fallback_and_processes_rows(monkeypatch):
    conn = _FakeConn()
    fx_calls = []
    upsert_calls = []

    log_calls = []
    monkeypatch.setattr(collector, "connect_primary_db", lambda timeout=30: conn)
    monkeypatch.setattr(collector, "_log", lambda _c, *a: log_calls.append(a))
    monkeypatch.setattr(
        collector,
        "_fx_rate_near",
        lambda _conn, code, date: fx_calls.append((code, date)) or 1_250.0,
    )
    monkeypatch.setattr(
        collector,
        "_upsert",
        lambda _conn, code, date, value, prev: upsert_calls.append(
            (code, date, value, prev)
        ),
    )

    assert collector.collect_kr_foreign_flow() == 1
    assert conn.rollback_calls == 1
    assert conn._aggregate_attempts == 1
    assert any("FROM price_history" in sql and "JOIN stock_universe" not in sql for sql, _ in conn.executed)
    assert fx_calls == [("KR_USD_KRW", "2026-11-19")]
    assert upsert_calls == [("KR_FOREIGN_FLOW_USD", "2026-11-19", 1.0, None)]
    # 폴백(ETF 미제외)은 ok가 아니라 degraded로 기록되어야 한다.
    assert log_calls and log_calls[-1][0] == "kr_foreign_flow"
    assert log_calls[-1][1] == "degraded"
    assert "ETF 미제외" in log_calls[-1][3]


class _OkConn(_FakeConn):
    def execute(self, sql, params=()):
        self.executed.append((sql, params))
        if "JOIN stock_universe" in sql:
            return _FakeResult([("2026-11-19", 12.5)])
        return _FakeResult()


def test_kr_foreign_flow_primary_path_logs_ok(monkeypatch):
    conn = _OkConn()
    log_calls = []
    monkeypatch.setattr(collector, "connect_primary_db", lambda timeout=30: conn)
    monkeypatch.setattr(collector, "_log", lambda _c, *a: log_calls.append(a))
    monkeypatch.setattr(collector, "_fx_rate_near", lambda *_a: 1_250.0)
    monkeypatch.setattr(collector, "_upsert", lambda *_a: None)
    assert collector.collect_kr_foreign_flow() == 1
    assert conn.rollback_calls == 0
    assert log_calls[-1][1] == "ok"
