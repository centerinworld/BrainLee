import importlib.util
from pathlib import Path

import pytest


PATH = Path(__file__).parents[1] / "scripts/ops/migrate_price_history_write_ledger_20261118.py"
spec = importlib.util.spec_from_file_location("price_history_ledger_migration", PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class Result:
    def __init__(self, rows):
        self.rows = rows

    def fetchone(self):
        return self.rows[0]

    def fetchall(self):
        return self.rows


class FakeConn:
    def __init__(self, mismatch=False):
        self.calls = []
        self.committed = self.rolled_back = self.closed = False
        self.mismatch = mismatch

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        if "to_regclass" in sql:
            return Result([(None if self.mismatch else mod.TABLE,)])
        if "information_schema.columns" in sql:
            return Result([tuple(x) for x in mod.EXPECTED_COLUMNS] if not self.mismatch else [])
        if "FROM pg_trigger" in sql:
            return Result([(x,) for x in mod.EXPECTED_TRIGGERS] if not self.mismatch else [])
        return Result([])

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


def test_dry_run_prints_ddl_and_does_not_connect(capsys, monkeypatch):
    monkeypatch.setattr(mod, "connect_primary_db", lambda: pytest.fail("DB access"), raising=False)
    assert mod.main([]) == 0
    out = capsys.readouterr().out
    assert "dry-run" in out and "CREATE TABLE IF NOT EXISTS" in out
    assert "not_checked" in out


def test_apply_requires_approval_ref():
    with pytest.raises(SystemExit, match="approval-ref"):
        mod.main(["--apply"])


def test_apply_reads_back_before_commit_and_closes(monkeypatch):
    conn = FakeConn()
    monkeypatch.setattr("db_compat.connect_primary_db", lambda: conn)
    assert mod.main(["--apply", "--approval-ref", "CHG-123"]) == 0
    assert conn.committed and not conn.rolled_back and conn.closed
    assert conn.calls.index(next(x for x in conn.calls if x[0] == "BEGIN")) < conn.calls.index(next(x for x in conn.calls if "to_regclass" in x[0]))


def test_readback_mismatch_rolls_back_before_commit(monkeypatch):
    conn = FakeConn(mismatch=True)
    monkeypatch.setattr("db_compat.connect_primary_db", lambda: conn)
    with pytest.raises(RuntimeError, match="readback mismatch"):
        mod.main(["--apply", "--approval-ref", "CHG-123"])
    assert conn.rolled_back and not conn.committed and conn.closed


def test_ddl_has_three_original_append_only_triggers():
    assert "BEFORE UPDATE" in mod.DDL
    assert "BEFORE DELETE" in mod.DDL
    assert "BEFORE TRUNCATE" in mod.DDL
    assert mod.DDL.count("CREATE TRIGGER") == 3
