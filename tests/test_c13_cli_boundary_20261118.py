import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from scripts.review.audit_q3_c13_reaudit_20261027 import audit_c13_artifact


BASE = {
    "stock_code": "000001", "year": 2025, "quarter": 3, "field": "revenue",
    "report_type": "CFS", "status": "MATCH",
    "evidence": {"statement_scope": "consolidated", "account_id": "revenue",
                 "unit": "KRW", "fiscal_year": 2025, "fiscal_quarter": 3,
                 "period_start": "2025-07-01", "period_end": "2025-09-30",
                 "restatement_provenance": {"source_id": "r1", "kind": "original"},
                 "source_id": "r1"},
}


def cell(**changes):
    result = copy.deepcopy(BASE)
    evidence = changes.pop("evidence", {})
    result.update(changes)
    result["evidence"].update(evidence)
    return result


def test_four_basis_cases_are_explicit_and_scope_separated():
    cases = [cell(report_type="CFS"), cell(report_type="OFS", evidence={"statement_scope": "separate"}),
             cell(report_type="CFS", evidence={"statement_scope": "cfs"}),
             cell(report_type="OFS", evidence={"statement_scope": "ofs"})]
    out = audit_c13_artifact({"rows": cases})
    assert [r["verdict"] for r in out["results"]] == ["PASS"] * 4


def test_unresolved_and_mismatch_cases_fail_closed():
    bad = [cell(evidence={"unit": "USD"}), cell(expected_period_end="2025-09-30", evidence={"period_end": "2025-12-31"}),
           cell(evidence={"restatement_provenance": ""}), cell(status="MISMATCH")]
    out = audit_c13_artifact({"rows": bad})
    assert all(r["verdict"] == "UNRESOLVED" for r in out["results"])


def test_missing_source_mixed_scope_calendar_substitution_and_nondec_mapping():
    missing = cell(evidence={"statement_scope": None, "account_id": None, "source_id": None})
    mixed = cell(report_type="CFS", evidence={"statement_scope": "separate"})
    calendar = cell(evidence={"calendar_quarter": "2025Q3", "fiscal_period": None})
    nondec = cell(year=2026, evidence={"fiscal_year": 2025})
    out = audit_c13_artifact({"rows": [missing, mixed, calendar, nondec]})
    assert all(r["verdict"] == "UNRESOLVED" for r in out["results"])
    assert "statement_scope_mismatch" in out["results"][1]["reasons"]
    assert "calendar_quarter_substitution" in out["results"][2]["reasons"]
    assert "fiscal_period_mismatch" in out["results"][3]["reasons"]


def test_source_is_required_and_conflicting_channels_are_not_overlaid():
    no_source = cell(evidence={"source_id": None})
    contradictory = cell(source={"source_id": "r2"})
    out = audit_c13_artifact({"rows": [no_source, contradictory]})
    assert out["results"][0]["verdict"] == "UNRESOLVED"
    assert "source_provenance_missing" in out["results"][0]["reasons"]
    assert out["results"][1]["verdict"] == "UNRESOLVED"
    assert "conflicting_evidence" in out["results"][1]["reasons"]


def test_cli_is_stable_idempotent_and_zero_write():
    # tmp_path is intentionally not used: the artifact lives in this clone,
    # under the mandated codex_tmp parent, and is removed by the test.
    root = Path(__file__).resolve().parents[1]
    path = root / ".c13_cli_fixture.json"
    path.write_text(json.dumps({"rows": [cell(stock_code="000002"), cell(stock_code="000001")]}, sort_keys=True))
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    cmd = [sys.executable, "scripts/review/audit_q3_c13_reaudit_20261027.py", "--c13-input", str(path)]
    try:
        first = subprocess.run(cmd, cwd=root, text=True, capture_output=True, check=False)
        second = subprocess.run(cmd, cwd=root, text=True, capture_output=True, check=False)
        assert first.returncode == second.returncode == 0
        assert first.stdout == second.stdout
        assert first.stdout.rstrip().endswith("VERDICT: PASS")
        assert hashlib.sha256(path.read_bytes()).hexdigest() == before
    finally:
        path.unlink(missing_ok=True)
