import importlib.util
from pathlib import Path


SCRIPT = Path(__file__).parents[1] / "scripts/review/build_geo_revenue_xbrl_20261005.py"
SPEC = importlib.util.spec_from_file_location("build_geo_revenue", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_dry_run_skips_public_table_writes(monkeypatch, capsys):
    class ReadOnlyConnection:
        def execute(self, sql, params=None):
            assert "CREATE TABLE" not in sql
            assert "DELETE FROM" not in sql
            assert "SELECT stock_code" in sql

            class Result:
                def fetchall(self):
                    return []

            return Result()

        def close(self):
            pass

    monkeypatch.setattr(MODULE, "connect_primary_db", lambda **kwargs: ReadOnlyConnection())
    monkeypatch.setattr(MODULE.glob, "glob", lambda pattern: [])

    MODULE.main(["--dry-run"])

    assert "dry-run" in capsys.readouterr().out


def test_connection_is_closed_before_parsing(monkeypatch):
    events = []

    class Conn:
        def execute(self, sql, params=None):
            events.append("query")

            class Result:
                def fetchall(self):
                    return []

            return Result()

        def close(self):
            events.append("close")

    monkeypatch.setattr(MODULE, "connect_primary_db", lambda **kwargs: Conn())
    monkeypatch.setattr(MODULE.glob, "glob", lambda pattern: [])
    MODULE.main(["--dry-run"])
    assert events == ["query", "close"]


def test_write_connection_is_opened_only_after_parsing(monkeypatch):
    events = []

    class Conn:
        def __init__(self, name):
            self.name = name

        def execute(self, sql, params=None):
            events.append((self.name, "execute"))

            class Result:
                def fetchall(self):
                    return []

            return Result()

        def executemany(self, sql, rows):
            events.append((self.name, "executemany"))

        def commit(self):
            events.append((self.name, "commit"))

        def close(self):
            events.append((self.name, "close"))

    connections = iter((Conn("lookup"), Conn("write")))
    monkeypatch.setattr(MODULE, "connect_primary_db", lambda **kwargs: next(connections))
    monkeypatch.setattr(MODULE.glob, "glob", lambda pattern: [])
    MODULE.main([])
    assert [event[0] for event in events] == ["lookup", "lookup", "write", "write", "write", "write"]
