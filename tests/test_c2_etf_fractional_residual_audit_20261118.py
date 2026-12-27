import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
CLI = ROOT / "scripts/review/audit_c2_etf_fractional_residual_20261118.py"


def run(tmp_path, candidates, metadata, evidence):
    tmp_path.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, data in (("c.json", candidates), ("m.json", metadata), ("e.json", evidence)):
        path = tmp_path / name
        path.write_text(json.dumps(data), encoding="utf-8")
        paths.append(path)
    out = tmp_path / "out.json"
    subprocess.run([sys.executable, str(CLI), "--candidates", str(paths[0]), "--metadata", str(paths[1]), "--krx-evidence", str(paths[2]), "--output", str(out)], check=True, cwd=ROOT, capture_output=True, text=True)
    return json.loads(out.read_text(encoding="utf-8"))


def test_metadata_exclusion(tmp_path):
    report = run(tmp_path, [{"stock_code": "069500", "date": "2026-11-17", "price": 100}], [{"stock_code": "069500", "stock_type": "ETF"}], [])
    assert report["rows"][0]["classification"] == "excluded"
    assert report["rows"][0]["reuse_status"] == "not_usable"


def test_missing_dated_krx_evidence_holds(tmp_path):
    report = run(tmp_path, [{"stock_code": "000001", "date": "2026-11-17", "price": 10}], [{"stock_code": "000001", "stock_type": "보통주"}], [])
    assert report["rows"][0]["reason_codes"] == ["dated_krx_evidence_missing"]


def test_matching_evidence_is_only_proposable(tmp_path):
    report = run(tmp_path, [{"stock_code": "000001", "date": "2026-11-17", "price": 10}], [{"stock_code": "000001", "stock_type": "COMMON"}], [{"stock_code": "000001", "date": "2026-11-17", "price": 10, "evidence_id": "krx-1", "adjustment_status": "confirmed", "basis": "original_price"}])
    assert report["rows"][0]["classification"] == "ordinary_equity_reuse_candidate"
    assert report["rows"][0]["reuse_status"] == "proposable_only"


def test_output_is_idempotent_and_six_candidates_are_inventory(tmp_path):
    candidates = [{"stock_code": f"00000{i}", "date": "2026-11-17", "price": i} for i in range(1, 7)]
    metadata = [{"stock_code": f"00000{i}", "stock_type": "COMMON"} for i in range(1, 7)]
    first = run(tmp_path / "a", candidates, metadata, [])
    second = run(tmp_path / "b", candidates, metadata, [])
    assert first == second
    assert first["candidate_count"] == 6
    assert all(row["reuse_status"] == "not_usable" for row in first["rows"])
