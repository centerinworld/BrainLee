import hashlib
import json
import sys
from pathlib import Path

import pytest

import scripts.review.register_unverifiable_20261107 as reg

ROOT = Path(__file__).parents[1]
ACCOUNT_INPUT = ROOT / "research_outputs/session1_account_not_disclosed_078930_20261110.json"


class Result:
    def __init__(self, rows=()):
        self.rows = list(rows)
    def fetchone(self):
        return self.rows[0] if self.rows else None
    def fetchall(self):
        return self.rows


class FakeConn:
    def __init__(self, duplicate_exception=False):
        self.calls = []
        self.next_id = 100
        self.duplicate_exception = duplicate_exception
    def execute(self, sql, params=()):
        self.calls.append((sql, tuple(params)))
        s = " ".join(sql.split()).lower()
        if "from pg_constraint" in s: return Result([])
        if "information_schema.columns" in s:
            return Result([(x,) for x in ["id", "stock_code", "year", "quarter", "report_type", "field", "reason_code", "evidence", "approved_basis", "approval_ref", "run_id", "created_at"]])
        if "from financial_field_exception" in s:
            return Result([(1,)] if self.duplicate_exception else [])
        if "select id from financial_field_unverifiable" in s: return Result([])
        if "insert into financial_field_unverifiable" in s and "returning id" in s:
            self.next_id += 1; return Result([(self.next_id,)])
        if "select stock_code,year,quarter,report_type,field,reason_code" in s:
            return Result([])
        if "select exists" in s: return Result([(True,)])
        if "from financial_field_unverifiable" in s: return Result([])
        return Result([])
    def commit(self): self.calls.append(("COMMIT", ()))
    def rollback(self): self.calls.append(("ROLLBACK", ()))
    def close(self): self.calls.append(("CLOSE", ()))


def test_account_not_disclosed_plan_has_six_rows_and_expected_hash(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["register", str(ACCOUNT_INPUT), "--plan-only"])
    reg.main()
    out = json.loads(capsys.readouterr().out)
    rows = json.loads(ACCOUNT_INPUT.read_text())["registration_targets"]
    expected = hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert out["planned_rows"] == 6
    assert out["registration_hash"] == expected


@pytest.mark.parametrize("name,expected", [
    ("sessionA_srcincon3_20261109.json", "51f30bf8ebb805f504989e06de927f52dc3d111cb877fa74fcbd897c1d8edc9a"),
    ("unverifiable_category_v5c_20261107.json", "1a07f8270876fa8b69f74881b89c52a7190c23b41877d04f4c297f8b724ca390"),
])
def test_existing_three_reason_hashes_unchanged(name, expected):
    d = json.loads((ROOT / "research_outputs" / name).read_text())
    rows = [r for r in d["registration_targets"] if r.get("reason_code") in reg.REGISTRATION_REASON_CODES - {"UNVERIFIABLE_ACCOUNT_NOT_DISCLOSED"}]
    got = hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert got == expected


def test_missing_account_evidence_is_rejected(tmp_path, monkeypatch):
    d = {"registration_targets": [{"reason_code": "UNVERIFIABLE_ACCOUNT_NOT_DISCLOSED", "evidence": {}}]}
    p = tmp_path / "bad.json"; p.write_text(json.dumps(d))
    monkeypatch.setattr(sys, "argv", ["register", str(p), "--plan-only"])
    with pytest.raises(SystemExit, match="EVIDENCE_INVALID"):
        reg.main()


def test_apply_rejects_exception_overlap(monkeypatch):
    conn = FakeConn(duplicate_exception=True)
    monkeypatch.setattr(reg, "connect_primary_db", lambda **kwargs: conn)
    monkeypatch.setattr(reg, "approval_exists", lambda ref: True)
    monkeypatch.setattr(reg, "acquire_global_write_lock", lambda c: None)
    monkeypatch.setattr(reg, "release_global_write_lock", lambda c: None)
    monkeypatch.setattr(sys, "argv", ["register", str(ACCOUNT_INPUT), "--apply", "--approval-ref", "test-ref"])
    with pytest.raises(SystemExit, match="OVERLAP_FINANCIAL_FIELD_EXCEPTION"):
        reg.main()


def test_apply_insert_and_fixlog_bindings_match(monkeypatch):
    conn = FakeConn()
    monkeypatch.setattr(reg, "connect_primary_db", lambda **kwargs: conn)
    monkeypatch.setattr(reg, "approval_exists", lambda ref: True)
    monkeypatch.setattr(reg, "acquire_global_write_lock", lambda c: None)
    monkeypatch.setattr(reg, "release_global_write_lock", lambda c: None)
    monkeypatch.setattr(sys, "argv", ["register", str(ACCOUNT_INPUT), "--apply", "--approval-ref", "test-ref"])
    reg.main()
    inserts = [(s, p) for s, p in conn.calls if "insert into financial_field_unverifiable" in s.lower()]
    logs = [(s, p) for s, p in conn.calls if "insert into data_fix_log" in s.lower()]
    assert len(inserts) == 6 and len(logs) == 6
    assert all(len(p) == 10 for _, p in inserts)
    assert all(len(p) == 7 for _, p in logs)


def test_q4_registration_grain_is_one_key():
    rows = json.loads(ACCOUNT_INPUT.read_text())["registration_targets"]
    q4 = [r for r in rows if r["quarter"] == 4]
    keys = {(r["stock_code"], r["year"], r["quarter"], r["report_type"], r["field"]) for r in q4}
    assert len(q4) == len(keys) == 1


@pytest.mark.parametrize("flags", [["--plan-only"], [], ["--apply", "--approval-ref", "test-ref"]])
def test_unknown_reason_is_rejected_before_all_modes(tmp_path, monkeypatch, flags):
    p = tmp_path / "unknown.json"
    p.write_text(json.dumps({"registration_targets": [{"reason_code": "UNVERIFIABLE_NOT_A_REAL_CODE", "evidence": {}}]}))
    monkeypatch.setattr(sys, "argv", ["register", str(p), *flags])
    with pytest.raises(SystemExit, match="UNKNOWN_REASON_CODE: UNVERIFIABLE_NOT_A_REAL_CODE"):
        reg.main()


def test_mixed_known_and_unknown_reason_is_rejected_without_partial_plan(tmp_path, monkeypatch):
    known = json.loads(ACCOUNT_INPUT.read_text())["registration_targets"][0]
    p = tmp_path / "mixed.json"
    p.write_text(json.dumps({"registration_targets": [known, {"reason_code": "UNKNOWN", "evidence": {}}]}))
    monkeypatch.setattr(sys, "argv", ["register", str(p), "--plan-only"])
    with pytest.raises(SystemExit, match="UNKNOWN_REASON_CODE: UNKNOWN"):
        reg.main()
