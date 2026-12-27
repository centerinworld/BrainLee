import gzip, hashlib, json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path("scripts/review/reconstruct_pit_dryrun_20261030.py")


def fixture(tmp_path, status="incomplete"):
    source = tmp_path / "src" / "000001"
    source.mkdir(parents=True)
    path = source / "2024_0_CFS.json.gz"
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write('{"ok": true}\n{"ok": true}\n')
    raw_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    source_hash = hashlib.sha256(f"000001/2024_0_CFS.json.gz\t{raw_hash}\t{path.stat().st_size}\t2".encode()).hexdigest()
    evidence = tmp_path / "evidence.json"
    covered = "2024-12-31" if status == "complete" else "2024-06-30"
    evidence.write_text(json.dumps({"snapshot_boundary": "2024-12-31", "status": status, "watermark": {
        "snapshot_boundary": "2024-12-31", "source_hash": source_hash, "source_row_count": 2,
        "covered_through": covered, "complete": status == "complete"}}))
    return source.parent, evidence

def run(source, evidence, *args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], text=True,
                          capture_output=True, check=False)


def test_real_cli_dry_run_is_deterministic_and_read_only(tmp_path):
    source, evidence = fixture(tmp_path)
    first = run(source, evidence, "--snapshot-boundary", "2024-12-31", "--source-dir", str(source), "--completion-evidence", str(evidence))
    second = run(source, evidence, "--snapshot-boundary", "2024-12-31", "--source-dir", str(source), "--completion-evidence", str(evidence))
    assert first.returncode == second.returncode == 0
    assert first.stdout == second.stdout
    payload = json.loads(first.stdout)
    assert payload["mode"] == "dry-run"
    assert payload["db_writes"] == payload["network_calls"] == 0
    assert payload["writable_db_connection"] is False
    manifest = tmp_path / "manifest.json"
    saved = run(source, evidence, "--snapshot-boundary", "2024-12-31", "--source-dir", str(source), "--completion-evidence", str(evidence), "--manifest", str(manifest))
    assert saved.returncode == 0
    assert manifest.read_text() == saved.stdout


def test_real_cli_apply_rejects_missing_malformed_and_unknown_refs(tmp_path):
    source, evidence = fixture(tmp_path)
    for ref_args in ((), ("--approval-ref", "bad ref"), ("--approval-ref", "unknown-ref")):
        result = run(source, evidence, "--snapshot-boundary", "2024-12-31", "--source-dir", str(source), "--completion-evidence", str(evidence), "--apply", *ref_args)
        assert result.returncode != 0
        assert "FAIL-CLOSED" in result.stderr

def test_changed_input_and_stale_or_ambiguous_evidence_fail_closed(tmp_path):
    source, evidence = fixture(tmp_path)
    manifest = tmp_path / "manifest.json"
    ok = run(source, evidence, "--snapshot-boundary", "2024-12-31", "--source-dir", str(source), "--completion-evidence", str(evidence), "--manifest", str(manifest))
    assert ok.returncode == 0
    with gzip.open(source / "000001" / "2024_0_CFS.json.gz", "wt", encoding="utf-8") as f:
        f.write('{"changed": true}\n')
    changed = run(source, evidence, "--snapshot-boundary", "2024-12-31", "--source-dir", str(source), "--completion-evidence", str(evidence), "--manifest", str(manifest))
    assert changed.returncode and "source hash mismatch" in changed.stderr
    evidence.write_text(json.dumps({"snapshot_boundary": "2024-12-31", "status": "complete", "watermark": {"snapshot_boundary": "2024-12-31", "source_hash": "0" * 64, "source_row_count": 1, "covered_through": "2024-06-30", "complete": True}}))
    stale = run(source, evidence, "--snapshot-boundary", "2024-12-31", "--source-dir", str(source), "--completion-evidence", str(evidence))
    assert stale.returncode and "completion" in stale.stderr
