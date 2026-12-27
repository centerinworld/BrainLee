import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "research_outputs/sessionA_da_protected452_trace_20261107.json"
V2 = ROOT / "research_outputs/sessionA_da_protected452_trace_v2_20261107.json"


def test_trace_is_read_only_and_exhaustive():
    p = json.loads(ART.read_text())
    assert p["read_only"] is True and p["db_writes"] == 0
    assert p["protected_total"] == 452
    assert sum(p["judgement_counts"].values()) == 452


def test_each_judgement_type_has_evidence():
    p = json.loads(ART.read_text())
    codes = {r["judgement_code"] for r in p["cells"]}
    assert {"SOURCE_MATCH_CURRENT", "SOURCE_MISMATCH_CURRENT", "SOURCE_VALUE_MISSING"} <= codes
    assert all(r["source_snapshot"] is not None or r["judgement_code"] == "SOURCE_VALUE_MISSING" for r in p["cells"])


def test_origin_and_snapshot_provenance_are_recorded():
    p = json.loads(ART.read_text())
    assert set(p["source_marker_counts"]) == {"fnguide_direct", "restated_q", "q2_fix84"}
    assert p["snapshot_trace"]["table"] == "public.financial_source_snapshot"
    assert "fetched_at" in p["snapshot_trace"]["columns"]


def test_no_apply_candidate_is_emitted_without_independent_overwrite_proof():
    p = json.loads(ART.read_text())
    assert p["candidate_count"] == 0
    assert p["candidate_dry_run"]["executed"] is False


def test_v2_log_cross_tab_is_exhaustive_and_later_overwrites_are_authorized():
    p = json.loads(V2.read_text())
    assert p["protected_total"] == 452
    assert sum(p["log_verdict_counts"].values()) == 452
    assert p["subsequent_overwrite_check"]["count"] == 2
    assert p["subsequent_overwrite_check"]["improper_count"] == 0


def test_v2_open_item_is_not_marked_complete():
    p = json.loads(V2.read_text())
    assert p["open_items_text"]["status"] == "OPEN"
    assert "do not mark complete" in p["open_items_text"]["scope"]
