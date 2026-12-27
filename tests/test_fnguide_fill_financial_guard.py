import check_financial_integrity as cfi

def test_raw_duplicate_is_skipped(monkeypatch):
    cfi._FX_CODES = {"008700"}
    monkeypatch.setattr(cfi.fin_norm, "raw", lambda *a, **k: 25987798)
    assert cfi._keep_fnguide_value("008700", 2022, 0, "revenue", 25987798) is None

def test_guard_error_keeps_collected_value(monkeypatch):
    cfi._FX_CODES = {"008700"}
    monkeypatch.setattr(cfi.fin_norm, "raw", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("raw unavailable")))
    assert cfi._keep_fnguide_value("008700", 2022, 0, "revenue", 123) == 123
