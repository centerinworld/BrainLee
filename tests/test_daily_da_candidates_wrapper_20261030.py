from pathlib import Path


def test_daily_wrapper_is_dry_run_only():
    p = Path(__file__).parents[1] / "scripts/review/daily_da_candidates_wrapper_20261030.sh"
    s = p.read_text(encoding="utf-8")
    assert 'apply\\\":false' in s
    assert "apply_da_fnguide_quarterly_20261030.py ||" in s
    assert "--apply" not in s


def test_0400_readback_is_wired_to_daily_path():
    root = Path(__file__).parents[1]
    wrapper = (root / "scripts/review/daily_da_candidates_wrapper_20261030.sh").read_text(encoding="utf-8")
    recollect = (root / "scripts/review/daily_numeric_recollect.sh").read_text(encoding="utf-8")
    assert "readback_da_0400_path_20261102.py" in wrapper
    assert "daily_da_candidates_wrapper_20261030.sh" in recollect


def test_applier_dry_run_empty_input_is_noop(tmp_path):
    import json, subprocess, sys
    root = Path(__file__).parents[1]
    cand = tmp_path / "gated.json"
    cand.write_text(json.dumps({"rows": []}), encoding="utf-8")
    r = subprocess.run([sys.executable, str(root / "scripts/review/apply_da_fnguide_quarterly_20261030.py"), "--candidate", str(cand)],
                       cwd=root, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout.strip().splitlines()[-1])["db_writes"] == 0
    r2 = subprocess.run([sys.executable, str(root / "scripts/review/apply_da_fnguide_quarterly_20261030.py"), "--candidate", str(cand), "--apply", "--claude-pass-ref", "x"],
                        cwd=root, capture_output=True, text=True, timeout=60)
    assert r2.returncode != 0 and "EMPTY_INPUT" in r2.stderr
