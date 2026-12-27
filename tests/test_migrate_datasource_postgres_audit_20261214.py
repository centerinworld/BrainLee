from __future__ import annotations

import migrate_datasource as migrate


class PgAuditFake:
    paramstyle = "pyformat"

    def __init__(self):
        self.calls = []
        self.in_transaction = False

    def execute(self, sql, params=()):
        self.calls.append((sql, tuple(params), self.in_transaction))
        return self

    def begin(self):
        self.in_transaction = True

    def commit(self):
        self.calls.append(("COMMIT", (), self.in_transaction))
        self.in_transaction = False

    def close(self):
        self.calls.append(("CLOSE", (), self.in_transaction))

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0]


def test_postgres_audit_uses_psycopg_placeholders_and_same_transaction():
    conn = PgAuditFake()
    conn.begin()
    conn.execute("UPDATE financial_data SET data_source = %s", ("fnguide",))
    migrate._write_run_audit(
        conn, run_id="6f7f5d55-9d32-4ea4-9d1d-4a1cf6e7ce2b",
        rows_touched=3, approval_ref="owner-ref",
    )
    conn.commit()

    audit_sql, params, in_transaction = conn.calls[1]
    assert "INSERT INTO data_fix_log" in audit_sql
    assert "%s" in audit_sql and "ON CONFLICT DO NOTHING" in audit_sql
    assert in_transaction is True
    assert params[-1] == "6f7f5d55-9d32-4ea4-9d1d-4a1cf6e7ce2b"
    assert "approval_ref=owner-ref" in params[-2]
    assert conn.calls[-1][0] == "COMMIT"


class PgDryRunFake(PgAuditFake):
    def execute(self, sql, params=()):
        sql_text = " ".join(str(sql).split()).lower()
        if sql_text.startswith("pragma table_info"):
            self._rows = [(0, "data_source")]
        elif sql_text.startswith("select count(*)") and "financial_data t" in sql_text:
            self._rows = [(2,)]
        elif sql_text.startswith("select count(*)") and "cash_flow_data t" in sql_text:
            self._rows = [(1,)]
        elif "group by 1" in sql_text and "financial_data" in sql_text:
            self._rows = [("fnguide", 2, 1)]
        elif "group by 1" in sql_text and "cash_flow_data" in sql_text:
            self._rows = [("fnguide", 1, 1)]
        elif "sum(case when revenue" in sql_text:
            self._rows = [(0, 0, 0, 0, 2)]
        else:
            raise AssertionError(f"unexpected dry-run SQL: {sql}")
        return self


def test_dry_run_cli_uses_fake_postgres_connection_and_writes_nothing(monkeypatch):
    conn = PgDryRunFake()
    connect_args = {}

    def fake_connect(**kwargs):
        connect_args.update(kwargs)
        return conn

    monkeypatch.setattr(migrate, "connect_primary_db", fake_connect)
    monkeypatch.setattr(migrate, "_write_run_audit", lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("dry-run attempted audit")
    ))

    assert migrate.main(["--dry-run"]) == 0
    assert connect_args["readonly"] is True
    sql_calls = [call[0].lower() for call in conn.calls if isinstance(call[0], str)]
    assert not any(token in sql for sql in sql_calls for token in ("insert", "update", "alter", "delete"))
    assert not any(call[0] == "COMMIT" for call in conn.calls)
