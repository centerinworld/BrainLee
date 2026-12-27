import ast
import hashlib
import json
import os
import sqlite3
import subprocess
import uuid
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "ops"))
import check_price_vs_krx_daily as module
import importlib.util

_MIGRATION_PATH = ROOT / "scripts/migrations/create_price_close_krx_check_20261115.py"
_spec = importlib.util.spec_from_file_location("p3_migration", _MIGRATION_PATH)
migration = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(migration)


def load_head_module(tmp_path):
    head = subprocess.run(
        ["git", "show", "HEAD:scripts/ops/check_price_vs_krx_daily.py"],
        cwd=ROOT, check=True, capture_output=True,
    ).stdout
    assert hashlib.sha256(head).hexdigest() == (
        "53968d1f96221f840efa24c835db3240ea9c4ae16894a28457fd65dfa01506cd"
    )
    head_path = tmp_path / "check_price_vs_krx_daily_HEAD.py"
    head_path.write_bytes(head)
    spec = importlib.util.spec_from_file_location("check_price_vs_krx_daily_head", head_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def ledger_conn():
    c = sqlite3.connect(":memory:")
    c.executescript("""
    CREATE TABLE price_close_krx_check_runs (
      run_id TEXT PRIMARY KEY, check_date TEXT,
      compared_rows INTEGER, mismatch_count INTEGER, max_abs_diff REAL,
      status TEXT, source_status TEXT, code_version TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
      UNIQUE(check_date, code_version));
    CREATE TABLE price_close_krx_check_mismatches (
      run_id INTEGER, stock_code TEXT, mismatch_fields TEXT, pg_close REAL,
      krx_close REAL, abs_diff REAL, PRIMARY KEY(run_id, stock_code));
    """)
    return c


def test_record_run_is_insert_only_and_idempotent():
    c = ledger_conn()
    result = {"check_date": "2026-10-29", "compared_rows": 2, "mismatch_count": 1,
              "max_abs_diff": 3, "status": "mismatch", "source_status": "available"}
    detail = [{"stock_code": "005930", "mismatch_fields": "close", "old_close": 100, "official_close": 103}]
    before = c.execute("SELECT name,sql FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
    assert module.record_check_run(c, result, detail)["recorded"] is True
    assert module.record_check_run(c, result, detail)["idempotent"] is True
    assert c.execute("SELECT COUNT(*) FROM price_close_krx_check_runs").fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM price_close_krx_check_mismatches").fetchone()[0] == 1
    assert c.execute("SELECT name,sql FROM sqlite_master WHERE type='table' ORDER BY name").fetchall() == before


def test_source_missing_result_has_no_comparison():
    c = ledger_conn()
    result = {"check_date": "2026-11-02", "compared_rows": 0, "mismatch_count": 0,
              "max_abs_diff": 0, "status": "source_missing", "source_status": "missing"}
    out = module.record_check_run(c, result)
    assert out["recorded"] is True
    assert c.execute("SELECT status,source_status,compared_rows FROM price_close_krx_check_runs").fetchone() == ("source_missing", "missing", 0)


def test_missing_ledger_fails_safe_without_price_write():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE price_history(stock_code TEXT, date TEXT, close REAL)")
    c.execute("INSERT INTO price_history VALUES ('005930','2026-10-29',100)")
    c.commit()
    before = c.execute("SELECT * FROM price_history").fetchall()
    out = module.record_check_run(c, {"check_date": "2026-10-29", "compared_rows": 1,
        "mismatch_count": 0, "max_abs_diff": 0, "status": "ok"})
    assert out["safe_failure"] == "ledger_table_missing"
    assert c.execute("SELECT * FROM price_history").fetchall() == before


def test_record_path_has_no_price_repair_import_or_call():
    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    source = Path(module.__file__).read_text(encoding="utf-8")
    assert "import price_integrity" in source  # legacy --apply path remains separate
    record_fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "record_check_run")
    names = [n.id for n in ast.walk(record_fn) if isinstance(n, ast.Name)]
    assert "price_integrity" not in names
    assert "repair_provisional" not in names


def test_record_run_is_atomic_on_conflict_and_only_winner_writes_details():
    c = ledger_conn()
    result = {"check_date": "2026-11-03", "compared_rows": 1, "mismatch_count": 1,
              "max_abs_diff": 2, "status": "mismatch", "source_status": "available"}
    detail = [{"stock_code": "000001", "mismatch_fields": "close", "old_close": 1, "official_close": 3}]
    assert module.record_check_run(c, result, detail)["recorded"]
    assert module.record_check_run(c, result, detail)["idempotent"]
    assert c.execute("SELECT COUNT(*) FROM price_close_krx_check_runs").fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM price_close_krx_check_mismatches").fetchone()[0] == 1


def test_live_writes_fail_closed_without_env_and_ref(monkeypatch):
    monkeypatch.delenv(module.LIVE_APPROVAL_ENV, raising=False)
    with __import__('pytest').raises(PermissionError):
        module.require_live_approval("REF-1", "record-run")
    monkeypatch.setenv(module.LIVE_APPROVAL_ENV, "1")
    with __import__('pytest').raises(PermissionError):
        module.require_live_approval("", "record-run")


def test_record_cli_does_not_call_price_repair(monkeypatch):
    monkeypatch.setenv(module.LIVE_APPROVAL_ENV, "1")
    monkeypatch.setattr(module, "connect_primary_db", lambda **kw: ledger_conn())
    monkeypatch.setattr(module, "date", type("D", (), {"today": staticmethod(lambda: __import__('datetime').date(2026, 11, 3))}))
    monkeypatch.setattr(module, "_source_days", lambda conn, start, end: [("20261103", False)])
    monkeypatch.setattr(module, "record_check_run", lambda conn, result, detail: {"recorded": True})
    monkeypatch.setattr(module, "repair_provisional", lambda *a: (_ for _ in ()).throw(AssertionError("repair called")))
    monkeypatch.setattr(sys, "argv", ["check_price_vs_krx_daily.py", "--record-run", "--approval-ref", "TEST"])
    assert module.main() == 0


def test_record_cli_serializes_uuid_run_id_as_valid_json(monkeypatch, capsys):
    class Cursor:
        def fetchone(self):
            return (uuid.uuid4(),)

    class Conn:
        def execute(self, sql, params=()):
            return Cursor()

        def commit(self):
            pass

    monkeypatch.setenv(module.LIVE_APPROVAL_ENV, "1")
    monkeypatch.setattr(module, "connect_primary_db", lambda **kw: Conn())
    monkeypatch.setattr(module, "date", type("D", (), {"today": staticmethod(lambda: __import__('datetime').date(2026, 11, 3))}))
    monkeypatch.setattr(module, "_source_days", lambda conn, start, end: [("20261103", False)])
    monkeypatch.setattr(sys, "argv", ["check_price_vs_krx_daily.py", "--record-run", "--approval-ref", "TEST"])

    assert module.main() == 0
    payload = json.loads(capsys.readouterr().out.split("KRX 종가 대조 원장: ", 1)[1])
    assert payload["results"][0]["run_id"]


def test_default_and_no_repair_main_sequences_match_head(monkeypatch, tmp_path):
    head = load_head_module(tmp_path)

    class C:
        def __init__(self):
            self.calls = []
        def execute(self, sql, params=()):
            self.calls.append((sql.strip(), tuple(params)))
            class R:
                def fetchall(self):
                    if "SELECT DISTINCT bas_dt" in sql:
                        return [("20261114",)]
                    if "SELECT p.stock_code" in sql:
                        return [("005930", 100, 110, 90, 100, 1000, 100, 110, 90, 100, 1000)]
                    if "SELECT date, COUNT(*)" in sql:
                        return []
                    if "SELECT DISTINCT date FROM price_history" in sql:
                        return []
                    if "SELECT COUNT(*), SUM" in sql:
                        return [(0, 0)]
                    raise AssertionError(f"unexpected SQL: {sql}")
                def fetchone(self): return (0, 0)
                rowcount = 0
            return R()
        def commit(self): self.calls.append(("COMMIT", ()))

    import price_integrity
    monkeypatch.setattr(price_integrity, "ensure_schema", lambda conn: conn.calls.append(("ENSURE_SCHEMA", ())))

    def run(mod, argv):
        conn = C()
        monkeypatch.setattr(mod, "connect_primary_db", lambda **kw: (conn.calls.append(("CONNECT", tuple(sorted(kw.items())))) or conn))
        monkeypatch.setattr(sys, "argv", argv)
        mod.main()
        return conn.calls

    assert run(module, ["check_price_vs_krx_daily.py"]) == run(
        head, ["check_price_vs_krx_daily.py"]
    )
    assert run(module, ["check_price_vs_krx_daily.py", "--no-repair"]) == run(
        head, ["check_price_vs_krx_daily.py", "--no-repair"]
    )


def test_legacy_repair_call_sequence_matches_head(monkeypatch, tmp_path):
    head = load_head_module(tmp_path)

    class C:
        def __init__(self): self.calls = []
        def execute(self, sql, params=()):
            self.calls.append((sql.strip(), tuple(params)))
            class R:
                def fetchall(self):
                    return [('005930', 100, 110, 90, 100, 1000, 100, 110, 90, 103, 1100)]
                def fetchone(self): return (0, 0)
                rowcount = 1
            return R()
        def commit(self): self.calls.append(("COMMIT", ()))

    old, new = C(), C()
    head.repair_provisional(old, ["20261114"])
    module.repair_provisional(new, ["20261114"])
    assert new.calls == old.calls


def test_migration_is_fail_closed_and_uses_composite_idempotency_key(monkeypatch):
    monkeypatch.delenv(migration.LIVE_APPROVAL_ENV, raising=False)
    with __import__('pytest').raises(PermissionError):
        migration.require_live_approval("REF-1", "migration --apply")
    assert "UNIQUE (check_date, code_version)" in migration.DDL
    assert "BEFORE UPDATE OR DELETE" in migration.DDL
    assert "BEFORE TRUNCATE" in migration.DDL
    assert "run_id UUID" in migration.DDL


def test_backfill_default_and_shell_change_are_explicit():
    source = Path(module.__file__).read_text(encoding="utf-8")
    assert 'default="2026-10-29"' in source
    shell = (ROOT / "scripts/review/daily_numeric_recollect.sh").read_text(encoding="utf-8")
    assert "check_price_vs_krx_daily.py" in shell
