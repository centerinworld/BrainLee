"""Offline regression tests for the PostgreSQL snapshot backup lifecycle."""

import importlib.util
from pathlib import Path


SCRIPT = Path(__file__).parents[1] / "scripts" / "postgres_disaster_recovery.py"
SPEC = importlib.util.spec_from_file_location("postgres_disaster_recovery_testmod", SCRIPT)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class _Result:
    def __init__(self, value):
        self.value = value

    def fetchone(self):
        return (self.value,)


class _SnapshotConnection:
    def __init__(self):
        self.commands = []
        self.rollback_count = 0
        self.commit_count = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.commit_count += 1
        return False

    def execute(self, statement, params=None):
        self.commands.append(statement)
        if statement == "SELECT pg_export_snapshot()":
            return _Result("snapshot-1")
        return _Result(1)

    def rollback(self):
        self.rollback_count += 1


def test_backup_disables_idle_timeout_and_rolls_back_exported_snapshot(monkeypatch, tmp_path):
    connection = _SnapshotConnection()

    monkeypatch.setattr(mod.psycopg, "connect", lambda url: connection)
    monkeypatch.setattr(mod, "connection_info", lambda: ("backup_user", "stock_dashboard"))
    monkeypatch.setattr(mod, "source_metadata", lambda conn: {"core_counts": {}})
    monkeypatch.setattr(mod, "catalog_entry_count", lambda path: 7)
    monkeypatch.setattr(mod, "sha256_file", lambda path: "hash")
    monkeypatch.setattr(mod, "REPORT_DIR", tmp_path / "reports")

    def fake_postgres_command(tool, *args, stdout=None, **kwargs):
        if tool == "pg_dump":
            stdout.write(b"custom dump")
        return type("Completed", (), {"stdout": b""})()

    monkeypatch.setattr(mod, "postgres_command", fake_postgres_command)

    result = mod.backup(tmp_path / "backup.dump")

    assert result["backup_path"].endswith("backup.dump")
    assert "SET idle_in_transaction_session_timeout = 0" in connection.commands
    assert connection.rollback_count == 1
    assert connection.commit_count == 1  # context exit is now a harmless no-op commit


def test_backup_job_is_not_startup_recovery_whitelisted():
    scheduler_path = Path(__file__).parents[1] / "scheduler.py"
    source = scheduler_path.read_text()
    assert '"PostgreSQL주간백업"' not in source.split("_STARTUP_RECOVERY_WHITELIST =", 1)[1].split("}", 1)[0]
