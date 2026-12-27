import ast
import sqlite3
from pathlib import Path


def _load_backup_helper(script="apply_restated_quarterly_20261010.py"):
    source = Path(__file__).parents[1] / "scripts/review" / script
    tree = ast.parse(source.read_text())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_backup_rows")
    ns = {}
    exec(compile(ast.Module([fn], []), str(source), "exec"), ns)
    return ns["_backup_rows"]


def test_backup_uses_intersection_when_source_has_newer_column():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE source (id INTEGER, old_value TEXT, newer_value TEXT)")
    conn.execute("CREATE TABLE backup (id INTEGER, old_value TEXT, run_id TEXT)")
    conn.execute("INSERT INTO source VALUES (1, 'old', 'new')")

    _load_backup_helper()(conn, "source", "backup", [1], "run-1")

    assert conn.execute("SELECT id, old_value, run_id FROM backup").fetchone() == (1, "old", "run-1")


def test_backlog_identity_backup_uses_intersection_when_source_has_newer_column():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE source (id INTEGER, old_value TEXT, newer_value TEXT)")
    conn.execute("CREATE TABLE backup (id INTEGER, old_value TEXT, run_id TEXT)")
    conn.execute("INSERT INTO source VALUES (1, 'old', 'new')")

    helper = _load_backup_helper("verify_backlog_identity_20261004.py")
    helper(conn, "source", "backup", "id=?", (1,), "run-2")

    assert conn.execute("SELECT id, old_value, run_id FROM backup").fetchone() == (1, "old", "run-2")
