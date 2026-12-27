import csv
import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/review/apply_roe_repair_candidates_20261018.py"
spec = importlib.util.spec_from_file_location("roe_apply", SCRIPT)
roe_apply = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(roe_apply)

ENRICH_SCRIPT = ROOT / "scripts/review/enrich_roe_repair_plan_fnguide_20261018.py"
enrich_spec = importlib.util.spec_from_file_location("roe_enrich", ENRICH_SCRIPT)
roe_enrich = importlib.util.module_from_spec(enrich_spec)
assert enrich_spec.loader is not None
enrich_spec.loader.exec_module(roe_enrich)


def test_compute_roe_uses_average_equity():
    assert round(roe_apply._compute_roe(10, 110, 90), 6) == round(10 * 100 / 100, 6)


def test_compute_roe_rejects_non_positive_average_equity():
    try:
        roe_apply._compute_roe(10, 0, 0)
    except ValueError as exc:
        assert "positive" in str(exc)
    else:
        raise AssertionError("non-positive equity must be rejected")


def test_annual_canonical_q0_may_map_to_ledger_q4():
    candidate = {"stock_code": "004590", "year": "2024", "quarter": "0"}
    ledger_q4 = (118840, "004590", 2024, 4, "CFS", True, 8.44)
    assert roe_apply._annual_ledger_mapping_valid(ledger_q4, candidate)
    assert not roe_apply._annual_ledger_mapping_valid(
        (118840, "004590", 2024, 3, "CFS", True, 8.44), candidate
    )


def test_apply_requires_explicit_approval(tmp_path):
    path = tmp_path / "candidate.csv"
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["canonical_id", "source_row_id", "stock_code", "year", "quarter", "stored_roe", "repair_value_roe"])
        writer.writerow(["1", "2", "000001", "2025", "0", "1.0", "2.0"])
    result = subprocess.run([sys.executable, str(SCRIPT), "--input", str(path), "--apply"], capture_output=True, text=True)
    assert result.returncode != 0
    assert "--apply requires --approval" in result.stderr


def test_apply_rejects_blank_approval():
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--input", "/missing.csv", "--apply", "--approval", "   "],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "--apply requires --approval" in result.stderr


def test_fnguide_offset_uses_unique_stock_codes():
    rows = [
        {"stock_code": "000001", "status": "candidate_external_verification_required"},
        {"stock_code": "000001", "status": "candidate_external_verification_required"},
        {"stock_code": "000002", "status": "candidate_external_verification_required"},
        {"stock_code": "000003", "status": "candidate_external_verification_required"},
    ]
    assert roe_enrich._select_stock_codes(rows, 1, 1) == ["000002"]
    assert roe_enrich._select_stock_codes(rows, 2, 0) == ["000003"]
