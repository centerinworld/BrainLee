import hashlib, json
from pathlib import Path
import pytest

def _fixture(tmp_path):
    rows = [
        {"table":"cash_flow_data","field":"depreciation_q","op":"UPDATE","row_id":1,"before":10.0,"after":None,"source":"fixture","as_of":"2026-11-20","rcept_no":"FIX"},
        {"table":"cash_flow_data","field":"depreciation_q","op":"UPDATE","row_id":2,"before":20.0,"after":None,"source":"fixture","as_of":"2026-11-20","rcept_no":"FIX"},
        {"table":"cash_flow_data","field":"depreciation_q","op":"UPDATE","row_id":2,"before":20.0,"after":None,"source":"fixture","as_of":"2026-11-20","rcept_no":"FIX"},
        {"table":"cash_flow_data","field":"depreciation_q","op":"UPDATE","row_id":3,"before":30.0,"after":None,"source":"fixture","as_of":"2026-11-20","rcept_no":"FIX"},
    ]
    payload = {"summary":{"candidate_count":len(rows),"candidate_hash":hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()},"candidates":rows}
    p=tmp_path/"fixture.json"; p.write_text(json.dumps(payload)); return p, payload

def test_synthetic_fixture_rejects_duplicate_and_hash_mismatch(tmp_path):
    from scripts.review.revert_cell_fixes import _load_candidate
    p, doc = _fixture(tmp_path)
    with pytest.raises(AssertionError, match="duplicate_candidate"):
        _load_candidate(p, expected_count=None)
    doc["candidates"] = doc["candidates"][:3]
    doc["summary"]["candidate_count"] = 3; doc["summary"]["candidate_hash"] = "bad"; p.write_text(json.dumps(doc))
    with pytest.raises(AssertionError, match="candidate_hash_mismatch"):
        _load_candidate(p, expected_count=None)

def test_safe_update_allows_only_backup_chain_null_revert(monkeypatch):
    import write_protection as wp
    class Result:
        description=[("id",),("data_source",),("depreciation_q",)]
        def __init__(self,row=None,rows=()): self.row,self.rows=row,list(rows)
        def fetchone(self): return self.row
        def fetchall(self): return self.rows
    class Conn:
        def __init__(self): self.updated=[]
        def execute(self,sql,params=()):
            sql=str(sql)
            if sql.startswith("SELECT * FROM"): return Result((7,"raw",123.0))
            if "data_fix_log" in sql and "SELECT scope" in sql: return Result(rows=[])
            if "SELECT depreciation_q FROM cash_flow_data_bk_" in sql: return Result((None,))
            if "SELECT new_value_summary, source" in sql: return Result(("123.0","approval-1; backup=cash_flow_data_bk_test"))
            if sql.startswith("UPDATE"): self.updated.append((sql,params)); return Result()
            raise AssertionError(sql)
    monkeypatch.setattr(wp,"_approval_override_caller_allowed",lambda:True); monkeypatch.setattr(wp,"approval_ref_authorizes_cell",lambda *args:True)
    result=wp.safe_update(Conn(),"cash_flow_data",7,{"depreciation_q":None},approval_ref="approval-1",writer="scripts/review/revert_cell_fixes",revert_backup_table="cash_flow_data_bk_test",revert_run_id="apply-1")
    assert result["updated"] is True

def test_null_revert_without_backup_chain_is_rejected():
    from write_protection import safe_update
    class Conn:
        def execute(self,sql,params=()):
            class R:
                description=[("id",),("data_source",),("value",)]
                def fetchone(self): return (1,"raw",4)
                def fetchall(self): return []
            return R()
    result=safe_update(Conn(),"x",1,{"value":None})
    assert result["updated"] is False and result["reason"] == "null_or_zero_input"
