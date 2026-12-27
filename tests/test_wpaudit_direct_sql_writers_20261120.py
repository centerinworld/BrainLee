from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_manual_writers_have_fail_closed_approval_guard():
    names = (
        "apply_ofs_insert_20261030.py",
        "apply_q2_mismatch_fix_20261030.py",
        "apply_r1_rounded_to_dart_20261029.py",
        "apply_roe_repair_candidates_20261018.py",
        "apply_sessionA_isbs_v5_20261103.py",
        "apply_total_shares_v16_20261104.py",
    )
    for name in names:
        source = (ROOT / "scripts" / "review" / name).read_text()
        assert "_wpaudit_guard import require_approval" in source
        assert "require_approval(" in source
        assert "--approval-ref" in source


def test_guard_rejects_apply_without_reference():
    import importlib.util

    path = ROOT / "scripts" / "review" / "_wpaudit_guard.py"
    spec = importlib.util.spec_from_file_location("wpaudit_guard", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        module.require_approval(True, None)
    except SystemExit as exc:
        assert "--approval-ref" in str(exc)
    else:
        raise AssertionError("missing approval was accepted")


def _run_cli(path, *args):
    import subprocess
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    env = {"PATH": "/usr/bin:/bin", "DART_API_KEY": "x", "KIS_APP_KEY": "x", "KIS_APP_SECRET": "x", "KIS_ACCOUNT_NO": "x",
           "TELEGRAM_API_ID": "1", "TELEGRAM_API_HASH": "x", "TELEGRAM_PHONE": "x", "PGHOST": "/nonexistent"}
    return subprocess.run([sys.executable, str(root / path), *args], cwd=root, env=env, capture_output=True, text=True, timeout=60)


def test_collect_dart_financial_batch_refuses_without_apply():
    r = _run_cli("collect_dart_financial_batch.py", "--limit", "1")
    assert r.returncode != 0 and "--apply --approval-ref" in (r.stderr + r.stdout)


def test_collect_dart_financial_batch_refuses_apply_without_ref():
    r = _run_cli("collect_dart_financial_batch.py", "--apply", "--limit", "1")
    assert r.returncode != 0 and "--apply requires --approval-ref" in (r.stderr + r.stdout)


def test_restore_parent_basis_refuses_without_apply():
    r = _run_cli("scripts/restore_parent_basis_from_log_20260930.py")
    assert r.returncode != 0 and "already applied" in (r.stderr + r.stdout)


def test_restore_parent_basis_refuses_apply_without_ref():
    r = _run_cli("scripts/restore_parent_basis_from_log_20260930.py", "--apply")
    assert r.returncode != 0 and "--apply requires --approval-ref" in (r.stderr + r.stdout)
