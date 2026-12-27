import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts/review/inventory_depreciation_conflicts_20261118.py"


def row(**extra):
    base = {"stock": "000001", "year": 2024, "statement_scope": "CFS", "period": "annual",
            "field": "depreciation", "source_definition": "CF_ADJUSTMENT_ASSET_CLASSES",
            "reporting_currency": "KRW", "unit": "won", "evidence_state": "dart_raw"}
    base.update(extra)
    return base


def run(tmp_path, rows):
    source, output = tmp_path / "in.json", tmp_path / "out.json"
    source.write_text(json.dumps({"rows": rows}))
    subprocess.run([sys.executable, str(SCRIPT), "--input", str(source), "--output", str(output)], check=True)
    return json.loads(output.read_text())


def test_real_entrypoint_separates_scope_period_unit_and_holds_missing_evidence(tmp_path):
    result = run(tmp_path, [row(statement_scope="CFS"), row(statement_scope="OFS"),
                            row(unit="million won"), row(evidence_state="missing"),
                            row(reporting_currency="unknown"), row(source_definition="ambiguous")])
    assert result["group_count"] == 6
    assert result["hold_reason_counts"]["EVIDENCE_MISSING"] == 1
    assert result["hold_reason_counts"]["REPORTING_CURRENCY_UNPROVEN"] == 1
    assert result["hold_reason_counts"]["ASSET_DEFINITION_AMBIGUOUS"] == 1


def test_missing_unit_is_fail_closed_and_not_merged(tmp_path):
    result = run(tmp_path, [row(unit="won"), row(unit=None), row(unit="million won")])
    assert result["group_count"] == 3
    assert result["hold_reason_counts"]["MISSING_UNIT"] == 1


def test_duplicate_grouping_and_deterministic_rerun(tmp_path):
    rows = [row(stock="2"), row(stock="1"), row(stock="2")]
    first = run(tmp_path, rows)
    second = run(tmp_path, list(reversed(rows)))
    assert first == second
    assert [g["count"] for g in first["groups"]] == [1, 2]


def test_invalid_period_scope_and_excluded_asset_class_hold(tmp_path):
    result = run(tmp_path, [row(period="Q4"), row(statement_scope="OTHER"),
                            row(source_definition="intangible amortization")])
    assert result["hold_reason_counts"]["UNKNOWN_PERIOD"] == 1
    assert result["hold_reason_counts"]["UNKNOWN_STATEMENT_SCOPE"] == 1
    assert result["group_count"] == 3
