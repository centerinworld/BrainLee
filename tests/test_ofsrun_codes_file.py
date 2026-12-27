import importlib.util
import sqlite3


def _module():
    spec = importlib.util.spec_from_file_location(
        "collect_dart_financial_batch", "collect_dart_financial_batch.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_codes_file_restricts_visited_codes(tmp_path, monkeypatch):
    module = _module()
    visited = []
    monkeypatch.setattr(module, "_eligible_codes", lambda conn: ["000001", "000002", "000003"])
    monkeypatch.setattr(module, "_get_dart", lambda: object())
    monkeypatch.setattr(module, "collect_one", lambda dart, conn, code, *args: visited.append(code) or 0)
    codes = tmp_path / "codes.txt"
    codes.write_text("# selected\n000003\n000001\n")
    monkeypatch.setattr(module, "connect_primary_db", lambda timeout=60: sqlite3.connect(":memory:"))
    module.run(codes_file=str(codes))
    assert visited == ["000001", "000003"]


def test_default_without_codes_file_preserves_universe(monkeypatch):
    module = _module()
    visited = []
    monkeypatch.setattr(module, "_eligible_codes", lambda conn: ["000001", "000002"])
    monkeypatch.setattr(module, "_get_dart", lambda: object())
    monkeypatch.setattr(module, "collect_one", lambda dart, conn, code, *args: visited.append(code) or 0)
    monkeypatch.setattr(module, "connect_primary_db", lambda timeout=60: sqlite3.connect(":memory:"))
    module.run()
    assert visited == ["000001", "000002"]
