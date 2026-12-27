import importlib.util, sys
from pathlib import Path


def _load():
    p = Path(__file__).resolve().parents[1] / "scripts" / "refresh_dart_disclosures_recent.py"
    spec = importlib.util.spec_from_file_location("refresh_dart_disclosures_recent", p)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


class _Resp:
    def __init__(self, data): self._d = data
    def raise_for_status(self): pass
    def json(self): return self._d


def test_status_013_is_empty_result(monkeypatch):
    m = _load()
    monkeypatch.setattr(m.requests, "get", lambda *a, **k: _Resp({"status": "013", "message": "조회된 데이타가 없습니다."}))
    data, idx = m.request_page(["k1", "k2"], {"bgn_de": "20261121"}, 0)
    assert data["list"] == [] and data["total_count"] == 0 and idx == 0


def test_other_error_still_raises(monkeypatch):
    m = _load()
    monkeypatch.setattr(m.requests, "get", lambda *a, **k: _Resp({"status": "100", "message": "bad key"}))
    try:
        m.request_page(["k1"], {}, 0)
    except RuntimeError as e:
        assert "100" in str(e)
    else:
        raise AssertionError("expected RuntimeError")


def test_upsert_rows_keeps_six_character_alphanumeric_stock_codes():
    m = _load()
    import sqlite3

    conn = sqlite3.connect(":memory:")
    conn.executescript(m.DDL)
    inserted = m.upsert_rows(conn, [{
        "stock_code": "0010V0", "rcept_no": "20261113000123",
        "rcept_dt": "20261113", "report_nm": "분기보고서 (2026.09)",
    }])
    assert inserted == 1
    assert conn.execute("SELECT stock_code FROM dart_disclosures").fetchone()[0] == "0010V0"
    conn.close()
