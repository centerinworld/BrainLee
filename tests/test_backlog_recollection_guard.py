from __future__ import annotations

import copy

import pytest

from collectors.dart_backlog_collector import (
    BACKLOG_RECOLLECT_BATCH_CAP,
    build_backlog_recollection_manifest,
    validate_backlog_recollection_manifest,
)
import collectors.dart_backlog_collector as collector


def _disclosure(code: str, year: int, quarter: int, rcept: str) -> dict:
    return {
        "stock_code": code,
        "fiscal_year": year,
        "fiscal_quarter": quarter,
        "report_type": "CFS",
        "rcept_no": rcept,
        "report_nm": f"{year}.{quarter} 분기보고서",
        "rcept_dt": f"{year + (quarter == 4):04d}0101",
    }


def _existing(code: str, year: int, quarter: int, version: str | None, confidence: float) -> dict:
    return {
        "stock_code": code,
        "fiscal_year": year,
        "fiscal_quarter": quarter,
        "report_type": "CFS",
        "parser_version": version,
        "backlog_confidence": confidence,
    }


def test_partitioning_excludes_intentional_v4_quarantine_and_keeps_reason():
    manifest = build_backlog_recollection_manifest(
        [_disclosure("000001", 2024, 4, "legacy"), _disclosure("000002", 2024, 4, "quarantined")],
        [_existing("000001", 2024, 4, "backlog_v3", 0), _existing("000002", 2024, 4, "backlog_v4", 0)],
        batch_limit=10,
    )
    assert [row["stock_code"] for row in manifest["candidates"]] == ["000001"]
    assert manifest["candidates"][0]["reason"] == "legacy_v3_confidence_zero"
    assert {tuple(row["business_key"]) for row in manifest["excluded"]} == {("000002", 2024, 4, "CFS")}
    assert manifest["db_writes"] == 0


def test_resume_is_stable_and_bounded():
    rows = [_disclosure("000001", 2024, 1, "a"), _disclosure("000002", 2024, 1, "b")]
    first = build_backlog_recollection_manifest(rows, [], batch_limit=1)
    second = build_backlog_recollection_manifest(rows, [], batch_limit=1, cursor=first["next_cursor"])
    assert first["next_cursor"] != second["next_cursor"]
    assert first["source_snapshot_hash"] == second["source_snapshot_hash"]
    assert len(first["candidates"]) == len(second["candidates"]) == 1


def test_guard_rejects_stale_duplicate_source_less_and_over_cap():
    base = build_backlog_recollection_manifest([_disclosure("000001", 2024, 1, "a")], [], batch_limit=1)
    validate_backlog_recollection_manifest(base)

    stale = copy.deepcopy(base)
    stale["source_snapshot_hash"] = "stale"
    with pytest.raises(ValueError, match="stale"):
        validate_backlog_recollection_manifest(stale, current_manifest=base)

    duplicate = copy.deepcopy(base)
    duplicate["candidates"].append(copy.deepcopy(duplicate["candidates"][0]))
    with pytest.raises(ValueError, match="candidate count"):
        validate_backlog_recollection_manifest(duplicate)

    source_less = copy.deepcopy(base)
    source_less["candidates"][0]["source_disclosure_key"] = ""
    with pytest.raises(ValueError, match="source identity"):
        validate_backlog_recollection_manifest(source_less)

    over_cap = copy.deepcopy(base)
    over_cap["batch_limit"] = BACKLOG_RECOLLECT_BATCH_CAP + 1
    with pytest.raises(ValueError, match="batch cap"):
        validate_backlog_recollection_manifest(over_cap)


def test_manifest_replay_cannot_reintroduce_v4_quarantine():
    manifest = build_backlog_recollection_manifest(
        [_disclosure("000002", 2024, 4, "quarantined")],
        [_existing("000002", 2024, 4, "backlog_v4", 0)],
        batch_limit=1,
    )
    assert manifest["candidates"] == []
    replay = copy.deepcopy(manifest)
    replay["candidates"] = [{"candidate_id": "x", "stock_code": "000002", "fiscal_year": 2024,
                              "fiscal_quarter": 4, "report_type": "CFS", "rcept_no": "quarantined",
                              "source_disclosure_key": "quarantined", "existing_parser_version": "backlog_v4"}]
    with pytest.raises(ValueError, match="v4 quarantine"):
        validate_backlog_recollection_manifest(replay)


def test_guard_rejects_tampered_candidate_or_manifest_identity():
    base = build_backlog_recollection_manifest([_disclosure("000001", 2024, 1, "a")], [], batch_limit=1)

    candidate_id = copy.deepcopy(base)
    candidate_id["candidates"][0]["candidate_id"] = "tampered"
    with pytest.raises(ValueError, match="candidate id"):
        validate_backlog_recollection_manifest(candidate_id)

    manifest_id = copy.deepcopy(base)
    manifest_id["manifest_id"] = "tampered"
    with pytest.raises(ValueError, match="manifest id"):
        validate_backlog_recollection_manifest(manifest_id)


def test_real_cli_plan_boundary_uses_fixture_inputs_and_writes_no_db(monkeypatch):
    rows = [_disclosure("000002", 2024, 1, "b"), _disclosure("000001", 2024, 1, "a")]
    existing = []
    calls = {"read": 0}

    def fixture_inputs(year_from, year_to, report_type):
        calls["read"] += 1
        assert (year_from, year_to, report_type) == (2024, 2024, "CFS")
        return rows, existing

    monkeypatch.setattr(collector, "_read_backlog_recollection_inputs", fixture_inputs)
    out = __import__("pathlib").Path("codex_tmp_c15_cli_manifest.json")
    try:
        with pytest.raises(SystemExit) as exit_info:
            collector.main(["--plan", "--year-from", "2024", "--year-to", "2024",
                            "--batch-limit", "1", "--manifest-out", str(out)])
        assert exit_info.value.code == 0
        manifest = __import__("json").loads(out.read_text(encoding="utf-8"))
    finally:
        out.unlink(missing_ok=True)
    assert calls["read"] == 1
    assert len(manifest["candidates"]) == 1
    assert manifest["candidates"][0]["stock_code"] == "000001"
    assert manifest["db_writes"] == 0
    validate_backlog_recollection_manifest(manifest)
