import json
from pathlib import Path

import pytest

from scripts.review import retire_stale_unverifiable_20261121 as mod


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "research_outputs/plan_20261120/UNVRETIRE/retire_candidates.json"


class Result:
    def __init__(self, row=None, rowcount=0):
        self._row = row
        self.rowcount = rowcount

    def fetchone(self):
        return self._row


class StubConn:
    def __init__(self, rows, values, *, delete_rowcount=1):
        self.rows = rows
        self.values = values
        self.delete_rowcount = delete_rowcount
        self.calls = []
        self.committed = False
        self.rolled_back = False
        self.closed = False

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        normalized = " ".join(sql.lower().split())
        if normalized.startswith("delete from financial_field_unverifiable"):
            return Result(rowcount=self.delete_rowcount)
        if "from financial_field_unverifiable where id=" in normalized:
            row = self.rows.get(params[0])
            return Result(row)
        if "from cash_flow_data where id=" in normalized:
            return Result((self.values[params[0]],))
        if normalized.startswith("select count(*) from financial_field_unverifiable"):
            return Result((0,))
        return Result(rowcount=1)

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


def package_rows():
    doc = json.loads(PACKAGE.read_text())
    return doc["candidates"], doc["summary"]["candidate_hash"]


def registration(candidate):
    evidence = {
        "db_state": "NULL",
        "db_row_id": candidate["db_row_id"],
    }
    return (
        candidate["stock_code"], candidate["year"], candidate["quarter"],
        candidate["report_type"], candidate["field"],
        "UNVERIFIABLE_SOURCE_INCONSISTENT", json.dumps(evidence),
    )


def make_conn(*, delete_rowcount=1):
    rows, _ = package_rows()
    by_id = {row["id"]: registration(row) for row in rows}
    values = {row["db_row_id"]: row["ledger_value_now"] for row in rows}
    return StubConn(by_id, values, delete_rowcount=delete_rowcount)


def patch_db(monkeypatch, conn, *, approved=True):
    monkeypatch.setattr(mod, "latest_approval", lambda ref, db_path=mod.APPROVAL_DB: approved)
    monkeypatch.setattr("db_utils.connect_stock_db", lambda readonly: conn)


def test_candidate_package_is_exactly_hashed_and_all_rows_live(monkeypatch):
    conn = make_conn()
    patch_db(monkeypatch, conn)
    rows, expected_hash = package_rows()
    out = mod.run(PACKAGE, expected_hash, "owner_20261121b")
    assert out == {"mode": "dry-run", "candidates": 7, "candidate_hash": expected_hash, "db_writes": 0}
    assert conn.committed is False
    assert not any("delete from" in sql.lower() or "insert into" in sql.lower() for sql, _ in conn.calls)
    assert conn.closed


def test_hash_and_approval_gates_fail_closed(monkeypatch):
    conn = make_conn()
    patch_db(monkeypatch, conn, approved=False)
    _, expected_hash = package_rows()
    with pytest.raises(SystemExit, match="candidate_hash_mismatch"):
        mod.run(PACKAGE, "0" * 64, "owner_20261121b", apply=True)
    with pytest.raises(SystemExit, match="APPROVAL_REQUIRED"):
        mod.run(PACKAGE, expected_hash, "owner_20261121b", apply=True)
    assert conn.closed is False


def test_live_check_rejects_changed_ledger_value(monkeypatch):
    conn = make_conn()
    conn.values[36412] += 2
    patch_db(monkeypatch, conn)
    _, expected_hash = package_rows()
    with pytest.raises(SystemExit, match="LIVE_CHECK_FAILED"):
        mod.run(PACKAGE, expected_hash, "owner_20261121b")
    assert conn.closed


def test_apply_archives_explicit_base_columns_deletes_logs_and_reads_back(monkeypatch):
    conn = make_conn()
    patch_db(monkeypatch, conn)
    _, expected_hash = package_rows()
    out = mod.run(PACKAGE, expected_hash, "owner_20261121b", apply=True)
    assert out["mode"] == "apply"
    assert out["retired"] == 7
    assert conn.committed and conn.closed and not conn.rolled_back
    archive_sql = next(sql for sql, _ in conn.calls if "insert into financial_field_unverifiable_retired" in sql.lower())
    assert "u.*" not in archive_sql.lower()
    assert "retired_at" in archive_sql and "created_at" in archive_sql
    assert sum("delete from financial_field_unverifiable" in sql.lower() for sql, _ in conn.calls) == 7
    assert sum("insert into data_fix_log" in sql.lower() for sql, _ in conn.calls) == 7


def test_apply_rolls_back_when_delete_rowcount_is_not_one(monkeypatch):
    conn = make_conn(delete_rowcount=0)
    patch_db(monkeypatch, conn)
    _, expected_hash = package_rows()
    with pytest.raises(RuntimeError, match="delete_rowcount"):
        mod.run(PACKAGE, expected_hash, "owner_20261121b", apply=True)
    assert conn.rolled_back and conn.closed and not conn.committed
