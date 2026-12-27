import json
import subprocess
from pathlib import Path

from scripts.review.inventory_fiscal_scope_20261118 import build_inventory


def test_all_classes_duplicate_conflict_and_order():
    targets = [
        {"stock_code": "000006", "stock_name": "reit", "fiscal_period": "REIT_6M"},
        {"stock_code": "000005", "stock_name": "preferred"},
        {"stock_code": "000004", "stock_name": "conflict"},
        {"stock_code": "000003", "stock_name": "missing"},
        {"stock_code": "000002", "stock_name": "june"},
        {"stock_code": "000001", "stock_name": "dec"},
    ]
    records = [
        {"stock_code": "000001", "status": "SAVED", "acc_mt": "12", "corp_code": "1"},
        {"stock_code": "000002", "status": "SAVED", "acc_mt": "06", "corp_code": "2"},
        {"stock_code": "000004", "status": "SAVED", "acc_mt": "12"},
        {"stock_code": "000004", "status": "SAVED", "acc_mt": "06"},
        {"stock_code": "000005", "status": "DUPLICATE_CORP", "primary_stock_code": "000001"},
    ]
    out = build_inventory(targets, records)
    assert [r["stock_code"] for r in out["symbols"]] == ["000001", "000002", "000003", "000004", "000005", "000006"]
    assert [r["classification"] for r in out["symbols"]] == ["DECEMBER", "NON_DECEMBER", "UNAVAILABLE", "CONFLICT", "PREFERRED_INHERIT", "REIT_6M"]
    assert out["db_writes"] == 0 and sum(out["counts"].values()) == 6
    assert out["apply_ready_candidates"] == []
    assert {"field", "issuer", "period", "scope", "source_status", "reason_code", "row_id"} <= set(out["symbols"][0])
    assert all(r["candidate_action"] == "HOLD" and r["apply_ready"] is False for r in out["symbols"])


def test_cli_resume_is_deterministic_and_zero_write(tmp_path):
    root = Path(__file__).resolve().parents[1]
    targets = tmp_path / "targets.json"
    checkpoint = tmp_path / "checkpoint.jsonl"
    output = tmp_path / "report.json"
    csv_output = tmp_path / "report.csv"
    targets.write_text(json.dumps([{"stock_code": "000002", "stock_name": "b"}, {"stock_code": "000001", "stock_name": "a"}]), encoding="utf-8")
    checkpoint.write_text(json.dumps({"stock_code": "000001", "status": "SAVED", "acc_mt": "12", "corp_code": "00000001"}) + "\n", encoding="utf-8")
    cmd = ["/Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python", str(root / "scripts/review/inventory_fiscal_scope_20261118.py"), "--targets-json", str(targets), "--checkpoint", str(checkpoint), "--output", str(output), "--csv-output", str(csv_output)]
    first = subprocess.run(cmd, capture_output=True, text=True, check=True)
    before = output.read_bytes()
    second = subprocess.run(cmd, capture_output=True, text=True, check=True)
    assert before == output.read_bytes()
    csv_before = csv_output.read_bytes()
    assert csv_before == csv_output.read_bytes()
    assert all(not line.endswith((b" ", b"\t", b"\r")) for line in before.splitlines())
    assert all(not line.endswith((b" ", b"\t", b"\r")) for line in csv_before.splitlines())
    assert json.loads(first.stdout)["db_writes"] == 0 == json.loads(second.stdout)["db_writes"]
    assert "crtfc_key" not in first.stdout and "DUMMY" not in first.stdout


def test_resume_flag_and_duplicate_targets_are_byte_stable(tmp_path):
    root = Path(__file__).resolve().parents[1]
    targets = tmp_path / "targets.json"
    checkpoint = tmp_path / "checkpoint.jsonl"
    output = tmp_path / "report.json"
    targets.write_text(json.dumps([{"stock_code": "1", "stock_name": "a"}, {"stock_code": "000001", "stock_name": "a"}]), encoding="utf-8")
    checkpoint.write_text(json.dumps({"stock_code": "000001", "status": "SAVED", "acc_mt": "12"}) + "\n", encoding="utf-8")
    cmd = ["/Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python", str(root / "scripts/review/inventory_fiscal_scope_20261118.py"), "--targets-json", str(targets), "--checkpoint", str(checkpoint), "--output", str(output), "--resume"]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    first = output.read_bytes()
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    assert first == output.read_bytes()
    assert len(json.loads(first)["symbols"]) == 1


def test_conflicting_and_malformed_evidence_fail_closed():
    out = build_inventory(
        [{"stock_code": "000001", "stock_name": "x"}],
        [{"stock_code": "000001", "status": "SAVED", "acc_mt": "12"}],
        checkpoint_errors=["line:2:malformed_json"],
    )
    assert out["symbols"][0]["classification"] == "UNAVAILABLE"
    assert out["symbols"][0]["evidence_class"] == "evidence_missing"
    assert out["db_writes"] == 0


def test_malformed_and_stale_checkpoint_fail_closed():
    out = build_inventory(
        [{"stock_code": "000001", "stock_name": "x"}, {"stock_code": "000002", "stock_name": "y"}],
        [{"stock_code": "000001", "status": "ERROR", "reason": "transport"}, {"stock_code": "000002", "status": "SAVED", "acc_mt": "13"}],
        checkpoint_errors=["line:3:malformed_json"],
    )
    assert all(r["classification"] == "UNAVAILABLE" for r in out["symbols"])
    assert out["checkpoint_errors"] == ["line:3:malformed_json"]

def test_definition_conflict_is_never_apply_ready():
    out = build_inventory([{"stock_code": "1", "field": "revenue", "period": "2025Q4", "scope": "CFS"}], [{"stock_code": "000001", "status": "SAVED", "acc_mt": "12"}, {"stock_code": "000001", "status": "SAVED", "acc_mt": "06"}])
    row = out["symbols"][0]
    assert row["evidence_class"] == "definition_conflict" and row["source_status"] == "conflict"
    assert row["apply_ready"] is False and out["apply_ready_candidates"] == []

def test_identity_is_stable():
    a = build_inventory([{"stock_code": "1", "field": "eps", "period": "2025Q4", "scope": "OFS"}], [])
    b = build_inventory([{"scope": "OFS", "period": "2025Q4", "field": "eps", "stock_code": "000001"}], [])
    assert a["symbols"][0]["row_id"] == b["symbols"][0]["row_id"]


def test_cli_malformed_and_conflicting_evidence_is_fail_closed_and_read_only(tmp_path):
    root = Path(__file__).resolve().parents[1]
    targets = tmp_path / "targets.json"
    checkpoint = tmp_path / "checkpoint.jsonl"
    output = tmp_path / "report.json"
    csv_output = tmp_path / "report.csv"
    targets.write_text(json.dumps([
        {"stock_code": "000001", "stock_name": "conflict"},
        {"stock_code": "000002", "stock_name": "stale"},
    ]), encoding="utf-8")
    checkpoint.write_text(
        json.dumps({"stock_code": "000001", "status": "SAVED", "acc_mt": "12"}) + "\n"
        + json.dumps({"stock_code": "000001", "status": "SAVED", "acc_mt": "06"}) + "\n"
        + json.dumps({"stock_code": "000002", "status": "IN_PROGRESS"}) + "\n"
        + "not-json\n",
        encoding="utf-8",
    )
    cmd = [
        "/Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python",
        str(root / "scripts/review/inventory_fiscal_scope_20261118.py"),
        "--targets-json", str(targets), "--checkpoint", str(checkpoint),
        "--output", str(output), "--csv-output", str(csv_output), "--resume",
    ]
    first = subprocess.run(cmd, capture_output=True, text=True, check=True)
    json_bytes, csv_bytes = output.read_bytes(), csv_output.read_bytes()
    second = subprocess.run(cmd, capture_output=True, text=True, check=True)
    report = json.loads(json_bytes)
    assert json_bytes == output.read_bytes() and csv_bytes == csv_output.read_bytes()
    assert [r["classification"] for r in report["symbols"]] == ["CONFLICT", "UNAVAILABLE"]
    assert report["checkpoint_errors"] == ["line:4:malformed_json"]
    assert report["db_writes"] == 0 == json.loads(second.stdout)["db_writes"]
    assert all(not line.endswith((b" ", b"\t", b"\r")) for line in json_bytes.splitlines())
    assert all(not line.endswith((b" ", b"\t", b"\r")) for line in csv_bytes.splitlines())
