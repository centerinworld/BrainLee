from scripts.migrations.dilution_events_issue_identity_20261124 import apply
from pathlib import Path


class _Rows:
    def __init__(self, rows=()):
        self.rows = list(rows)

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class _PG:
    def __init__(self):
        self.sql = []

    def execute(self, sql, params=()):
        self.sql.append((sql, params))
        if sql.startswith("PRAGMA"):
            raise RuntimeError("postgres")
        if "information_schema.columns" in sql:
            return _Rows([("id",), ("is_current",), ("original_rcept_no",), ("superseded_by",), ("supersede_reason",)])
        if "information_schema.views" in sql:
            return _Rows([])
        return _Rows()

    def rollback(self):
        pass


def test_apply_uses_postgres_fix_log_and_no_internal_commit():
    conn = _PG()
    apply(conn, {"actions": []})
    sql = [item[0] for item in conn.sql]
    assert any("CREATE TABLE IF NOT EXISTS dilution_events_backup_dilview4_20261128" in item for item in sql)
    log = next(item for item in conn.sql if "INSERT INTO data_fix_log" in item[0])
    assert "fixed_at, table_name, scope, row_count, fix_rule, source, run_id" in log[0]
    assert log[1][0] == "dilution_events"
    assert not any("fix_name" in item for item in sql)


def test_bundle_pins_runtime_python_for_both_modes():
    bundle = (Path(__file__).parents[1] / "bundle_dilview.sh").read_text()
    assert 'PYTHON=/Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python' in bundle
    assert 'exec "$PYTHON"' in bundle
