import csv
import json
import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(os.environ.get("UNCLASSIFIED_AUDIT_ROOT", Path(__file__).resolve().parents[1]))
SCRIPT = ROOT / "scripts" / "review" / "classify_unclassified_fields_20261006.py"


def _write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def _write_jsonl(path, rows):
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def _row(code, year, quarter, report_type, field, db, fnguide, naver=None, **extra):
    row = {
        "stock_code": code,
        "year": year,
        "quarter": quarter,
        "report_type": report_type,
        "field": field,
        "db_value": db,
        "fnguide_value": fnguide,
        "naver_value": naver,
    }
    row.update(extra)
    return row


def _dart(code, year, quarter, report_type, vals=None, vals_prev=None, ok=True):
    row = {
        "ok": ok,
        "code": code,
        "year": year,
        "q": quarter,
        "fs": report_type,
        "vals": vals or {},
    }
    if vals_prev is not None:
        row["vals_prev"] = vals_prev
    return row


def _run_cli(tmp_path, rows, dart_rows, config=None, *, dart_files=None,
             extra_args=(), output_name="out.csv"):
    verification = tmp_path / "verification.json"
    config_path = tmp_path / "config.json"
    output = tmp_path / output_name
    summary = tmp_path / "summary.json"
    _write_json(verification, rows)
    _write_json(config_path, config or {})
    if dart_files is None:
        dart_path = tmp_path / "dart.jsonl"
        _write_jsonl(dart_path, dart_rows)
        dart_files = [dart_path]
    args = [
        sys.executable,
        str(SCRIPT),
        "--verification-json", str(verification),
        "--config-json", str(config_path),
        "--output", str(output),
        "--summary-json", str(summary),
        "--forbid-db",
    ]
    for path in dart_files:
        args.extend(["--dart-jsonl", str(path)])
    args.extend(extra_args)
    proc = subprocess.run(
        args,
        cwd=ROOT,
        text=True,
        capture_output=True,
        env={**os.environ, "PYTHONHASHSEED": "0"},
    )
    return proc, output, summary, verification


def _read_rows(path):
    with path.open(newline="", encoding="utf-8") as handle:
        return {row["stock_code"]: row for row in csv.DictReader(handle)}


def _base_fixture():
    rows = [
        _row("000001", 2023, 0, "CFS", "revenue", 100_000_000, 200_000_000),
        _row("000002", 2023, 0, "CFS", "operating_profit", 100_000_000, 200_000_000),
        _row("000003", 2023, 0, "CFS", "net_income", 100_000_000, 200_000_000),
        _row("000004", 2023, 0, "CFS", "total_assets", 100_000_000, 100_000_000),
        _row("000005", 2023, 0, "OFS", "revenue", 100_000_000, 100_000_000),
        _row("000006", 2023, 0, "CFS", "capex", 1_000_000, 1_000_000_000),
        _row("000007", 2023, 1, "CFS", "investing_cf", 100_000_000, None),
        _row("000008", 2023, 2, "CFS", "financing_cf", None, 100_000_000),
        _row("000009", 2023, 4, "CFS", "revenue", 100_000_000, 100_000_000),
        _row("000010", 2023, 1, "CFS", "revenue", 100_000_000, 100_000_000),
        _row("000011", 2023, 0, "CFS", "revenue", 100_000_000, 100_000_000),
        _row("000012", 2023, 0, "CFS", "revenue", 100_000_000, 200_000_000, 900_000_000),
        _row("000013", 2023, 0, "OFS", "revenue", 200_000_000, 200_000_000),
        _row("000014", 2023, 0, "OFS", "net_income", 100_000_000, 100_000_000),
        _row("000015", 2023, 0, "CFS", "revenue", 100_000_000, 200_000_000),
        _row("000016", 2023, 0, "CFS", "revenue", 100_000_000, 200_000_000),
        _row("000017", 2023, 0, "CFS", "unknown_metric", 100_000_000, 100_000_000),
        _row("000018", 2023, 0, "CFS", "depreciation", 100_000_000, 100_000_000),
    ]
    dart = [
        _dart("000001", 2023, 0, "CFS", {"revenue": 200_000_000}),
        _dart("000002", 2023, 0, "CFS", {"operating_profit": 100_000_000}),
        _dart("000002", 2024, 0, "CFS", {"operating_profit": 300_000_000},
              {"operating_profit": 200_000_000}),
        _dart("000003", 2023, 0, "CFS", {"ni_parent": 100_000_000}),
        _dart("000005", 2023, 0, "CFS", {"revenue": 100_000_000}),
        _dart("000006", 2023, 0, "CFS", {"capex": 1_000_000_000}),
        _dart("000007", 2023, 1, "CFS", {"icf": 100_000_000}),
        _dart("000008", 2023, 2, "CFS", {"fcf": 100_000_000}),
        _dart("000009", 2023, 0, "CFS", {"revenue": 100_000_000}),
        _dart("000010", 2023, 0, "CFS", {"revenue": 100_000_000}),
        _dart("000011", 2023, 0, "CFS", {"revenue": 100_000_000}),
        _dart("000012", 2023, 0, "CFS", {"revenue": 200_000_000}),
        _dart("000013", 2023, 0, "CFS", {"revenue": 100_000_000}),
        _dart("000013", 2023, 0, "OFS", {"revenue": 200_000_000}),
        _dart("000014", 2023, 0, "OFS", {"ni_total": 100_000_000}),
        _dart("000015", 2023, 0, "CFS", {"revenue": 200_000_000}),
        _dart("000015", 2023, 0, "CFS", {"revenue": 200_000_000}),
        _dart("000016", 2023, 0, "CFS", {"revenue": 300_000_000}),
        _dart("000016", 2023, 0, "CFS", {"revenue": 400_000_000}),
        _dart("000018", 2023, 0, "CFS", {"depreciation": 100_000_000}),
    ]
    config = {"fiscal_month": {"000011": "03"}}
    return rows, dart, config


def test_cli_classifies_every_evidence_case_with_reason_codes(tmp_path):
    rows, dart, config = _base_fixture()
    proc, output, summary_path, _ = _run_cli(tmp_path, rows, dart, config)
    assert proc.returncode == 0, proc.stderr
    result = _read_rows(output)
    summary = json.loads(summary_path.read_text(encoding="utf-8"))

    expected = {
        "000001": ("db_error_evidence", "classified"),
        "000002": ("restatement_evidence", "classified"),
        "000003": ("definition_mismatch", "classified"),
        "000004": ("missing_dart_evidence", "insufficient_evidence"),
        "000005": ("missing_dart_fs_mismatch", "insufficient_evidence"),
        "000006": ("unit_scale_mismatch", "insufficient_evidence"),
        "000007": ("missing_fnguide_evidence", "insufficient_evidence"),
        "000008": ("missing_db_evidence", "insufficient_evidence"),
        "000009": ("derived_period_no_evidence", "insufficient_evidence"),
        "000010": ("missing_dart_period_mismatch", "insufficient_evidence"),
        "000011": ("fiscal_calendar_mismatch", "insufficient_evidence"),
        "000012": ("source_disagreement_naver", "disagreement"),
        "000013": ("already_consistent", "classified"),
        "000014": ("definition_account_basis", "classified"),
        "000015": ("db_error_evidence", "classified"),
        "000016": ("duplicate_dart_conflict", "insufficient_evidence"),
        "000017": ("unsupported_field", "insufficient_evidence"),
        "000018": ("already_consistent", "classified"),
    }
    for code, (reason, status) in expected.items():
        assert result[code]["primary_reason_code"] == reason, code
        assert result[code]["status"] == status, code
        assert result[code]["reason_codes"].split(";")[0] == reason, code
        assert result[code]["candidate_action"] == "none" or (
            result[code]["candidate_action"].endswith("_for_review")
        )

    assert result["000001"]["candidate_action"] == "db_value_candidate_for_review"
    assert result["000002"]["dart_restated_value"] == "200000000.0"
    assert result["000002"]["dart_restated_from_year"] == "2024"
    assert result["000003"]["candidate_action"] == "definition_candidate_for_review"
    assert result["000006"]["unit_scale_ratio"] == "1000.0"
    assert result["000007"]["status"] == "insufficient_evidence"
    assert result["000013"]["dart_value"] == "200000000.0"
    assert result["000014"]["dart_account"] == "ni_total"
    assert summary["db_writes"] == 0 and summary["read_only"] is True
    assert summary["counts"]["db_error_evidence"] == 2


def test_cfs_ofs_and_period_labels_are_preserved(tmp_path):
    rows, dart, config = _base_fixture()
    proc, output, _, _ = _run_cli(tmp_path, rows, dart, config)
    assert proc.returncode == 0, proc.stderr
    result = _read_rows(output)
    assert result["000005"]["report_type"] == "OFS"
    assert "available=CFS" in result["000005"]["fs_basis"]
    assert result["000013"]["report_type"] == "OFS"
    assert result["000009"]["period_label"] == "DERIVED_Q4"
    assert result["000010"]["period_label"] == "Q1"
    assert result["000002"]["period_label"] == "FY"
    assert result["000006"]["unit_label"] == "KRW"


def test_duplicate_inputs_are_deterministic_and_conflicts_fail_closed(tmp_path):
    rows, dart, config = _base_fixture()
    proc, output, summary_path, _ = _run_cli(tmp_path, rows, dart, config)
    assert proc.returncode == 0, proc.stderr
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["duplicates"]["dart_duplicate_identical"] == 1
    assert summary["duplicates"]["dart_conflicting_keys"] == 1
    assert _read_rows(output)["000015"]["primary_reason_code"] == "db_error_evidence"
    assert _read_rows(output)["000016"]["primary_reason_code"] == "duplicate_dart_conflict"

    identical = [
        _row("000020", 2023, 0, "CFS", "revenue", 100_000_000, 100_000_000),
        _row("000020", 2023, 0, "CFS", "revenue", 100_000_000, 100_000_000),
    ]
    proc, _, summary_path, _ = _run_cli(
        tmp_path, identical, [_dart("000020", 2023, 0, "CFS", {"revenue": 100_000_000})],
        output_name="identical.csv",
    )
    assert proc.returncode == 0, proc.stderr
    assert json.loads(summary_path.read_text(encoding="utf-8"))["duplicates"]["verification_identical"] == 1

    conflicting = [
        _row("000021", 2023, 0, "CFS", "revenue", 100_000_000, 100_000_000),
        _row("000021", 2023, 0, "CFS", "revenue", 200_000_000, 100_000_000),
    ]
    proc, output, _, _ = _run_cli(
        tmp_path, conflicting, [_dart("000021", 2023, 0, "CFS", {"revenue": 100_000_000})],
        output_name="conflicting.csv",
    )
    assert proc.returncode == 2
    assert "conflicting duplicate verification rows" in proc.stderr
    assert not output.exists()


def test_output_is_byte_stable_under_input_reordering(tmp_path):
    rows, dart, config = _base_fixture()
    dir_a = tmp_path / "a"
    dir_b = tmp_path / "b"
    dir_a.mkdir()
    dir_b.mkdir()
    proc_a, output_a, summary_a, verification_a = _run_cli(dir_a, rows, dart, config)
    proc_b, output_b, summary_b, verification_b = _run_cli(
        dir_b, list(reversed(rows)), list(reversed(dart)), config
    )
    assert proc_a.returncode == proc_b.returncode == 0
    assert output_a.read_bytes() == output_b.read_bytes()
    assert summary_a.read_bytes() == summary_b.read_bytes()
    assert proc_a.stdout == proc_b.stdout
    assert verification_a.read_bytes() != verification_b.read_bytes()


def test_fixture_mode_is_read_only_and_apply_is_rejected(tmp_path):
    rows, dart, config = _base_fixture()
    proc, output, summary_path, verification = _run_cli(tmp_path, rows, dart, config)
    assert proc.returncode == 0, proc.stderr
    assert verification.exists() and output.exists()
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["db_writes"] == 0
    assert summary["read_only"] is True

    before = verification.read_bytes()
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--apply", "--output", str(tmp_path / "apply.csv")],
        cwd=ROOT,
        text=True,
        capture_output=True,
    )
    assert proc.returncode == 2
    assert "--apply is permanently disabled" in proc.stderr
    assert not (tmp_path / "apply.csv").exists()
    assert verification.read_bytes() == before

    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--forbid-db", "--output", str(tmp_path / "db.csv")],
        cwd=ROOT,
        text=True,
        capture_output=True,
    )
    assert proc.returncode == 2
    assert "--forbid-db refused" in proc.stderr
    assert not (tmp_path / "db.csv").exists()


def test_source_precedence_is_explicit_and_lower_conflict_is_surfaced(tmp_path):
    rows = [_row("000030", 2023, 0, "OFS", "revenue", 200_000_000, 200_000_000)]
    full = tmp_path / "dart_cf_full.jsonl"
    extra = tmp_path / "dart_cf_ofs_extra.jsonl"
    _write_jsonl(full, [_dart("000030", 2023, 0, "OFS", {"revenue": 100_000_000})])
    _write_jsonl(extra, [_dart("000030", 2023, 0, "OFS", {"revenue": 200_000_000})])
    proc, output, summary_path, _ = _run_cli(
        tmp_path, rows, [], {}, dart_files=[full, extra], output_name="precedence.csv"
    )
    assert proc.returncode == 0, proc.stderr
    row = _read_rows(output)["000030"]
    assert row["dart_value"] == "200000000.0"
    assert row["primary_reason_code"] == "already_consistent"
    assert "source_precedence_conflict" in row["reason_codes"].split(";")
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["duplicates"]["dart_lower_priority_conflicts"] == 1
