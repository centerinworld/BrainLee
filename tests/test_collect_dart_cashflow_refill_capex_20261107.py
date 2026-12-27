from collect_dart_cashflow_batch import _safe_refill_capex, _upsert_cashflow_row

class _Result:
    def __init__(self, row=None): self.row=row
    def fetchone(self): return self.row

class _Conn:
    def __init__(self, protected=False, value=None): self.protected=protected; self.value=value
    def execute(self, sql, params):
        if str(sql).startswith('SELECT id'): return _Result((7,))
        class R:
            def __getitem__(self, k): return None
            def __iter__(self): return iter(())
        return R()

class _UpsertConn:
    def __init__(self, existing=None, updated=False): self.existing=existing; self.updated=updated; self.inserts=0
    def execute(self, sql, params):
        if str(sql).startswith('SELECT id'): return _Result(self.existing)
        self.inserts += 1
        return _Result()

def test_refill_capex_protected_row_is_not_updated(monkeypatch):
    monkeypatch.setattr('collect_dart_cashflow_batch.safe_update', lambda *a, **k: {'updated':False,'protected':True})
    assert _safe_refill_capex(_Conn(), '000001', 2025, 3, 0, 10) == 0

def test_refill_capex_unprotected_null_row_is_filled(monkeypatch):
    monkeypatch.setattr('collect_dart_cashflow_batch.safe_update', lambda *a, **k: {'updated':True,'protected':False})
    assert _safe_refill_capex(_Conn(), '000001', 2025, 3, 0, 10) == 1

def test_existing_row_is_not_replaced_and_protected_row_is_not_updated(monkeypatch):
    conn=_UpsertConn(existing=(7,))
    monkeypatch.setattr('collect_dart_cashflow_batch.safe_update', lambda *a, **k: {'updated':False,'protected':True})
    assert _upsert_cashflow_row(conn,'000001',2025,3,0,{'capex':10},'dart') == 0
    assert conn.inserts == 0

def test_missing_row_is_inserted_once():
    conn=_UpsertConn(existing=None)
    assert _upsert_cashflow_row(conn,'000001',2025,3,0,{'capex':10},'dart') == 1
    assert conn.inserts == 1

def test_unprotected_existing_row_is_updated(monkeypatch):
    conn=_UpsertConn(existing=(7,))
    monkeypatch.setattr('collect_dart_cashflow_batch.safe_update', lambda *a, **k: {'updated':True,'protected':False})
    assert _upsert_cashflow_row(conn,'000001',2025,3,0,{'capex':10},'dart') == 1
    assert conn.inserts == 0
