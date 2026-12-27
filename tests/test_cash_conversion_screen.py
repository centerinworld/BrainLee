from types import SimpleNamespace

import pytest

from routes import cash_conversion_signals as mod


class _Result:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return [None]


class _Conn:
    def __init__(self, rows=None):
        self.rows = rows or []
        self.sql = ""
        self.params = None

    def execute(self, sql, params=()):
        self.sql = sql
        self.params = params
        return _Result(self.rows)

    def close(self):
        pass


def _payload(**kwargs):
    base = {"rules": [{"field": "rolling4_free_cf", "op": "gt", "value": 0}], "join": "AND", "fs_div": "CFS", "limit": 2}
    base.update(kwargs)
    return mod.ScreenRequest(**base)


def test_or_condition_is_parenthesized_and_limit_has_truncation(monkeypatch):
    conn = _Conn([{"stock_code": "000001"}, {"stock_code": "000002"}, {"stock_code": "000003"}])
    monkeypatch.setattr(mod, "_db", lambda **kwargs: conn)
    monkeypatch.setattr(mod, "_ensure_table", lambda _: None)
    result = mod.screen_cash_conversion_signals(_payload(
        join="OR",
        rules=[
            {"field": "rolling4_free_cf", "op": "gt", "value": 0},
            {"field": "fcf_yoy_pct", "op": "gte", "value": 50},
        ],
    ))
    assert "WHERE rn=1 AND (" in conn.sql
    assert " OR " in conn.sql
    assert result["truncated"] is True
    assert len(result["signals"]) == 2


def test_text_numeric_mismatch_is_rejected(monkeypatch):
    conn = _Conn()
    monkeypatch.setattr(mod, "_db", lambda **kwargs: conn)
    monkeypatch.setattr(mod, "_ensure_table", lambda _: None)
    with pytest.raises(Exception, match="텍스트 지표"):
        mod.screen_cash_conversion_signals(_payload(rules=[{"field": "market", "op": "gte", "value": 0}]))


def test_all_keeps_latest_cfs_and_ofs_separately(monkeypatch):
    conn = _Conn([])
    monkeypatch.setattr(mod, "_db", lambda **kwargs: conn)
    monkeypatch.setattr(mod, "_ensure_table", lambda _: None)
    mod.screen_cash_conversion_signals(_payload(fs_div="ALL"))
    assert "PARTITION BY stock_code, fs_div" in conn.sql


def test_numeric_field_rejects_contains(monkeypatch):
    conn = _Conn()
    monkeypatch.setattr(mod, "_db", lambda **kwargs: conn)
    monkeypatch.setattr(mod, "_ensure_table", lambda _: None)
    with pytest.raises(Exception, match="숫자 지표"):
        mod.screen_cash_conversion_signals(_payload(rules=[{"field": "capex", "op": "contains", "value": "1"}]))
    assert conn.sql == ""


@pytest.mark.parametrize("value", [None, "", "   "])
def test_empty_value_is_rejected(monkeypatch, value):
    conn = _Conn()
    monkeypatch.setattr(mod, "_db", lambda **kwargs: conn)
    monkeypatch.setattr(mod, "_ensure_table", lambda _: None)
    with pytest.raises(Exception, match="비교값이 필요"):
        mod.screen_cash_conversion_signals(_payload(rules=[{"field": "capex", "op": "gte", "value": value}]))
    assert conn.sql == ""


def test_null_ops_do_not_require_value(monkeypatch):
    conn = _Conn([])
    monkeypatch.setattr(mod, "_db", lambda **kwargs: conn)
    monkeypatch.setattr(mod, "_ensure_table", lambda _: None)
    mod.screen_cash_conversion_signals(_payload(rules=[{"field": "capex", "op": "is_null"}]))
    assert "capex IS NULL" in conn.sql


def test_offset_is_passed_and_rn_is_stripped(monkeypatch):
    conn = _Conn([{"stock_code": "000001", "rn": 1}])
    monkeypatch.setattr(mod, "_db", lambda **kwargs: conn)
    monkeypatch.setattr(mod, "_ensure_table", lambda _: None)
    result = mod.screen_cash_conversion_signals(_payload(offset=300))
    assert "LIMIT ? OFFSET ?" in conn.sql
    assert conn.params[-2:] == [3, 300]
    assert result["offset"] == 300 and result["has_more"] is False
    assert "rn" not in result["signals"][0]


def test_revenue_mismatch_boolean_value_uses_numeric_storage(monkeypatch):
    conn = _Conn([])
    monkeypatch.setattr(mod, "_db", lambda **kwargs: conn)
    monkeypatch.setattr(mod, "_ensure_table", lambda _: None)
    mod.screen_cash_conversion_signals(_payload(rules=[{"field": "revenue_mismatch_suspect", "op": "eq", "value": 1}]))
    assert "revenue_mismatch_suspect = ?" in conn.sql
    assert conn.params[1] == 1.0


def test_public_screen_missing_table_is_read_only_and_unavailable(monkeypatch):
    class GuardedConn(_Conn):
        def execute(self, sql, params=()):
            self.sql = sql
            if sql.lstrip().upper().startswith(("CREATE", "ALTER", "INSERT", "UPDATE", "DELETE")):
                raise AssertionError(f"write/DDL on public screen: {sql}")
            raise RuntimeError("relation cash_conversion_signals does not exist")

    conn = GuardedConn()
    seen = {}
    def db(**kwargs):
        seen["readonly"] = kwargs["readonly"]
        return conn
    monkeypatch.setattr(mod, "_db", db)
    result = mod.screen_cash_conversion_signals(_payload())
    assert seen["readonly"] is True
    assert result["available"] is False
    assert result["signals"] == []
