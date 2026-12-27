import gzip
import json

import pytest

from scripts.review import apply_cell_fixes as fixes
from scripts.review import build_field_verification_20261003 as verification
from scripts.ops import quarter_catchup_20261121 as catchup


def _candidate(**extra):
    row = {
        "table": "financial_data", "field": "revenue", "op": "UPDATE",
        "before": 100, "after": 200, "source": "test", "as_of": "2026-11-23",
        "rcept_no": "r1", "evidence": {"fnguide_value": 110, "naver_value": 110},
    }
    row.update(extra)
    return row


def test_external_direction_guard_rejects_all_sources_closer_to_before():
    with pytest.raises(AssertionError, match="external_closer_to_before"):
        fixes.validate_row(_candidate())


def test_external_direction_guard_allows_source_closer_to_after():
    fixes.validate_row(_candidate(evidence={"fnguide_value": 190, "naver_value": 190}))


def test_external_direction_guard_allows_noncomparable_override():
    fixes.validate_row(_candidate(evidence={
        "fnguide_value": 110, "naver_value": 110,
        "external_noncomparable_reason": "different fiscal basis",
    }))


def test_unresolved_export_statuses_and_summary_match_metric(tmp_path, monkeypatch):
    monkeypatch.setattr(verification, "UNRESOLVED_KEYS_DIR", tmp_path)
    rows = [
        ("A", 2026, 1, "CFS", "revenue", 1, 2, 2, "원인 조사", "x"),
        ("B", 2026, 1, "CFS", "revenue", 1, 2, 2, "원인 조사", "x"),
        ("C", 2026, 1, "CFS", "revenue", 1, 2, 2, "원인 조사", "x"),
    ]
    exceptions = {("B", 2026, 1, "CFS", "revenue"): "FNGUIDE_ONLY_DIFF"}
    unverifiable = {("C", 2026, 1, "CFS", "revenue"): "UNVERIFIABLE_DART_013"}
    out = verification.write_unresolved_keys(
        "run", rows, set(), {tuple(r[:5]) for r in rows}, scope="일반·전체",
        expected={"손익·재무상태": 1}, unverifiable=unverifiable,
        metric_summary=exceptions,
    )
    payload = json.loads(out.read_text())
    area = payload["areas"]["손익·재무상태"]
    assert {x["status"] for x in area["keys"]} == {
        "actual_remaining", "explained_exception", "unverifiable"
    }
    assert area["actual_remaining"] == payload["summary"]["손익·재무상태"]["actual_remaining"] == 1
    assert "일반_전체" in out.name


@pytest.mark.parametrize("suffix,opener", [(".json", open), (".json.gz", gzip.open)])
def test_dart_013_requires_raw_response_with_status_013(tmp_path, suffix, opener):
    path = tmp_path / f"response{suffix}"
    if suffix.endswith(".gz"):
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            json.dump({"status": "013"}, fh)
    else:
        path.write_text(json.dumps({"status": "013"}))
    evidence = {
        "queried_at": "now", "endpoint": "api", "response_code": "013",
        "other_report_type_absent": True, "raw_response_path": str(path),
    }
    assert verification.validate_unverifiable_evidence("UNVERIFIABLE_DART_013", evidence)
    assert not verification.validate_unverifiable_evidence(
        "UNVERIFIABLE_DART_013", {**evidence, "raw_response_path": str(tmp_path / "missing.json")}
    )


def test_lock_busy_is_a_successful_skip(tmp_path, monkeypatch):
    monkeypatch.setattr(catchup, "STATUS_PATH", tmp_path / "status.json")
    monkeypatch.setattr(catchup, "DAILY_SUMMARY_DIR", tmp_path)
    def busy(*args, **kwargs):
        raise catchup.CatchupLockBusy("held")
    monkeypatch.setattr(catchup, "_run_catchup_unlocked", busy)
    result = catchup.run_catchup(None, output_dir=tmp_path / "run", run_id="locked")
    assert result["exit_code"] == 0
    assert result["status"]["status"] == "skipped_locked"
