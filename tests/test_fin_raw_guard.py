import fin_norm


def test_raw_guard_off_preserves_value(monkeypatch):
    monkeypatch.setenv("FIN_RAW_GUARD", "0")
    monkeypatch.setattr(fin_norm, "dart_key_for_fiscal", lambda *args: (2026, 2))
    monkeypatch.setattr(fin_norm, "_extract", lambda *args: {"total_liabilities": 123.0})
    monkeypatch.setattr(fin_norm, "raw_anomaly", lambda *args: {"code": "RAW_SCALE_SUSPECT"})
    assert fin_norm.raw("000000", 2026, 2, "OFS", "total_liabilities") == 123.0


def test_raw_guard_on_returns_none_for_suspect(monkeypatch):
    monkeypatch.setenv("FIN_RAW_GUARD", "1")
    monkeypatch.setattr(fin_norm, "dart_key_for_fiscal", lambda *args: (2026, 2))
    monkeypatch.setattr(fin_norm, "_extract", lambda *args: {"total_liabilities": 123.0})
    monkeypatch.setattr(fin_norm, "raw_anomaly", lambda *args: {"code": "RAW_SCALE_SUSPECT"})
    assert fin_norm.raw("000000", 2026, 2, "OFS", "total_liabilities") is None


def test_raw_guard_default_is_on(monkeypatch):
    monkeypatch.delenv("FIN_RAW_GUARD", raising=False)
    assert fin_norm.raw_guard_enabled() is True
