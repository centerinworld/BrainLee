import sqlite3

# MIGFIX regression coverage remains scoped to the canonical migration contract.

from scripts.migrations.dilution_events_issue_identity_20261124 import apply, plan
from scripts.dilution_event_relation import ensure_current_view


def _db(rows):
    conn = sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE dilution_events (
        id INTEGER PRIMARY KEY, stock_code TEXT, event_type TEXT,
        disclosed_at TEXT, rcept_no TEXT, issue_amount REAL,
        conversion_price REAL, put_option_date TEXT, report_nm TEXT)""")
    conn.executemany("INSERT INTO dilution_events VALUES (?,?,?,?,?,?,?,?,?)", rows)
    return conn


def test_correction_keeps_latest_terms_and_one_current_issue():
    conn = _db([
        (1, "172670", "CB", "2026-10-29", "20261029000290", 12200000000, 15000, "2029-05-06", "전환사채권발행결정"),
        (2, "172670", "CB", "2026-11-03", "20261103000081", 12200000000, 15410, "2029-05-06", "[기재정정]전환사채권발행결정"),
    ])
    result = plan(conn)
    assert (1, 2, "correction_supersedes") in result["actions"]
    apply(conn, result)
    assert conn.execute("SELECT COUNT(*) FROM dilution_events_current").fetchone()[0] == 1
    assert conn.execute("SELECT conversion_price FROM dilution_events_current").fetchone()[0] == 15410


def test_exact_duplicate_collapses_but_same_day_different_issue_stays_two():
    conn = _db([
        (1, "043100", "CB", "2026-10-01", "a", 100, 10, None, "발행결정"),
        (2, "043100", "CB", "2026-10-01", "b", 100, 10, None, "발행결정"),
        (3, "043100", "CB", "2026-10-01", "c", 200, 20, None, "발행결정"),
    ])
    result = plan(conn)
    assert result["superseded_rows"] == 1
    apply(conn, result)
    assert conn.execute("SELECT COUNT(*) FROM dilution_events_current").fetchone()[0] == 2


class _PostgresDDLProbe:
    def __init__(self):
        self.sql = []

    def execute(self, sql, params=()):
        self.sql.append(sql)
        if sql.startswith("PRAGMA"):
            raise RuntimeError("postgres has no PRAGMA")
        if "information_schema.columns" in sql:
            return self
        return self

    def fetchall(self):
        return [("is_current",)]


def test_postgres_view_helper_emits_replace_view_and_falls_back_before_migration():
    probe = _PostgresDDLProbe()
    assert ensure_current_view(probe) == "dilution_events_current"
    assert any(sql == (
        "CREATE OR REPLACE VIEW dilution_events_current AS "
        "SELECT * FROM dilution_events WHERE is_current = 1"
    ) for sql in probe.sql)

    old = sqlite3.connect(":memory:")
    old.execute("CREATE TABLE dilution_events (id INTEGER)")
    assert ensure_current_view(old) == "dilution_events_current"
    assert old.execute("SELECT COUNT(*) FROM dilution_events_current").fetchone()[0] == 0


def test_first_bootstrap_view_filters_rows_after_schema_addition():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE dilution_events (id INTEGER PRIMARY KEY, value TEXT)")
    conn.executemany("INSERT INTO dilution_events VALUES (?, ?)", [(1, "current"), (2, "old")])
    assert ensure_current_view(conn) == "dilution_events_current"
    conn.execute("UPDATE dilution_events SET is_current = 0 WHERE id = 2")
    assert conn.execute("SELECT id FROM dilution_events_current ORDER BY id").fetchall() == [(1,)]

def test_steady_state_view_helper_emits_no_ddl():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE dilution_events (id INTEGER, is_current INTEGER NOT NULL DEFAULT 1, superseded_by TEXT, supersede_reason TEXT)")
    conn.execute("CREATE VIEW dilution_events_current AS SELECT * FROM dilution_events WHERE is_current = 1")
    sql = []
    conn.set_trace_callback(sql.append)
    assert ensure_current_view(conn) == "dilution_events_current"
    assert not any("ALTER TABLE" in item or "CREATE " in item for item in sql)


def test_failed_postgres_ddl_rolls_back_and_connection_remains_usable():
    class Broken:
        def __init__(self):
            self.rollbacks = 0
            self.failed = False

        def execute(self, sql, params=()):
            if "PRAGMA" in sql:
                raise RuntimeError("postgres")
            if "information_schema.columns" in sql:
                return _Rows([])
            if "ALTER TABLE" in sql and not self.failed:
                self.failed = True
                raise RuntimeError("locked")
            if "information_schema.views" in sql:
                return _Rows([])
            raise AssertionError(sql)

        def rollback(self):
            self.rollbacks += 1

    class _Rows:
        def __init__(self, rows): self.rows = rows
        def fetchall(self): return self.rows
        def fetchone(self): return self.rows[0] if self.rows else None
    broken = Broken()
    assert ensure_current_view(broken) == "dilution_events"
    assert broken.rollbacks >= 1
