import json
from pathlib import Path

from scripts.ops.audit_ohlc_source_discrepancies_20261118 import audit, main


def row(code, day, stored, krx, **extra):
    out = {"stock_code": code, "date": day}
    out.update({f"stored_{k}": v for k, v in zip(("open", "high", "low", "close", "volume"), stored)})
    out.update({f"krx_{k}": v for k, v in zip(("open", "high", "low", "close", "volume"), krx)})
    out.update(extra)
    return out


def test_required_cases_are_fail_closed_and_stably_ordered():
    rows = [
        row("000002", "2015-06-15", (10.75, 11.75, 9.75, 10.75, 100), (10, 11, 9, 10, 100)),
        row("000001", "2015-06-14", (10, 10, 10, 10, 0), (0, 0, 0, 10, 0)),
        row("000003", "2026-11-17", (10, 11, 9, 10, 100), (10, 12, 9, 11, 100), kis_open=10, kis_high=11, kis_low=9, kis_close=10, kis_volume=100),
        row("000004", "2026-11-17", (10, 11, 9, 10, 100), (10, 11, 9, 20, 100), previous_close=10),
        row("000005", "2026-11-17", (None, 11, 9, 10, 100), (10, 11, 9, 10, 100)),
    ]
    result = audit(list(reversed(rows)))
    assert [(r["date"], r["stock_code"]) for r in result] == sorted((r["date"], r["stock_code"]) for r in result)
    by_code = {r["stock_code"]: r for r in result}
    assert by_code["000001"]["classification"] == "known_etf_adjustment"
    assert by_code["000002"]["classification"] == "unresolved"
    assert by_code["000003"]["classification"] == "unresolved"
    assert by_code["000004"]["classification"] == "unresolved"
    assert by_code["000005"]["classification"] == "invalid_incomplete"
    assert all(r["fail_closed"] for r in result)
    assert "date_sensitive_band_breach_without_action_evidence" in result[3]["reason_codes"]


def test_fractional_and_explicit_adjustment_evidence_are_separate_from_unresolved():
    fractional = row("000006", "2026-11-17", (10.75, 11.75, 9.75, 10.75, 100), (10, 11, 9, 10, 100))
    explicit = row("069500", "2026-11-17", (100, 101, 99, 100, 100), (100, 101, 99, 101, 100), instrument_kind="ETF")
    result = audit([fractional, explicit])
    assert result[0]["classification"] == "unresolved"
    assert result[1]["classification"] == "known_etf_adjustment"


def test_cli_artifact_boundary_has_zero_writes(tmp_path, capsys):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "report.json"
    source.write_text(json.dumps(row("000001", "2026-11-17", (10, 10, 10, 10, 1), (10, 10, 10, 10, 1))) + "\n", encoding="utf-8")
    assert main(["--input", str(source), "--output", str(output)]) == 0
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["db_write_statements"] == 0
    assert payload["rows"][0]["classification"] == "krx_confirmed"
    assert '"db_write_statements": 0' in capsys.readouterr().out
