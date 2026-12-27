import json
from datetime import date

import api_rate_limiter as limiter_mod


def test_fnguide_quota_is_shared_across_limiter_instances(tmp_path, monkeypatch):
    state_file = tmp_path / "quota.json"
    lock_file = tmp_path / "quota.json.lock"
    monkeypatch.setattr(limiter_mod, "_STATE_FILE", state_file)
    monkeypatch.setattr(limiter_mod, "_STATE_LOCK_FILE", lock_file)
    monkeypatch.setitem(
        limiter_mod._API_CONFIG,
        "FNGUIDE",
        {
            "min_interval": 0.0,
            "jitter": 0.0,
            "daily_limit": 2,
            "warn_at": 0.8,
            "cooldown": 1,
            "max_retries": 0,
        },
    )

    first = limiter_mod.ApiRateLimiter()
    second = limiter_mod.ApiRateLimiter()

    assert first.wait("FNGUIDE") is True
    assert second.wait("FNGUIDE") is True
    assert first.wait("FNGUIDE") is False

    state = json.loads(state_file.read_text())
    assert state["FNGUIDE"]["today"] == date.today().isoformat()
    assert state["FNGUIDE"]["count_today"] == 2


def test_fnguide_blocks_when_shared_counter_is_already_over_limit(tmp_path, monkeypatch):
    state_file = tmp_path / "quota.json"
    lock_file = tmp_path / "quota.json.lock"
    monkeypatch.setattr(limiter_mod, "_STATE_FILE", state_file)
    monkeypatch.setattr(limiter_mod, "_STATE_LOCK_FILE", lock_file)
    monkeypatch.setitem(limiter_mod._API_CONFIG, "FNGUIDE", {
        "min_interval": 0.0, "jitter": 0.0, "daily_limit": 2,
        "warn_at": 0.8, "cooldown": 1, "max_retries": 0,
    })
    state_file.write_text(json.dumps({"FNGUIDE": {
        "today": date.today().isoformat(), "count_today": 3,
        "blocked_until": 0.0, "last_call": 0.0, "callers": {}
    }}))
    assert limiter_mod.ApiRateLimiter().wait("FNGUIDE") is False


def test_fnguide_quota_records_caller_counts(tmp_path, monkeypatch):
    state_file = tmp_path / "quota.json"
    lock_file = tmp_path / "quota.json.lock"
    monkeypatch.setattr(limiter_mod, "_STATE_FILE", state_file)
    monkeypatch.setattr(limiter_mod, "_STATE_LOCK_FILE", lock_file)
    monkeypatch.setitem(limiter_mod._API_CONFIG, "FNGUIDE", {
        "min_interval": 0.0, "jitter": 0.0, "daily_limit": 10,
        "warn_at": 0.8, "cooldown": 1, "max_retries": 0,
    })
    limiter = limiter_mod.ApiRateLimiter()
    assert limiter.wait("FNGUIDE", caller="sample.py")
    assert limiter.wait("FNGUIDE", caller="sample.py")
    assert limiter.wait("FNGUIDE", caller="daily_job.sh")
    state = json.loads(state_file.read_text())
    assert state["FNGUIDE"]["callers"] == {"sample.py": 2, "daily_job.sh": 1}


def test_q2_resume_script_has_completion_short_circuit_and_result_contract():
    script = (
        __import__("pathlib").Path(
            "scripts/ops/run_fnguide_2026q2_resume.sh"
        ).read_text()
    )
    assert "if [[ \"$before\" == \"0\" ]]" in script
    assert "verification=skipped ttm_dryrun=skipped" in script
    assert "launchctl bootout" in script
    assert "snapshot_db_writes=" in script
    assert "financial_data_writes=0" in script
