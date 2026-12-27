import json
from pathlib import Path

P = Path(__file__).resolve().parents[1] / "research_outputs/sessionC_screen_dup_impact_20261107.json"

def test_c61_artifact_read_only_and_status_source():
    x = json.loads(P.read_text())
    assert x["read_only"] is True and x["db_writes"] == 0
    assert x["kpi_status_source"]["table"] == "financial_field_verification"
    assert x["kpi_status_source"]["run_id"]

def test_c61_separates_screen_paths():
    x = json.loads(P.read_text())
    assert "is not the main financial-table path" in x["screen_rule"]["stock_bundle_note"]
    assert x["screen_rule"]["cashflow"].startswith("main.py:4750-4865")

def test_c61_no_unresolved_status_bucket():
    x = json.loads(P.read_text())
    assert all(not k.startswith("status_unresolved:") for k in x["financial_data_mismatch_cells_by_kpi_status"])
