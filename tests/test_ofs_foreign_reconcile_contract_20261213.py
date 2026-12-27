import json, subprocess
from pathlib import Path
from scripts.review.ofs_foreign_reconcile_contract_20261213 import validate

def base(**kw):
    x = dict(stock_code="000001", year=2025, quarter=3, report_type="OFS", field="revenue", source_path="raw/OFS.json")
    x.update(kw); return x

def test_cfs_and_ofs_evidence_cannot_mix():
    out = validate([base(report_type="CFS", basis_report_type="OFS")])[0]
    assert out["action"] == "QUARANTINE" and "mixed_scope_evidence" in out["reasons"]

def test_foreign_rows_require_explicit_currency_and_rate_provenance():
    out = validate([base(is_foreign=True, currency="USD")])[0]
    assert out["action"] == "QUARANTINE"
    good = validate([base(is_foreign=True, currency="USD", rate=1400, rate_source="ECOS:731Y001")])[0]
    assert good["action"] == "CANDIDATE"

def test_currency_metadata_requires_explicit_foreign_flag():
    out = validate([base(currency="USD")])[0]
    assert out["action"] == "QUARANTINE"
    assert "foreign_currency_flag_missing" in out["reasons"]

def test_source_path_scope_must_match_report_type():
    out = validate([base(report_type="CFS", source_path="raw/OFS.json")])[0]
    assert out["action"] == "QUARANTINE"
    assert "mixed_scope_evidence" in out["reasons"]

def test_unscoped_source_path_is_quarantined():
    out = validate([base(source_path="raw/statement.json")])[0]
    assert out["action"] == "QUARANTINE"
    assert "missing_source_scope_evidence" in out["reasons"]

def test_missing_scope_period_or_source_is_fail_closed():
    out = validate([base(report_type=None, quarter=None, source_path=None)])[0]
    assert out["action"] == "QUARANTINE" and "missing_period_or_source_evidence" in out["reasons"]

def test_cli_output_is_stable(tmp_path):
    inp, out = tmp_path / "in.json", tmp_path / "out.json"
    inp.write_text(json.dumps([base(), base(stock_code="000002", report_type="CFS")]))
    cmd = ["/Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python", "scripts/review/ofs_foreign_reconcile_contract_20261213.py", "--input", str(inp), "--output", str(out)]
    first = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    before = out.read_bytes()
    second = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    assert before == out.read_bytes() and first == second
    assert json.loads(first)["db_writes"] == 0
