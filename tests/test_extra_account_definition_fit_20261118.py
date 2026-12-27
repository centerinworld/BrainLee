import json
import subprocess
import sys
from pathlib import Path

from scripts.review.audit_extra_account_definition_fit_20261118 import audit_cells


def cell(field, code="000001", **evidence):
    evidence.setdefault("basis", "CFS")
    return {"stock_code": code, "fiscal_year": 2024, "quarter": 0, "report_type": evidence["basis"], "field": field, "evidence": evidence}


def test_cfs_ofs_synonym_unit_period_and_duplicate_cases_are_separate():
    rows = [
        cell("trade_other_receivables", definition="매출채권및기타채권", definition_match=True, basis="CFS", basis_match=True, period="FY2024", period_match=True, unit="KRW", unit_match=True, value=100, source_value=100, source_identifiers=["fg:CFS:2024"]),
        cell("trade_other_receivables", code="000002", definition="매출채권", definition_match=False, basis="OFS", basis_match=False, period="FY2024", period_match=True, unit="KRW", unit_match=True, value=100, source_value=100, source_identifiers=["fg:CFS:2024"]),
        cell("long_borrowings", code="000003", definition="장기차입금", definition_match=True, basis="CFS", basis_match=True, period="Q3-2024", period_match=False, unit="KRW", unit_match=True, value=100, source_value=100, source_identifiers=["fg:CFS:2024Q3"]),
        cell("long_borrowings", code="000004", definition="장기차입금", definition_match=True, basis="CFS", basis_match=True, period="FY2024", period_match=True, unit="천원", unit_match=False, value=100, source_value=100, source_identifiers=["fg:CFS:2024"]),
        cell("long_borrowings", code="000005", definition="장기차입금", definition_match=True, basis="CFS", basis_match=True, period="FY2024", period_match=True, unit="KRW", unit_match=True, value=100, source_value=100, duplicate_source_evidence=True, source_identifiers=["fg:1", "fg:2"]),
    ]
    out = audit_cells(rows)
    assert [x["classification"] for x in out["cells"]] == ["definition-match", "source-mismatch", "source-mismatch", "source-mismatch", "unresolved"]
    assert all(x["evidence_hash"] for x in out["cells"])


def test_unavailable_and_unresolved_are_preserved_and_order_is_deterministic():
    rows = [cell("long_borrowings", code="000002"), cell("trade_other_receivables", code="000001", definition="매출채권", definition_match=True)]
    a = audit_cells(rows)
    b = audit_cells(list(reversed(rows)))
    assert a == b
    assert a["coverage"]["unavailable"] == 1
    assert a["coverage"]["unresolved"] == 1


def test_cli_artifact_boundary_and_zero_writes(tmp_path):
    inp = tmp_path / "input.json"
    out = tmp_path / "audit.json"
    inp.write_text(json.dumps({"cells": [cell("long_borrowings", definition="장기차입금", definition_match=True, basis="CFS", basis_match=True, period="FY2024", period_match=True, unit="KRW", unit_match=True, value=1, source_value=1, source_identifiers=["dart:abc", "fg:def"])]}, ensure_ascii=False))
    subprocess.run([sys.executable, "scripts/review/audit_extra_account_definition_fit_20261118.py", "--input", str(inp), "--output", str(out)], check=True)
    data = json.loads(out.read_text())
    assert data["denominator"] == 1 and data["db_writes"] == 0
    assert data["winner_selection"] is False and data["ledger_writes"] == 0
