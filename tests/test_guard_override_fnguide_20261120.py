import check_financial_integrity as cfi
import write_protection as wp


class _Cur:
    def __init__(self, row=None, names=None, rowcount=1):
        self._row, self.description, self.rowcount = row, [(n,) for n in (names or [])], rowcount

    def fetchone(self):
        return self._row

    def fetchall(self):
        return [self._row] if self._row else []


class _Conn:
    def __init__(self, source="dart_restated_q_frmtrm"):
        self.sql = []
        self.source = source

    def execute(self, sql, params=()):
        self.sql.append(sql)
        if sql.startswith("SELECT * FROM"):
            return _Cur((7, self.source, float("nan")), ["id", "data_source", "operating_cf_q"])
        return _Cur()


def _setup(monkeypatch, authorized):
    monkeypatch.setattr(wp, "_approved_cell_values", lambda *a, **k: {})
    monkeypatch.setattr(wp, "_approval_override_caller_allowed", lambda: True)
    monkeypatch.setattr(wp, "approval_ref_authorizes_cell", lambda *a, **k: authorized)


def test_correction_marker_blocks_without_approval(monkeypatch):
    _setup(monkeypatch, False)
    conn = _Conn()
    res = wp.safe_update(conn, "cash_flow_data", 7, {"operating_cf_q": 1}, approval_ref="x")
    assert res["reason"] == "correction_marker" and not res["updated"]
    assert not any(s.startswith("UPDATE") for s in conn.sql)


def test_correction_marker_overridden_by_exact_cell_approval(monkeypatch):
    _setup(monkeypatch, True)
    conn = _Conn()
    res = wp.safe_update(conn, "cash_flow_data", 7, {"operating_cf_q": 1}, approval_ref="x")
    assert res["reason"] != "correction_marker"
    assert any(s.startswith("UPDATE") for s in conn.sql)


def test_correction_marker_still_blocks_without_ref(monkeypatch):
    _setup(monkeypatch, True)
    res = wp.safe_update(_Conn(), "cash_flow_data", 7, {"operating_cf_q": 1})
    assert res["reason"] == "correction_marker"


def test_fnguide_fill_financial_fails_closed(monkeypatch):
    monkeypatch.setattr(cfi, "get_conn", lambda *a, **k: (_ for _ in ()).throw(AssertionError("DB must not be opened")))
    assert cfi.fnguide_fill_financial(["005930"], [(2026, 3)]) == 0
    assert cfi.fnguide_fill_financial(["005930"], [(2026, 3)], apply=True) == 0


def test_scheduler_disclosure_hook_does_not_call_writer():
    src = open("scheduler.py", encoding="utf-8").read()
    assert "fnguide_fill_financial(" not in src


def test_ordinary_cell_unauthorized_ref_fails_closed(monkeypatch):
    _setup(monkeypatch, False)
    conn = _Conn(source="dart")
    res = wp.safe_update(conn, "cash_flow_data", 7, {"operating_cf_q": 1}, approval_ref="wrong-ref")
    assert not res["updated"] and "operating_cf_q" in res["protected_fields"]
    assert not any(s.startswith("UPDATE") for s in conn.sql)


def test_ordinary_cell_without_ref_still_updates(monkeypatch):
    _setup(monkeypatch, False)
    conn = _Conn(source="dart")
    assert wp.safe_update(conn, "cash_flow_data", 7, {"operating_cf_q": 1})["updated"]


def test_authorized_zero_value_is_written(monkeypatch):
    _setup(monkeypatch, True)
    conn = _Conn(source="dart")
    res = wp.safe_update(conn, "cash_flow_data", 7, {"capex_q": 0.0}, approval_ref="x")
    assert res["updated"]


def test_unauthorized_zero_value_is_not_written(monkeypatch):
    _setup(monkeypatch, False)
    conn = _Conn(source="dart")
    assert not wp.safe_update(conn, "cash_flow_data", 7, {"capex_q": 0.0})["updated"]
