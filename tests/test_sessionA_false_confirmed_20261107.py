import json
from pathlib import Path


OUT = Path(__file__).parents[1] / "research_outputs" / "sessionA_false_confirmed_55_20261107.json"


def test_55_cells_are_partitioned_exactly():
    doc = json.loads(OUT.read_text())
    assert len(doc["cells"]) == 55
    assert sum(doc["classification_counts"].values()) == 55


def test_direct_raw_evidence_is_present_for_every_cell():
    doc = json.loads(OUT.read_text())
    assert all(x["raw_evidence"] for x in doc["cells"])
    assert all(e.get("rcept_no") not in (None, "UNKNOWN") for x in doc["cells"] for e in x["raw_evidence"])
    assert all(e.get("account_id") not in (None, "UNKNOWN") for x in doc["cells"] for e in x["raw_evidence"])


def test_exception_rows_have_d1_registration_fields():
    doc = json.loads(OUT.read_text())
    for row in doc["exceptions"]:
        assert row["reason_code"] == "FNGUIDE_ONLY_DIFF"
        assert row["approved_basis"] == "D-1 조건부 승인(사용자 10-09)"
        assert row["tolerance"]["absolute"] == 2_000_000.0
