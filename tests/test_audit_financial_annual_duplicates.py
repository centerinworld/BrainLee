import copy, json, subprocess, sys
from pathlib import Path
import importlib.util

ROOT = Path(__file__).parents[1]
S = importlib.util.spec_from_file_location("audit_dup", ROOT / "scripts/audit_financial_annual_duplicates.py")
M = importlib.util.module_from_spec(S); S.loader.exec_module(M)

def fixture():
    base = {"stock_code":"000001", "year":2024, "quarter":4, "is_annual":1, "report_type":"CFS", "source":"dart", "source_revision":"r1"}
    return {"financial_data": [dict(base, id=1, revenue=10), dict(base, id=2, revenue=10)],
            "cash_flow_data": [dict(base, id=3, operating_cf=5), dict(base, id=4, operating_cf=6)]}

def test_cli_covers_cashflow_and_classifies_identical_and_conflicting_revision(tmp_path):
    inp, out = tmp_path / "in.json", tmp_path / "out.json"; inp.write_text(json.dumps(fixture()))
    p = subprocess.run([sys.executable, str(ROOT/"scripts/audit_financial_annual_duplicates.py"), str(inp), "--output", str(out)], capture_output=True, text=True)
    assert p.returncode == 0 and json.loads(p.stdout) == json.loads(out.read_text())
    x = json.loads(p.stdout); assert x["tables"]["financial_data"]["groups"][0]["classification"] == "identical_duplicate"
    assert x["tables"]["cash_flow_data"]["groups"][0]["classification"] == "conflicting_value"

def test_source_revision_conflict_and_cfs_ofs_are_preserved():
    x = fixture(); x["financial_data"][1]["source_revision"] = "r2"; x["financial_data"][1]["report_type"] = "OFS"
    assert M.audit(x)["tables"]["financial_data"]["duplicate_group_count"] == 0
    x["financial_data"][1]["report_type"] = "CFS"
    assert M.audit(x)["tables"]["financial_data"]["groups"][0]["classification"] == "conflicting_revision"

def test_missing_provenance_rejects_without_output(tmp_path):
    inp, out = tmp_path/"in.json", tmp_path/"out.json"; x=fixture(); del x["cash_flow_data"][0]["source"]; inp.write_text(json.dumps(x))
    p=subprocess.run([sys.executable, str(ROOT/"scripts/audit_financial_annual_duplicates.py"), str(inp), "--output", str(out)], capture_output=True, text=True)
    assert p.returncode != 0 and not out.exists() and "missing provenance" in p.stderr

def test_idempotent_and_zero_write():
    x=fixture(); before=copy.deepcopy(x); a=M.audit(x); b=M.audit(json.loads(json.dumps(x)))
    assert a==b and x==before and a["read_only"] and a["db_writes"]==0
