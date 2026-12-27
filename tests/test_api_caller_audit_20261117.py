import hashlib
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import api_rate_limiter as limiter_mod


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_wait_audit_follows_patched_state_and_default_caller(tmp_path, monkeypatch):
    repo_audit = Path(__file__).parents[1] / "research_outputs" / "api_caller_audit"
    before = {p: _sha(p) for p in repo_audit.glob("*.jsonl")} if repo_audit.exists() else {}
    state_file = tmp_path / "quota.json"
    monkeypatch.setattr(limiter_mod, "_STATE_FILE", state_file)
    monkeypatch.setattr(limiter_mod, "_STATE_LOCK_FILE", tmp_path / "quota.json.lock")
    monkeypatch.setitem(limiter_mod._API_CONFIG, "FNGUIDE", {
        "min_interval": 0.0, "jitter": 0.0, "daily_limit": 5,
        "warn_at": 0.8, "cooldown": 1, "max_retries": 0,
    })
    assert limiter_mod.ApiRateLimiter().wait("FNGUIDE") is True
    audit = tmp_path / "research_outputs" / "api_caller_audit" / f"{date.today():%Y-%m-%d}.jsonl"
    row = json.loads(audit.read_text().splitlines()[0])
    assert "test_api_caller_audit_20261117" in row["caller"]
    assert row["caller"] != "pytest"
    after = {p: _sha(p) for p in repo_audit.glob("*.jsonl")} if repo_audit.exists() else {}
    assert after == before


def test_explicit_caller_remains_unchanged(tmp_path, monkeypatch):
    monkeypatch.setattr(limiter_mod, "_STATE_FILE", tmp_path / "quota.json")
    monkeypatch.setattr(limiter_mod, "_STATE_LOCK_FILE", tmp_path / "quota.json.lock")
    monkeypatch.setitem(limiter_mod._API_CONFIG, "FNGUIDE", {
        "min_interval": 0.0, "jitter": 0.0, "daily_limit": 5,
        "warn_at": 0.8, "cooldown": 1, "max_retries": 0,
    })
    limiter_mod.ApiRateLimiter().wait("FNGUIDE", caller="sample.py")
    state = json.loads((tmp_path / "quota.json").read_text())
    assert state["FNGUIDE"]["callers"] == {"sample.py": 1}


def test_summary_cli_counts_and_reports_malformed(tmp_path):
    day = date.today().isoformat()
    audit_dir = tmp_path / "audit"
    audit_dir.mkdir()
    rows = [
        {"ts": f"{day}T01:00:00", "api": "DART", "caller": "a:one", "quota_key": "KEY1"},
        {"ts": f"{day}T02:00:00", "api": "DART", "caller": "a:one", "quota_key": "KEY1"},
        {"ts": f"{day}T03:00:00", "api": "FNGUIDE", "caller": "b:two", "quota_key": "UNASSIGNED"},
    ]
    (audit_dir / f"{day}.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\nnot-json\n")
    cli = Path("scripts/ops/api_caller_audit_summary.py")
    result = subprocess.run([sys.executable, str(cli), "--dir", str(audit_dir), "--date", day, "--json"], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["api_caller_counts"] == {"DART|a:one": 2, "FNGUIDE|b:two": 1}
    assert payload["dart_quota_key_counts"] == {"KEY1": 2}
    assert payload["malformed_lines"] == 1
    assert payload["first_ts"].endswith("01:00:00") and payload["last_ts"].endswith("03:00:00")

    missing = subprocess.run([sys.executable, str(cli), "--dir", str(audit_dir), "--date", "2099-01-01"], text=True, capture_output=True)
    assert missing.returncode == 2
