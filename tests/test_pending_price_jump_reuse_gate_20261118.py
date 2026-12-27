import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
from scripts.audit_pending_price_jump_reuse import classify_pending  # noqa: E402


def row(**overrides):
    base = {"stock_code": "123456", "event_date": "2026-01-05", "price_ratio": 0.5, "return_usable": 0}
    base.update(overrides)
    return base


def evidence(**overrides):
    base = {
        "event_date": "2026-01-05", "adjustment_status": "factor_confirmed",
        "backward_price_factor": 0.5, "evidence_report_name": "분할", "evidence_rcept_no": "r1",
        "disclosure_rcept_dt": "2026-01-04",
    }
    base.update(overrides)
    return base


def test_confirmed_evidence_still_fails_closed_for_jump_only_reuse():
    result = classify_pending(row(), [evidence()])
    assert result["eligibility"] == "held"
    assert "JUMP_ONLY_INFERENCE_FORBIDDEN" in result["reason_codes"]


def test_missing_evidence_is_held():
    result = classify_pending(row(), [])
    assert result["eligibility"] == "held"
    assert result["reason_codes"] == ["EVIDENCE_MISSING", "JUMP_ONLY_INFERENCE_FORBIDDEN"]


def test_date_mismatch_and_factor_mismatch_are_explicit():
    result = classify_pending(row(), [evidence(event_date="2026-01-06", backward_price_factor=2.0)])
    assert result["eligibility"] == "held"
    assert {"EVENT_DATE_MISMATCH", "JUMP_ONLY_INFERENCE_FORBIDDEN"}.issubset(result["reason_codes"])


def test_stale_point_in_time_source_is_held():
    result = classify_pending(row(event_date="2026-01-05"), [evidence(disclosure_rcept_dt="2024-01-04")])
    assert result["eligibility"] == "held"
    assert "SOURCE_STALE" in result["reason_codes"]


def test_unrelated_dated_event_does_not_create_false_conflict():
    result = classify_pending(row(), [evidence(event_date="2025-01-05")])
    assert result["classification"] == "unresolved_active_common"
    assert "EVENT_DATE_MISMATCH" in result["reason_codes"]


def test_same_date_conflicting_events_fail_closed():
    result = classify_pending(row(), [evidence(), evidence(evidence_rcept_no="r2")])
    assert result["classification"] == "unresolved_active_common"
    assert "EVIDENCE_AMBIGUOUS" in result["reason_codes"]


@pytest.mark.skipif(not os.environ.get("POSTGRES_DATABASE_URL"), reason="requires configured PostgreSQL")
def test_real_cli_artifact_boundary_and_no_write(tmp_path):
    output = tmp_path / "price_jump_reuse.json"
    env = os.environ.copy()
    # config.py requires these names to be present, but this read-only test never calls an API.
    for key in ("DART_API_KEY", "KIS_APP_KEY"):
        env.setdefault(key, "test-only-placeholder")
    command = [sys.executable, str(ROOT / "scripts" / "audit_pending_price_jump_reuse.py"), "--output", str(output)]
    before = subprocess.run(command, cwd=ROOT, env=env, check=True, capture_output=True, text=True)
    report = json.loads(output.read_text())
    assert json.loads(before.stdout) == report
    assert report["writes"] == 0
    assert report["promotion_performed"] is False
    assert report["candidate_count"] == report["held_count"] + report["eligible_count"]
    assert all(r["return_usable_after"] == 0 for r in report["rows"])
