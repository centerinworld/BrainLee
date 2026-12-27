from data_write_gate import canonical_write_enabled

def test_canonical_write_defaults_off(monkeypatch):
    monkeypatch.delenv("CANONICAL_WRITE", raising=False)
    assert canonical_write_enabled() is False

def test_canonical_write_opt_in(monkeypatch):
    monkeypatch.setenv("CANONICAL_WRITE", "1")
    assert canonical_write_enabled() is True
