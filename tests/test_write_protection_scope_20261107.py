from write_protection import _scope_row_id, safe_update

def test_apply_cell_fixes_scope_protects_same_table():
    assert _scope_row_id("cash_flow_data", "cash_flow_data/42/capex") == 42

def test_legacy_id_scope_still_protects():
    assert _scope_row_id("cash_flow_data", "repair id=42") == 42

def test_other_table_scope_does_not_protect():
    assert _scope_row_id("financial_data", "cash_flow_data/42/capex") is None

def test_log_free_row_is_still_updated(monkeypatch):
    class Row:
        _mapping={"id":42,"data_source":"dart","revenue":1}
    class Result:
        def __init__(self, row=None, scopes=()): self.row=row; self.scopes=list(scopes)
        def fetchone(self): return self.row
        def fetchall(self): return [(x,) for x in self.scopes]
        def keys(self): return ["id","data_source","revenue"]
    class Conn:
        __class__=type("C",(),{"__module__":"sqlalchemy.fake"})
        def execute(self, sql, params=None):
            s=str(sql)
            if "data_fix_log" in s: return Result(scopes=[])
            return Result(Row())
    monkeypatch.setattr("write_protection._sa_text",lambda x:x)
    monkeypatch.setattr("write_protection._LOG_CACHE",{})
    assert safe_update(Conn(),"financial_data",42,{"revenue":2})["updated"] is True
