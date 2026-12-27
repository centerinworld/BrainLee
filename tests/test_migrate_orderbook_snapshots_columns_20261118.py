from scripts.ops.migrate_orderbook_snapshots_columns_20261118 import (
    collector_insert_columns,
    migrate,
)


def test_reads_authoritative_collector_insert_columns():
    columns = collector_insert_columns()
    assert columns[-3:] == ["raw_sha256", "fingerprint", "run_id"]
    assert "universe_run_id" in columns
    assert len(columns) == 24


class FakeConn:
    def __init__(self, present):
        self.present = set(present)
        self.run_present = set()
        self.tables = set()
        self.indexes = set()
        self.executed = []
        self.events = []
        self.commits = 0
        self.rollbacks = 0

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        if sql.startswith("SELECT column_name"):
            self.events.append("readback")
            table = params[0] if params else "orderbook_snapshots"
            values = self.run_present if table == "orderbook_collection_runs" else self.present
            rows = [(name,) for name in values]
            return type("Result", (), {"fetchall": lambda _self: rows})()
        if sql.startswith("SELECT 1 FROM information_schema.tables"):
            return type("Result", (), {"fetchone": lambda _self: (1,) if params[0] in self.tables else None})()
        if sql.startswith("SELECT indexdef FROM pg_indexes"):
            table = params[0]
            rows = [(f"CREATE UNIQUE INDEX ON {table} ({idx})",) for t, idx in self.indexes if t == table]
            return type("Result", (), {"fetchall": lambda _self: rows})()
        if sql.startswith("CREATE TABLE"):
            self.tables.add("orderbook_collection_runs")
            self.run_present.update({"run_id", "target_date", "universe_run_id", "universe_asof", "universe_count",
                                     "complete_count", "incomplete_count", "retryable_failure_count", "permanent_failure_count"})
        if sql.startswith("CREATE UNIQUE INDEX"):
            if "orderbook_snapshots" in sql:
                self.indexes.add(("orderbook_snapshots", "stock_code, observed_at_bucket, source, schema_version"))
            else:
                self.indexes.add(("orderbook_collection_runs", "run_id"))

    def commit(self):
        self.events.append("commit")
        self.commits += 1

    def rollback(self):
        self.events.append("rollback")
        self.rollbacks += 1


def test_dry_run_reports_missing_without_db_write():
    conn = FakeConn(["stock_code"])
    result = migrate(conn)
    assert result["dry_run"] is True
    assert len(result["missing_columns"]) == 23
    assert result["run_table"]["exists"] is False
    assert result["snapshot_unique_index_exists"] is False
    assert conn.commits == 0
    assert not any(sql.startswith("ALTER TABLE") for sql, _ in conn.executed)


def test_dry_run_reports_existing_incomplete_run_table_and_indexes():
    conn = FakeConn(["stock_code"])
    conn.tables.add("orderbook_collection_runs")
    conn.run_present.update({"run_id", "target_date"})
    result = migrate(conn)
    assert result["run_table"]["exists"] is True
    assert "universe_run_id" in result["run_table"]["missing_columns"]
    assert result["run_table"]["unique_run_id_index_exists"] is False
    assert any('ALTER TABLE orderbook_collection_runs ADD COLUMN IF NOT EXISTS "universe_run_id"' in sql
               for sql in result["statements"])
    assert any('CREATE UNIQUE INDEX IF NOT EXISTS uq_orderbook_collection_runs_run_id' in sql
               for sql in result["statements"])
    assert not any(sql.startswith(("ALTER TABLE", "CREATE TABLE", "CREATE UNIQUE INDEX"))
                   for sql, _ in conn.executed)


def test_apply_is_one_transaction_and_reads_back():
    conn = FakeConn(["stock_code"])
    original = conn.execute

    def execute(sql, params=None):
        result = original(sql, params)
        if sql.startswith("ALTER TABLE"):
            target = conn.present if "orderbook_snapshots" in sql else conn.run_present
            target.add(sql.split('"')[1])
        return result

    conn.execute = execute
    result = migrate(conn, approval_ref="ticket-20261118")
    assert result["applied"] is True
    assert conn.commits == 1
    assert conn.rollbacks == 0
    assert len([sql for sql, _ in conn.executed if sql.startswith("ALTER TABLE")]) == 23
    assert conn.events[-2:] == ["readback", "commit"]


def test_apply_rolls_back_when_readback_finds_missing_columns():
    conn = FakeConn(["stock_code"])

    def execute(sql, params=None):
        result = FakeConn.execute(conn, sql, params)
        if sql.startswith("ALTER TABLE") and '"raw_json"' not in sql:
            target = conn.present if "orderbook_snapshots" in sql else conn.run_present
            target.add(sql.split('"')[1])
        return result

    conn.execute = execute
    try:
        migrate(conn, approval_ref="ticket-20261118")
    except RuntimeError as exc:
        assert "readback found missing columns" in str(exc)
    else:
        raise AssertionError("migrate should fail when readback finds missing columns")
    assert conn.commits == 0
    assert conn.rollbacks == 1
    assert conn.events[-2:] == ["readback", "rollback"]

