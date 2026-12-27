import types

import scheduler


class _Conn:
    def __init__(self, existing=None):
        self.existing = existing
        self.writes = []
        self.commits = 0

    def execute(self, sql, params=()):
        if sql.startswith("SELECT id FROM price_history"):
            return _Row(self.existing)
        self.writes.append((sql, params))
        return _Row(1)

    def commit(self):
        self.commits += 1

    def close(self):
        pass


class _Row:
    def __init__(self, value):
        self.value = value

    def fetchone(self):
        return (self.value,) if self.value is not None else None


def _setup(monkeypatch, conn, allowed=True, protected=False):
    monkeypatch.setattr(scheduler, "connect_stock_db", lambda timeout=30: conn)
    monkeypatch.setattr(scheduler, "date", types.SimpleNamespace(today=lambda: __import__("datetime").date(2026, 11, 18)))
    monkeypatch.setitem(__import__("sys").modules, "kis_client", types.SimpleNamespace(
        KISClient=lambda: types.SimpleNamespace(get_index_price=lambda code: {"value": 100, "volume": 3})
    ))
    monkeypatch.setitem(__import__("sys").modules, "price_integrity", types.SimpleNamespace(
        ensure_schema=lambda c: None, gate_price_batch=lambda *a, **k: allowed
    ))
    monkeypatch.setitem(__import__("sys").modules, "write_protection", types.SimpleNamespace(
        safe_update=lambda *a, **k: {"updated": not protected, "protected": protected}
    ))


def test_core_indices_gate_refusal_has_no_write(monkeypatch):
    conn = _Conn()
    _setup(monkeypatch, conn, allowed=False)
    assert scheduler.CollectionScheduler._collect_kis_core_indices(object()) == 0
    assert conn.writes == []


def test_core_indices_allowed_inserts(monkeypatch):
    conn = _Conn()
    _setup(monkeypatch, conn)
    assert scheduler.CollectionScheduler._collect_kis_core_indices(object()) == 4
    assert len(conn.writes) == 4
    assert conn.commits == 1


def test_core_indices_protected_existing_row_is_not_written(monkeypatch):
    conn = _Conn(existing=7)
    _setup(monkeypatch, conn, protected=True)
    assert scheduler.CollectionScheduler._collect_kis_core_indices(object()) == 4
    assert conn.writes == []
