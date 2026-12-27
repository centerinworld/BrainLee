import json
import subprocess
import sys
import types
from pathlib import Path

import pytest

import scripts.review.register_unverifiable_20261107 as reg


INPUT = Path(__file__).parents[1] / "research_outputs/sessionA_srcincon3_20261109.json"
EXPECTED_COLS = ["id", "stock_code", "year", "quarter", "report_type", "field", "reason_code", "evidence", "approved_basis", "approval_ref", "run_id", "created_at"]


class Result:
    def __init__(self, rows=()): self.rows = list(rows)
    def fetchone(self): return self.rows[0] if self.rows else None
    def fetchall(self): return self.rows


class FakeConn:
    def __init__(self, constraint_changed, strict=False):
        self.constraint_changed = constraint_changed
        self.strict = strict
        self.calls = []
        self.next_id = 9000

    def execute(self, sql, params=()):
        self.calls.append((sql, tuple(params)))
        if self.strict and sql.count("%s") != len(params):
            raise AssertionError(f"placeholder/param mismatch: {sql.count('%s')} != {len(params)}")
        s = " ".join(sql.split()).lower()
        if "from pg_constraint" in s:
            return Result([(1,)]) if self.constraint_changed else Result([])
        if "information_schema.columns" in s:
            return Result([(x,) for x in EXPECTED_COLS])
        if "from financial_field_exception" in s or "select id from financial_field_unverifiable" in s:
            return Result([])
        if "insert into financial_field_unverifiable" in s and "returning id" in s:
            self.next_id += 1
            return Result([(self.next_id,)])
        if "select stock_code,year,quarter,report_type,field,reason_code,approved_basis,approval_ref,run_id" in s:
            return Result([("078590", 2025, 4, "OFS", "capex", "UNVERIFIABLE_SOURCE_INCONSISTENT", "사용자 결정 2026-11-08", "agent_consensus_test", "run")])
        if "select exists" in s:
            return Result([(True,)])
        if "from financial_field_unverifiable" in s:
            return Result([])
        return Result([])

    def execute_raw(self, *args, **kwargs): return self.execute(*args, **kwargs)
    def commit(self): self.calls.append(("COMMIT", ()))
    def rollback(self): self.calls.append(("ROLLBACK", ()))
    def close(self): self.calls.append(("CLOSE", ()))


@pytest.mark.parametrize("constraint_changed", [True, False])
def test_apply_main_executes_both_paths_and_all_log_bindings(monkeypatch, constraint_changed):
    conn = FakeConn(constraint_changed)
    monkeypatch.setattr(reg, "connect_primary_db", lambda **kwargs: conn)
    monkeypatch.setattr(reg, "approval_exists", lambda ref: True)
    events = []
    monkeypatch.setattr(reg, "acquire_global_write_lock", lambda c: events.append("lock"))
    monkeypatch.setattr(reg, "release_global_write_lock", lambda c: events.append("unlock"))
    monkeypatch.setattr(sys, "argv", ["register", str(INPUT), "--apply", "--approval-ref", "agent_consensus_test"])

    reg.main()

    for sql, params in conn.calls:
        assert sql.count("%s") == len(params), (sql, params)
    assert events == ["lock", "unlock"]
    assert any(sql == "COMMIT" for sql, _ in conn.calls)
    logs = [(sql, params) for sql, params in conn.calls if "insert into data_fix_log" in sql.lower()]
    assert len(logs) == (4 if constraint_changed else 3)
    assert all(len(params) == 7 for _, params in logs)


def test_approval_file_is_read_only():
    before = INPUT.read_bytes()
    json.loads(before)
    assert INPUT.read_bytes() == before


def test_parent_commit_fails_the_behavioral_binding_check(monkeypatch):
    source = subprocess.check_output([
        "git", "show", "f7a67a0^:scripts/review/register_unverifiable_20261107.py"
    ], cwd=Path(__file__).parents[1], text=True)
    old = types.ModuleType("register_unverifiable_parent")
    old.__file__ = str(Path(__file__).parents[1] / "scripts/review/register_unverifiable_20261107.py")
    exec(compile(source, "register_unverifiable_parent.py", "exec"), old.__dict__)
    conn = FakeConn(True, strict=True)
    monkeypatch.setattr(old, "connect_primary_db", lambda **kwargs: conn)
    monkeypatch.setattr(old, "approval_exists", lambda ref: True)
    monkeypatch.setattr(old, "acquire_global_write_lock", lambda c: None)
    monkeypatch.setattr(old, "release_global_write_lock", lambda c: None)
    monkeypatch.setattr(sys, "argv", ["register", str(INPUT), "--apply", "--approval-ref", "agent_consensus_test"])

    with pytest.raises(AssertionError):
        old.main()
