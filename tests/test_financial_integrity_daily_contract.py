from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_integrity_findings_do_not_make_a_report_fail():
    source = (ROOT / "scripts/ops/data_integrity_check.py").read_text()
    assert '"--fail-on-findings"' in source
    assert "sys.exit(1 if _args.fail_on_findings and total_issues else 0)" in source


def test_repair_report_only_uses_readonly_connection_and_does_not_commit():
    source = (ROOT / "scripts/ops/repair_integrity_findings_20260727.py").read_text()
    assert "conn = connect(readonly=not apply)" in source
    assert "if apply:\n            conn.commit()" in source


def test_scheduler_does_not_use_runtime_absolute_working_directory():
    source = (ROOT / "scheduler.py").read_text()
    assert "root = Path(__file__).resolve().parent" in source
    assert 'cwd=str(root)' in source
