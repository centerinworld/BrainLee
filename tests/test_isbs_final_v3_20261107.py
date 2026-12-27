import json
from pathlib import Path


ARTIFACT = Path(__file__).parents[1] / "research_outputs" / "sessionA_isbs_final_v3_20261107.json"


def _rows():
    return json.loads(ARTIFACT.read_text())["candidates"]


def test_244460_uses_period_end_krx_value():
    rows = _rows()
    assert {r["krx_as_of"] for r in rows} == {"2026-02-27"}
    assert {r["after"] for r in rows} == {8125511.0}


def test_244460_before_values_include_negative_mapping_error():
    rows = _rows()
    assert any(r["before"] < 0 for r in rows)
    assert any(r["before"] == 489209.0 for r in rows)


def test_244460_after_is_positive_and_evidence_is_present():
    rows = _rows()
    assert all(r["after"] > 0 for r in rows)
    assert all(r.get("source") == "krx_share_history" for r in rows)
    assert all(r.get("krx_as_of") and r.get("evidence") for r in rows)
