from write_protection import safe_update

class _Row:
    _mapping = {"id": 1, "data_source": "dart", "revenue": 1}

class _Result:
    def fetchone(self): return _Row()
    def fetchall(self): return []
    def keys(self): return ["id", "data_source", "revenue"]

class _Conn:
    __class__ = type("C", (), {"__module__": "sqlalchemy.fake"})
    def execute(self, *args, **kwargs): return _Result()

def test_cursor_result_uses_keys_and_mapping(monkeypatch):
    monkeypatch.setattr("write_protection._sa_text", lambda x: x)
    result = safe_update(_Conn(), "financial_data", 1, {"revenue": 2})
    assert result["updated"] is True
